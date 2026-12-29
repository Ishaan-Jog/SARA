from openai import (
    OpenAI,
    AuthenticationError,
    RateLimitError,
    APITimeoutError,
    APIConnectionError,
    APIStatusError
)
from pydantic import ValidationError
from app.ai.llm import LLMError
from app.ai.guard import scan, safe_output, public_terms
from app.ai.prompts import COMPLAINT_EXTRACTION_PROMPT
from app.ai.schemas import ComplaintDraft


def extract_complaint(
    text: str,
    client: OpenAI,
    model: str
) -> ComplaintDraft:
    text = text.strip()
    if not text:
        raise ValueError("Complaint text cannot be empty.")
    if len(text) > 3000:
        raise ValueError("Complaint text is too long.")

    if scan(text).suspicious:
        raise LLMError("Use manual intake.")
    try:
        response = client.responses.parse(
            model=model,
            instructions=COMPLAINT_EXTRACTION_PROMPT,
            input=public_terms(text) or "Unclassified grievance",
            text_format=ComplaintDraft,
            reasoning={"effort": "none"},
            max_output_tokens=500,
            store=False
        )

    except AuthenticationError as exc:
        raise LLMError(
            "OpenAI authentication failed."
        ) from exc
    except RateLimitError as exc:
        raise LLMError(
            "OpenAI rate limit or quota exceeded."
        ) from exc
    except APITimeoutError as exc:
        raise LLMError(
            "Complaint extraction timed out."
        ) from exc
    except APIConnectionError as exc:
        raise LLMError(
            "Could not connect to OpenAI."
        ) from exc
    except APIStatusError as exc:
        raise LLMError(
            f"OpenAI returned HTTP {exc.status_code}."
        ) from exc
    except ValidationError as exc:
        raise LLMError(
            "AI output could not be parsed or validated."
        ) from exc

    if response.status != "completed":
        raise LLMError(
            f"AI response was not completed: {response.status}"
        )

    for item in response.output:
        if item.type == "message":
            for content in item.content:
                if content.type == "refusal":
                    raise LLMError(
                        "The model refused to generate a complaint draft."
                    )

    draft = response.output_parsed

    if draft is None:
        raise LLMError(
            "No structured complaint draft was generated."
        )

    try:
        draft = ComplaintDraft.model_validate(draft.model_dump() if isinstance(draft, ComplaintDraft) else draft)
    except ValidationError:
        raise LLMError("Invalid draft") from None
    for value, limit in ((draft.title, 100), (draft.description, 1000),
                         (draft.location.locality, 100), (draft.location.taluka, 100),
                         (draft.location.pincode, 6)):
        if value is not None and not safe_output(value, limit):
            raise LLMError("Draft needs review.")
    return draft