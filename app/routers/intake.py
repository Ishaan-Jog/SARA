"""Only a citizen's explicit submission crosses from draft to operational state."""

import os
import re
from uuid import UUID, uuid4

from fastapi import APIRouter
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import select, text

from app import services
from app.ai.extraction import extract_complaint
from app.ai.guard import inspect_input, event, CONTACT
from app.ai.intake import build_preview
from app.ai.llm import create_client, LLMError
from app.ai.schemas import ComplaintDraft, ComplaintPreview, IntakeRequest
from app.authorization import authorize, protected
from app.database import DatabaseSession, write_transaction
from app.models import Category
from app.schemas import ComplaintCreate, ComplaintResponse
from app.security import CurrentUser

router = APIRouter(prefix="/intake", tags=["AI Intake"])


class SavedPreview(ComplaintPreview):
    report_id: UUID
    requires_review: bool


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_id: UUID
    confirmed: StrictBool
    payload: ComplaintCreate


# Offline extraction is intentionally conservative. Only offer existing catalog codes.
HINTS = {
    "water_leakage": r"(?:water|pipe|पाणी|पानी|पाण्य|पाइप|पाईप|जल).{0,50}(?:leak|burst|broken|गळ|बह|फुट|फट|लीक|रिस)|(?:leak|burst|broken).{0,20}(?:water|pipe)",
    "low_water_pressure": r"low water pressure|कम दबाव|कमी दाब",
    "streetlight": r"street ?light|पथदिव|स्ट्रीट लाइट",
    "pothole": r"pothole|खड्ड|गड्ढ",
    "garbage": r"garbage|rubbish|कचरा|कूड़ा",
    "drainage": r"drain|नाली|गटार",
}


def local_draft(value, catalog):
    matches = [
        k
        for k, pattern in HINTS.items()
        if k in catalog and re.search(pattern, value, re.I)
    ]
    code = matches[0] if len(matches) == 1 else None
    title = catalog[code].name if code else None
    pin = re.search(r"(?<!\d)[1-9]\d{5}(?!\d)", value)
    landmark = re.search(r"\bbus (?:stand|station|stop)\b|बस स्थानक|बस स्टैंड", value, re.I)
    taluka = re.search(
        r"\b(?:in|at)\s+([a-zA-Z-]{2,40})(?=\s+(?:town|taluka)|[.,]|$)", value, re.I
    )
    script = re.search("[\u0900-\u097f]", value)
    language = (
        (
            "mixed"
            if re.search("[a-z]", value, re.I)
            else "marathi"
            if re.search("आहे|पाणी|मला", value)
            else "hindi"
        )
        if script
        else "english"
    )
    return ComplaintDraft(
        title=title,
        description=f"Reported issue: {title}" if title else None,
        category_code=code,
        urgency=None,
        language=language,
        location=dict(
            locality=landmark.group() if landmark else None,
            taluka=taluka.group(1) if taluka else None,
            pincode=pin.group() if pin else None,
        ),
    )


@router.post("/extract", response_model=SavedPreview)
def extract(data: IntakeRequest, user: CurrentUser, db: DatabaseSession):
    authorize(db, user, "intake")
    actor = user.id
    assessment = inspect_input(db, actor, data.text)
    catalog = {c.code: c for c in db.scalars(select(Category))}
    draft = local_draft(data.text, catalog)
    review = assessment.requires_review or any(
        f.code == "INPUT_FORMAT" for f in assessment.findings
    )
    if draft.category_code:
        review |= protected(db, catalog[draft.category_code].id)
    db.commit()
    if not assessment.suspicious and not review and os.getenv("OPENAI_API_KEY"):
        try:
            with create_client() as client:
                generated = extract_complaint(
                    data.text, client, os.getenv("OPENAI_MODEL", "gpt-6-luna")
                )
                # A model never receives citizen names, street addresses or a PIN.
                # Keep locally sourced location facts and ask for unknown fields.
                generated.location = draft.location
                if (
                    not draft.category_code
                    or draft.category_code == generated.category_code
                ):
                    draft = generated
        except (LLMError, OpenAIError):
            event(
                db,
                "DRAFT_UNAVAILABLE",
                source="MODEL_OUTPUT",
                actor=actor,
                action="extract",
                decision="CONTINUE_SAFE_PROCESSING",
            )
    if draft.category_code not in catalog:
        draft.category_code = None
        review = True
    elif protected(db, catalog[draft.category_code].id):
        review = True
    preview = build_preview(draft)
    report_id = uuid4()
    with write_transaction(db):
        authorize(db, user, "intake")
        db.execute(
            text("""
            INSERT INTO intake_reports (id, citizen_id, original_text, requires_review)
            VALUES (:id, :actor, :body, :review)
        """),
            dict(
                id=report_id,
                actor=actor,
                body=CONTACT.sub("[private]", data.text),
                review=review,
            ),
        )
    return SavedPreview(
        **preview.model_dump(), report_id=report_id, requires_review=review
    )


@router.post("/confirm", response_model=ComplaintResponse, status_code=201)
def confirm(data: Confirmation, user: CurrentUser, db: DatabaseSession):
    if not data.confirmed:
        event(db, "CONFIRMATION_REQUIRED", actor=user.id, action="confirm")
        raise services.ServiceError(409, "Please confirm your report first.")
    return services.register_complaint(db, data.payload, user, report_id=data.report_id)
