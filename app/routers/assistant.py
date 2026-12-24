import os
from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from app.database import DatabaseSession
from app.security import CurrentUser
from app.ai.llm import create_client, LLMError
from app.ai.assistant import (
    AssistantRequest,
    AssistantResponse,
    run_assistant
)
from app.ai.tool_executor import ReadOnlyTools

router = APIRouter(
    prefix="/assistant",
    tags=["AI Assistant"]
)

@router.post(
    "/chat",
    response_model=AssistantResponse
)
def chat(
    data: AssistantRequest,
    db: DatabaseSession,
    user: CurrentUser
):
    if user.role != "citizen":
        raise HTTPException(
            status_code=403,
            detail="Only citizens can use this assistant."
        )

    executor = ReadOnlyTools(
        db=db,
        user=user
    )

    try:
        with create_client() as client:
            model = os.getenv(
                "OPENAI_MODEL",
                "gpt-6-luna"
            )

            return run_assistant(
                message=data.message,
                client=client,
                model=model,
                executor=executor
            )

    except LLMError as exc:
        raise HTTPException(
            status_code=503,
            detail="AI assistant is temporarily unavailable."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Complaint information is temporarily unavailable."
        ) from exc