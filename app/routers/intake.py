import os
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel
from app.database import DatabaseSession
from app.security import CurrentUser
from app.ai.llm import create_client, LLMError
from app.ai.schemas import IntakeRequest, ComplaintPreview
from app.ai.extraction import extract_complaint
from app.ai.intake import build_preview, load_intake_categories
from app.ai.transcription import MAX_AUDIO_BYTES, AudioRejected, transcribe_audio, transcribe_model

router = APIRouter(
    prefix="/intake",
    tags=["AI Intake"]
)

@router.post(
    "/extract",
    response_model=ComplaintPreview
)
def extract(
    data: IntakeRequest,
    user: CurrentUser,
    db: DatabaseSession
):
    if user.role != "citizen":
        raise HTTPException(
            status_code=403,
            detail="Only citizens can use complaint intake."
        )
    categories = load_intake_categories(db)

    if not categories:
        raise HTTPException(
            status_code=503,
            detail="No complaint categories are configured."
        )

    try:
        with create_client() as client:
            model = os.getenv(
                "OPENAI_MODEL",
                "gpt-6-luna"
            )

            draft = extract_complaint(
                text=data.text,
                client=client,
                model=model,
                categories=categories
            )

        return build_preview(draft)

    except LLMError as exc:
        raise HTTPException(
            status_code=503,
            detail="AI intake is temporarily unavailable."
        ) from exc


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

