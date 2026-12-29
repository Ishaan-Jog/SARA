import json
from app.ai.guard import scan, safe_output, public_terms, event
from app.ai.case_retriever import usable
from typing import Literal
from openai import OpenAI, OpenAIError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError
)
from app.database import SessionLocal
from app.ai.llm import LLMError
from app.ai.embeddings import (
    EmbeddingConfig,
    embed_text
)
from app.ai.vector_store import validate_config
from app.ai.prompts import CASE_MEMORY_PROMPT
from app.ai.case_retriever import (
    CategoryPolicy,
    RetrievedCase,
    get_category_policy,
    retrieve_cases
)

Language = Literal[
    "english",
    "marathi",
    "hindi",
    "mixed",
    "unknown"
]


class CaseMemoryRequest(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    text: str = Field(
        min_length=1,
        max_length=3000
    )

    category_id: str = Field(
        min_length=1,
        max_length=30
    )

    language: Language = "english"


class RecommendationStep(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    action: str

    source_id: str

    evidence_quote: str


class RecommendationDraft(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    steps: list[RecommendationStep]


class CaseMemoryResult(BaseModel):

    status: Literal[
        "recommendation",
        "insufficient_evidence",
        "human_review_required"
    ]

    message: str

    requires_human_review: Literal[True] = True

    steps: list[RecommendationStep]

    retrieved_cases: list[RetrievedCase]


def build_context(
    request: CaseMemoryRequest,
    policy: CategoryPolicy,
    cases: list[RetrievedCase]
) -> str:

    if (policy.sensitive or policy.identity_hiding or not policy.auto_resolution_allowed
            or request.category_id != policy.category_id or scan(request.text).suspicious or not public_terms(request.text)):
        raise LLMError("Human review required")
    context = {
        "new_complaint": public_terms(request.text),
        "response_language": request.language,

        "confirmed_category": {
            "category_id": policy.category_id
        },

        "historical_cases": [
            case.model_dump(include={"grievance_id", "category_id", "complaint_text",
                                     "resolution_text", "similarity"})
            for case in cases if usable(case, policy.category_id)
        ]
    }

    return json.dumps(
        context,
        ensure_ascii=False,
        indent=2
    )


def validate_references(
    draft: RecommendationDraft,
    cases: list[RetrievedCase]
) -> None:

    source_map = {
        case.grievance_id: case
        for case in cases
    }

    if len(draft.steps) > 3:

        raise LLMError(
            "Too many recommendation steps"
        )

    for step in draft.steps:

        source = source_map.get(
            step.source_id
        )

        if source is None:

            raise LLMError(
                "Recommendation references "
                "an unknown grievance"
            )

        if (
            not step.action.strip()
            or len(step.action) > 500
        ):

            raise LLMError(
                "Invalid action text"
            )

        if not safe_output(step.action, 500) or not safe_output(step.evidence_quote, 1000):
            raise LLMError("Unsafe recommendation")
        if not step.evidence_quote.strip():

            raise LLMError(
                "Missing supporting quotation"
            )

        if (
            step.evidence_quote
            not in source.resolution_text
        ):

            raise LLMError(
                "Evidence quotation does not "
                "match the historical record"
            )


def generate_recommendation(
    request: CaseMemoryRequest,
    policy: CategoryPolicy,
    cases: list[RetrievedCase],
    client: OpenAI,
    model: str
) -> RecommendationDraft:

    cases = [c for c in cases if usable(c, policy.category_id)]
    if not cases:

        return RecommendationDraft(
            steps=[]
        )

    context = build_context(
        request,
        policy,
        cases
    )

    try:

        response = client.responses.parse(
            model=model,

            instructions=CASE_MEMORY_PROMPT,

            input=[
                {
                    "role": "user",
                    "content": context
                }
            ],

            text_format=RecommendationDraft,

            max_output_tokens=1200,

            store=False
        )

    except (OpenAIError, ValidationError) as exc:

        raise LLMError(
            "Case Memory generation failed"
        ) from exc

    if response.status != "completed":

        raise LLMError(
            "Case Memory response did not complete"
        )

    draft = response.output_parsed

    if draft is None:

        raise LLMError(
            "No valid recommendation received"
        )

    try:
        draft = RecommendationDraft.model_validate(
            draft.model_dump() if isinstance(draft, RecommendationDraft) else draft, strict=True)
    except ValidationError:
        raise LLMError("Invalid recommendation") from None
    validate_references(
        draft,
        cases
    )

    return draft


def run_case_memory(
    request: CaseMemoryRequest,
    client: OpenAI,
    model: str,
    config: EmbeddingConfig,
    top_k: int = 5,
    min_similarity: float = 0.45
) -> CaseMemoryResult:

    validate_config(config)

    # Stage 1: deterministic policy check

    with SessionLocal() as db:

        policy = get_category_policy(
            db,
            request.category_id
        )

    if (policy.sensitive or policy.identity_hiding or not policy.auto_resolution_allowed
            or scan(request.text).suspicious or not public_terms(request.text)):

        return CaseMemoryResult(
            status="human_review_required",

            message=(
                "Restricted grievance: refer to an "
                "authorized human reviewer."
            ),

            steps=[],
            retrieved_cases=[]
        )

    # Stage 2: create query embedding

    query_embedding = embed_text(
        text=public_terms(request.text),
        client=client,
        config=config
    )

    # Stage 3: retrieve historical evidence

    with SessionLocal() as db:

        cases = retrieve_cases(
            db=db,
            query_embedding=query_embedding,
            category_id=policy.category_id,
            top_k=top_k,
            min_similarity=min_similarity
        )

    # Stage 4: handle missing evidence

    cases = [c for c in cases if usable(c, policy.category_id)]
    if not cases:

        return CaseMemoryResult(
            status="insufficient_evidence",

            message=(
                "No sufficiently relevant historical "
                "resolution records were found."
            ),

            steps=[],
            retrieved_cases=[]
        )

    # Stage 5: generate grounded recommendations

    try:
        draft = generate_recommendation(
            request=request, policy=policy, cases=cases, client=client, model=model
        )
    except LLMError:
        with SessionLocal() as audit_db:
            event(audit_db, "RECOMMENDATION_UNAVAILABLE", source="MODEL_OUTPUT",
                  action="recommend", decision="REQUIRE_HUMAN_REVIEW")
        return CaseMemoryResult(status="human_review_required",
                                message="Human review required.", steps=[], retrieved_cases=[])

    # An advisory result can outlive its initial category policy.
    with SessionLocal() as db:
        current = get_category_policy(db, policy.category_id)
        if current.sensitive or current.identity_hiding or not current.auto_resolution_allowed:
            event(db, "POLICY_REVIEW_REQUIRED", source="SYSTEM_WORKFLOW",
                  action="recommend", decision="REQUIRE_HUMAN_REVIEW")
            return CaseMemoryResult(status="human_review_required",
                                    message="Human review required.", steps=[], retrieved_cases=[])

    # Stage 6: handle model abstention

    if not draft.steps:

        return CaseMemoryResult(
            status="insufficient_evidence",

            message=(
                "Historical cases were retrieved, "
                "but they do not adequately support "
                "a recommendation."
            ),

            steps=[],
            retrieved_cases=cases
        )

    # Stage 7: return an advisory result

    return CaseMemoryResult(
        status="recommendation",

        message=(
            "Recommendations are based on synthetic "
            "historical records and require officer review."
        ),

        steps=draft.steps,

        retrieved_cases=cases
    )