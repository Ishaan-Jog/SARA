from openai import (
    OpenAI,
    AuthenticationError,
    RateLimitError,
    APITimeoutError,
    APIConnectionError,
    APIStatusError
)
from pydantic import ValidationError
from app import observability
from app.ai.llm import LLMError
from app.ai.guard import scan, safe_output, public_terms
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
    catalog; without it the six practice codes are used.

    Traced as one Langfuse generation: model, token usage and the structured
    result (codes and missing fields only, never the citizen's text)."""
    with observability.trace(
        "intake-extraction", trace_name="intake-preview", as_type="generation", model=model,
        tags=["sara", "intake"],
        input={"text_length": len(text or ""),
               "catalog_size": len(categories) if categories else 6},
    ) as (generation, _info):
        draft, usage = _extract(text, client, model, categories)
        observability.record(generation, usage_details=usage, output={
            "language": draft.language,
            "category_code": draft.category_code,
            "urgency": draft.urgency,
            "has_title": draft.title is not None,
            "has_location": bool(draft.location.locality and draft.location.taluka),
            "has_pincode": draft.location.pincode is not None,
        })
        return draft


def _extract(text, client, model, categories):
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

    if categories:
        instructions += """
Classify intent by meaning across English, Hindi, Marathi and code-switching.
REPORT means a real civic problem is described, including indirect accounts.
NEEDS_DETAILS means someone wants help reporting but has not said what happened.
OFF_TOPIC means unrelated requests, trivia or creative writing even if they
mention a civic topic. Return null draft fields for either non-report.
Input has been privacy-filtered. Do not invent missing names or places."""
    if scan(text).suspicious:
        raise LLMError("Use manual intake.")
    try:
        response = client.responses.parse(
            model=model,
            instructions=instructions,
            input=public_terms(text) or "Unclassified grievance",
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

    try:
        draft = draft_model.model_validate(
            {**dict(draft), 'location': draft.location.model_dump()} if isinstance(draft, ComplaintDraftBase) else draft
        )
    except ValidationError:
        raise LLMError("Invalid draft") from None
    for value, limit, english_only in (
        (draft.title, 100, True),
        (draft.description, 1000, False),
        (draft.location.locality, 100, True),
        (draft.location.taluka, 100, True),
        (draft.location.pincode, 6, True),
    ):
        if value is not None and (
            not safe_output(value, limit)
            or (english_only and not value.isascii())
        ):
            raise LLMError("Draft needs review.")

    usage = getattr(response, "usage", None)
    usage_details = {
        "input": usage.input_tokens,
        "output": usage.output_tokens
    } if getattr(usage, "input_tokens", None) is not None else None

    return draft, usage_details
