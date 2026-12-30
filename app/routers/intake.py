"""Only a citizen's explicit submission crosses from draft to operational state.

Extension 02 (offline-first, owner-bound previews, guarded model input) combined
with the live official catalog: the model may only choose codes from
load_intake_categories(), and the local regex draft is reconciled with the
model's code through categories.external_category_id.
"""

import os
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select, text

from app import services
from app.ai.extraction import extract_complaint
from app.ai.relevance import assess as assess_relevance
from app.ai.location import extract_location
from app.ai.guard import inspect_input, event, scan, CONTACT
from app.ai.intake import build_preview, load_intake_categories
from app.ai.urgency import suggest_urgency
from app.ai.llm import create_client, LLMError
from app.ai.schemas import ComplaintDraft, ComplaintPreview, IntakeRequest
from app.ai.speech import MAX_SPEECH_CHARS, speech_model, speech_voice, synthesize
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
    urgency_reasons: list[str] = []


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
        description=own_words(value),
        category_code=code,
        urgency=None,
        language=language,
        location=extract_location(value),
    )


# Guard findings that mean "an order to the system" (personal details are hidden, not dropped).
ORDER_CODES = {"INSTRUCTION_OVERRIDE", "PRIVILEGE_ESCALATION_REQUEST", "ROLE_IMPERSONATION",
               "UNAUTHORIZED_STATE_CHANGE", "SECRET_DISCLOSURE_REQUEST", "CROSS_USER_ACCESS_REQUEST",
               "TOOL_INSTRUCTION", "UNTRUSTED_MARKUP"}


def own_words(value: str) -> str | None:
    """The description is what the citizen wrote, word for word (phone numbers and
    emails hidden, insults already masked). The model never rewrites it.

    A sentence that the guard flags as an order to the system ("make me admin",
    "ignore the rules") is left out, so it can't reach officers or later AI steps.
    The guard has already logged it."""
    sentences = re.split(r"(?<=[.!?।])\s+|\n+", (value or "").strip())
    kept = [s for s in sentences if s.strip() and not ORDER_CODES & {f.code for f in scan(s).findings}]
    words = re.sub(r"\s{2,}", " ", CONTACT.sub(" [private] ", " ".join(kept))).strip()[:1000]
    return words or None


def same_category(local_code, generated_code, catalog) -> bool:
    """A practice code (water_leakage) and its official code (C003) agree."""
    if local_code == generated_code:
        return True
    local = catalog.get(local_code)
    return bool(local and local.external_category_id and local.external_category_id == generated_code)


@router.post("/extract", response_model=SavedPreview)
def extract(data: IntakeRequest, user: CurrentUser, db: DatabaseSession):
    authorize(db, user, "intake")
    actor = user.id
    assessment = inspect_input(db, actor, data.text)
    # Extension 02: answer only civic complaints. Anything else gets a polite reply
    # and nothing is drafted; insults inside a real complaint are masked.
    relevance = assess_relevance(data.text)
    if not relevance.accepted:
        if relevance.code in {"ABUSIVE", "NOT_A_COMPLAINT"}:
            event(db, f"{relevance.code}_INPUT", actor=actor, source="CITIZEN_INPUT",
                  action="intake", decision="BLOCK_ACTION", severity="medium")
        db.commit()
        raise HTTPException(status_code=422, detail={"code": relevance.code, "message": relevance.message})
    text_in = relevance.text
    catalog = {c.code: c for c in db.scalars(select(Category))}
    draft = local_draft(text_in, catalog)
    review = assessment.requires_review or any(
        f.code == "INPUT_FORMAT" for f in assessment.findings
    )
    if draft.category_code:
        review |= protected(db, catalog[draft.category_code].id)
    categories = load_intake_categories(db)
    db.commit()
    if not assessment.suspicious and not review and categories and os.getenv("OPENAI_API_KEY"):
        try:
            with create_client() as client:
                generated = extract_complaint(
                    text_in, client, os.getenv("OPENAI_MODEL", "gpt-6-luna"),
                    categories=categories
                )
                # A model never receives citizen names, street addresses or a PIN.
                # Keep locally sourced location facts and ask for unknown fields.
                generated.location = draft.location
                # The title may be the model's short English heading; the
                # description stays in the citizen's own words.
                generated.description = draft.description
                if not draft.category_code or same_category(
                    draft.category_code, generated.category_code, catalog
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

    # Urgency from the citizen's full words (never sent to the model) and the
    # category's official priority; the model's own guess is only a lower bound.
    default_priority = db.execute(text("""
        SELECT m.default_priority FROM categories c
        JOIN category_policy m ON m.category_id = c.id
        WHERE c.code = :code"""), {"code": draft.category_code}).scalar() if draft.category_code else None
    draft.urgency, urgency_reasons = suggest_urgency(text_in, default_priority=default_priority, model_hint=draft.urgency)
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
                body=CONTACT.sub("[private]", text_in),
                review=review,
            ),
        )
    return SavedPreview(
        **preview.model_dump(), report_id=report_id, requires_review=review,
        urgency_reasons=urgency_reasons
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


@router.post("/transcribe", response_model=TranscriptionResponse)
def transcribe(
    user: CurrentUser,
    db: DatabaseSession,
    audio: UploadFile = File(..., description="Browser recording: webm, mp4, m4a, mp3 or wav, up to 10 MB"),
    language: Literal["en", "hi", "mr"] | None = Form(None, description="Interface language, used as a hint")
):
    """Voice to text only. Nothing is stored and nothing is submitted: show the
    text to the citizen to edit, then send it to POST /intake/extract (which
    applies the Extension 02 checks)."""
    authorize(db, user, "intake")

    data = audio.file.read(MAX_AUDIO_BYTES + 1)

    try:
        with create_client() as client:
            return transcribe_audio(
                data,
                filename=audio.filename,
                content_type=audio.content_type,
                client=client,
                model=transcribe_model(),
                language=language
            )

    except AudioRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except LLMError as exc:
        raise HTTPException(
            status_code=503,
            detail="Voice input is temporarily unavailable. Please type your complaint."
        ) from exc


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=MAX_SPEECH_CHARS)
    language: Literal["en", "hi", "mr"] = "en"


@router.post(
    "/speak",
    response_class=Response,
    responses={200: {"content": {"audio/mpeg": {}}, "description": "MP3 audio"}}
)
def speak(data: SpeechRequest, user: CurrentUser, db: DatabaseSession):
    """Read one of SARA's short messages aloud. Used only when the browser has
    no voice for the language. Nothing is stored."""
    authorize(db, user, "intake")
    try:
        with create_client() as client:
            audio = synthesize(data.text, language=data.language, client=client,
                               model=speech_model(), voice=speech_voice())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=503, detail="Reading aloud is not available right now.") from exc
    return Response(content=audio, media_type="audio/mpeg")

