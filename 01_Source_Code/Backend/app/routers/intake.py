import logging
"""Only a citizen's explicit submission crosses from draft to operational state.

Extension 02 (offline-first, owner-bound previews, guarded model input) combined
with the live official catalog: the model may only choose codes from
load_intake_categories(), and the local regex draft is reconciled with the
model's code through categories.external_category_id.
"""

import os
import re
import unicodedata
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select, text

from app import services
from app.ai.extraction import extract_complaint
from app.ai.relevance import MESSAGES, assess as assess_relevance, is_civic
from app.ai.guard import inspect_input, event, CONTACT, public_terms
from app.ai.location import extract_location
from app.transcription import transcribe as transcribe_text, english_title
from app.ai.intake import build_preview, load_intake_categories
from app.ai.urgency import suggest_urgency
from app.ai.llm import create_client, LLMError
from app.ai.schemas import ComplaintDraft, ComplaintPreview, IntakeRequest, draft_model_for
from app.ai.speech import MAX_SPEECH_CHARS, speech_model, speech_voice, synthesize
from app.ai.transcription import MAX_AUDIO_BYTES, AudioRejected, transcribe_audio, transcribe_model
from app.authorization import authorize, protected
from app.database import DatabaseSession, write_transaction
from app.models import Category
from app.schemas import ComplaintCreate, ComplaintResponse
from app.security import CurrentUser

logger = logging.getLogger(__name__)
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
    # English, Devanagari, and Hindi/Marathi typed in English letters ("paani ... toota").
    "water_leakage": r"(?:water|pipe|पाणी|पानी|पाण्य|पाइप|पाईप|जल|paani|pani|nal|pipeline).{0,50}(?:leak|burst|broken|गळ|बह|फुट|फट|लीक|रिस|toot|tut|phat|fat|phut|futl|gal|beh)|(?:leak|burst|broken).{0,20}(?:water|pipe)",
    "low_water_pressure": r"low water pressure|कम दबाव|कमी दाब|pressure (?:kam|kami|low)",
    "streetlight": r"street ?light|पथदिव|स्ट्रीट लाइट|(?:street|gali|galli|rasta|road)\S* (?:ki |chi |la )?(?:light|batti)|batti (?:band|kharab)",
    "C002": r"\b(?:footpath|sidewalk|pavement)\b|फुटपाथ|पादचारी मार्ग",
    "pothole": r"pothole|खड्ड|गड्ढ|gaddh?a|khadd?a",
    "garbage": r"garbage|rubbish|कचरा|कूड़ा|kachr?a|kooda|kuda",
    "drainage": r"drain|नाली|गटार|naali|nali|gatar|gutter",
}


class EditableFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(None, max_length=100)
    locality: str | None = Field(None, max_length=100)
    taluka: str | None = Field(None, max_length=100)


@router.post("/transcribe-fields", response_model=EditableFields)
def transcribe_fields(data: EditableFields, user: CurrentUser):
    result = {}
    for key, raw in data.model_dump(exclude_none=True).items():
        value = english_title(raw) if key == "title" else transcribe_text(raw)
        if not (5 if key == "title" else 2) <= len(value) <= 100:
            raise HTTPException(422, "Please check the length of the entered field.")
        result[key] = value
    return result


def address_pair(prefix):
    """Read editable locality and city/taluka candidates immediately before a PIN."""
    prefix = re.sub(r"\bpin(?:\s*code)?\s*[:=-]?\s*$", "", prefix, flags=re.I)
    parts = re.split(r"[,;\n]", prefix.rstrip(" ,;\n-"))
    if len(parts) < 2:
        return None
    locality = re.split(r"\b(?:in|at|near|from|locality|area)\s+|[:.!?।(]", parts[-2], flags=re.I)[-1].strip()
    city = re.sub(r"^(?:city|taluka|district)\s*[:=-]?\s+", "", parts[-1].strip(), flags=re.I)
    for part in (locality, city):
        if not 2 <= len(part) <= 60 or len(part.split()) > 4 or not part[0].isalpha():
            return None
        if any(not (c.isalpha() or unicodedata.category(c).startswith("M") or c in " -") for c in part):
            return None
    return locality, city


