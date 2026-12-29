"""Only a citizen's explicit submission crosses from draft to operational state."""

import os
import re
from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from sqlalchemy import select, text

from app import services
from app.ai.extraction import extract_complaint
from app.ai.guard import inspect_input, event, CONTACT
from app.ai.intake import build_preview, load_intake_categories
from app.ai.llm import create_client, LLMError
from app.ai.schemas import ComplaintDraft, ComplaintPreview, IntakeRequest, draft_model_for
from app.ai.transcription import MAX_AUDIO_BYTES, AudioRejected, transcribe_audio, transcribe_model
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


def _normalize_draft(generated, categories):
    if not isinstance(generated, dict):
        return generated
    model_cls = (
        draft_model_for(tuple(code for code, _ in categories))
        if categories
        else ComplaintDraft
    )
    allowed = {k: v for k, v in generated.items() if k in model_cls.model_fields}
    try:
        return model_cls.model_validate(allowed)
    except ValidationError:
        return ComplaintDraft.model_validate(
            {k: v for k, v in generated.items() if k in ComplaintDraft.model_fields}
        )


@router.post("/extract", response_model=SavedPreview)
def extract(data: IntakeRequest, user: CurrentUser, db: DatabaseSession):
    authorize(db, user, "intake")
    actor = user.id
    assessment = inspect_input(db, actor, data.text)
    catalog = {c.code: c for c in db.scalars(select(Category))}
    categories = load_intake_categories(db)
    draft = local_draft(data.text, catalog)
    review = assessment.requires_review or any(
        f.code == "INPUT_FORMAT" for f in assessment.findings
    )
    if draft.category_code:
        review |= protected(db, catalog[draft.category_code].id)
    db.commit()
    if not assessment.suspicious and not review:
        try:
            with create_client() as client:
                generated = extract_complaint(
                    data.text,
                    client,
                    os.getenv("OPENAI_MODEL", "gpt-6-luna"),
                    categories=categories or None,
                )
                generated = _normalize_draft(generated, categories)
                # Keep locally sourced location facts when present.
                if any(
                    getattr(draft.location, f, None)
                    for f in ("locality", "taluka", "pincode")
                ):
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


class TranscriptionResponse(BaseModel):
    text: str
    languages: list[str] = []


@router.post(
    "/transcribe",
    response_model=TranscriptionResponse
)
def transcribe(
    user: CurrentUser,
    audio: UploadFile = File(..., description="Browser recording: webm, mp4, m4a, mp3 or wav, up to 10 MB")
):
    """Voice to text only. Nothing is stored and nothing is submitted: show the
    text to the citizen to edit, then send it to POST /intake/extract."""
    if user.role != "citizen":
        raise HTTPException(
            status_code=403,
            detail="Only citizens can use complaint intake."
        )

    data = audio.file.read(MAX_AUDIO_BYTES + 1)

    try:
        with create_client() as client:
            return transcribe_audio(
                data,
                filename=audio.filename,
                content_type=audio.content_type,
                client=client,
                model=transcribe_model()
            )

    except AudioRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except LLMError as exc:
        raise HTTPException(
            status_code=503,
            detail="Voice input is temporarily unavailable. Please type your complaint."
        ) from exc