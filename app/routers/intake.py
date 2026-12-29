import os
from fastapi import APIRouter, HTTPException
from app.database import DatabaseSession
from app.security import CurrentUser
from app.ai.llm import create_client, LLMError
from app.ai.schemas import IntakeRequest, ComplaintPreview
from app.ai.extraction import extract_complaint
from app.ai.intake import build_preview, load_intake_categories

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