def combined_location(value, address, landmark, taluka, pin):
    """Location read on the server from the citizen's words (the model never sees places).

    app.ai.location understands landmarks, chowk/nagar/road, villages and talukas in three
    languages; the "locality, city PIN" reader and the PIN pattern fill what it leaves out."""
    found = extract_location(value)
    if address:  # an explicit "locality, city 431801" wins
        found["locality"], found["taluka"] = found["locality"] or address[0], found["taluka"] or address[1]
    found["locality"] = found["locality"] or (landmark.group() if landmark else None)
    found["taluka"] = found["taluka"] or (taluka.group(1) if taluka else None)
    found["pincode"] = "".join(pin.group().split()) if pin else found["pincode"]
    return found


def local_draft(value, catalog):
    matches = [
        k
        for k, pattern in HINTS.items()
        if k in catalog and re.search(pattern, value, re.I)
    ]
    code = matches[0] if len(matches) == 1 else None
    title = catalog[code].name if code else None
    digits = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
    pin = re.search(r"(?<!\d)[1-9]\d{2}[ \t]?\d{3}(?!\d)", digits)
    address = address_pair(value[:pin.start()]) if pin else None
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
    location = combined_location(value, address, landmark, taluka, pin)
    for field in ("locality", "taluka"):
        if location[field] and not location[field].isascii():
            place = transcribe_text(location[field])
            location[field] = place if 2 <= len(place) <= 100 else None
    draft_schema = draft_model_for(tuple(sorted(catalog))) if catalog else ComplaintDraft
    return draft_schema(
        title=title,
        description=f"Reported issue: {title}" if title else None,
        category_code=code,
        urgency=None,
        language=language,
        location=location,
    )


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
    # A follow-up message ("it's near the temple") needs no civic words of its own,
    # but an insult, an order or an empty "ok" is refused instead of joining the complaint.
    if data.latest and data.latest.strip() != data.text.strip():
        newest = assess_relevance(data.latest)
        if newest.code in {"ABUSIVE", "NOT_A_COMPLAINT", "TOO_SHORT"}:
            if newest.code != "TOO_SHORT":
                event(db, f"{newest.code}_INPUT", actor=actor, source="CITIZEN_INPUT",
                      action="intake", decision="BLOCK_ACTION", severity="medium")
            db.commit()
            raise HTTPException(status_code=422, detail={"code": newest.code, "message": newest.message})
    relevance = assess_relevance(data.text)
    reason = relevance.code
    if reason in {"ABUSIVE", "NOT_A_COMPLAINT", "TOO_SHORT"}:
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
    # A filtered fragment such as "my" cannot refute a locally recognised grievance.
    projection = public_terms(text_in)
    usable = projection and (not relevance.accepted or is_civic(projection))
    if usable and not assessment.suspicious and not review and categories and os.getenv("OPENAI_API_KEY"):
        try:
            with create_client() as client:
                generated = extract_complaint(
                    text_in, client, os.getenv("OPENAI_MODEL", "gpt-6-luna"),
                    categories=categories
                )
                # A model never receives citizen names, street addresses or a PIN.
                # Keep locally sourced location facts and ask for unknown fields.
                intent = getattr(generated, "intent", None)
                if intent == "OFF_TOPIC" or (intent == "NEEDS_DETAILS" and not relevance.accepted):
                    reason = intent
                elif intent == "REPORT" and generated.description:
                    reason = None
                generated.location = draft.location
                if not draft.category_code or same_category(
                    draft.category_code, generated.category_code, catalog
                ):
                    draft = generated
        except Exception:  # timeout, network, malformed answer: the chat must never fail
            # The citizen keeps going with the local draft; the reason is only logged.
            logger.warning("AI draft unavailable; using the local draft", exc_info=True)
            event(
                db,
                "DRAFT_UNAVAILABLE",
                source="MODEL_OUTPUT",
                actor=actor,
                action="extract",
                decision="CONTINUE_SAFE_PROCESSING",
            )
    if reason:
        db.commit()
        raise HTTPException(422, detail={"code": reason, "message": MESSAGES[reason]})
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

