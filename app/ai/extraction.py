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
from app.ai.prompts import (
    COMPLAINT_EXTRACTION_PROMPT,
    build_extraction_prompt
)
from app.ai.schemas import (
    ComplaintDraft,
    ComplaintDraftBase,
    draft_model_for
)


def extract_complaint(
    text: str,
    client: OpenAI,
    model: str,
    categories: list[tuple[str, str]] | None = None
) -> ComplaintDraftBase:
    """Extract a draft. `categories` = (code, label) pairs from the live
    catalog; without it the six practice codes are used."""
    if categories:
        instructions = build_extraction_prompt(categories)
        draft_model = draft_model_for(
            tuple(code for code, _ in categories)
        )
    else:
        instructions = COMPLAINT_EXTRACTION_PROMPT
        draft_model = ComplaintDraft

    text = text.strip()
    if not text:
        raise ValueError("Complaint text cannot be empty.")
    if len(text) > 3000:
        raise ValueError("Complaint text is too long.")

    try:
        response = client.responses.parse(
            model=model,
            instructions=instructions,
            input=text,
            text_format=draft_model,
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

    return draft