import json

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import app.ai.case_memory as memory

from app.ai.embeddings import EmbeddingConfig

from app.ai.history_ingest import load_dataset

from app.ai.llm import LLMError

from app.ai.case_retriever import (
    CategoryPolicy,
    RetrievedCase
)

from app.ai.case_memory import (
    CaseMemoryRequest,
    RecommendationStep,
    RecommendationDraft,
    build_context,
    validate_references,
    generate_recommendation,
    run_case_memory
)


@pytest.fixture
def memory_request():

    return CaseMemoryRequest(
        text="पाण्याची पाइपलाइन फुटली आहे",
        category_id="C003",
        language="marathi"
    )


@pytest.fixture
def policy():

    return CategoryPolicy(
        category_id="C003",
        category="Water Supply",
        subcategory="Pipeline leakage",
        responsible_department_id="D002",
        sensitive=False,
        identity_hiding=False,
        policy_note="Human review required for closure."
    )


@pytest.fixture
def historical_case():

    return RetrievedCase(
        grievance_id="GRV-00145",
        complaint_text=(
            "Water is leaking continuously "
            "from a pipeline near Kuntur."
        ),
        resolution_text=(
            "Leakage/pressure check recorded "
            "for the sample service area."
        ),
        category_id="C003",
        status="Resolved",
        citizen_feedback="No feedback received",
        resolution_actor="HUMAN_OFFICER",
        similarity=0.85
    )


@pytest.fixture
def valid_draft():

    return RecommendationDraft(
        steps=[
            RecommendationStep(
                action=(
                    "Recommend a leakage and "
                    "pressure check."
                ),
                source_id="GRV-00145",
                evidence_quote=(
                    "Leakage/pressure check recorded"
                )
            )
        ]
    )


def test_dataset_ingestion():

    dataset = load_dataset(
        Path("data")
    )

    assert len(dataset.departments) == 20

    assert len(dataset.categories) == 30

    assert len(dataset.grievances) == 800


def test_context_creation(
    memory_request,
    policy,
    historical_case
):

    context = build_context(
        memory_request,
        policy,
        [historical_case]
    )

    parsed = json.loads(context)

    assert parsed["response_language"] == (
        "marathi"
    )

    assert "पाण्याची" in context

    assert parsed["historical_cases"][0][
        "grievance_id"
    ] == "GRV-00145"


def test_valid_reference(
    valid_draft,
    historical_case
):

    validate_references(
        valid_draft,
        [historical_case]
    )


def test_hallucinated_reference(
    valid_draft,
    historical_case
):

    valid_draft.steps[0].source_id = (
        "GRV-99999"
    )

    with pytest.raises(LLMError):

        validate_references(
            valid_draft,
            [historical_case]
        )


def test_hallucinated_quotation(
    valid_draft,
    historical_case
):

    valid_draft.steps[0].evidence_quote = (
        "Pipeline replaced in 24 hours."
    )

    with pytest.raises(LLMError):

        validate_references(
            valid_draft,
            [historical_case]
        )


def test_successful_generation(
    memory_request,
    policy,
    historical_case,
    valid_draft
):

    client = MagicMock()

    client.responses.parse.return_value = (
        SimpleNamespace(
            status="completed",
            output_parsed=valid_draft
        )
    )

    result = generate_recommendation(
        request=memory_request,
        policy=policy,
        cases=[historical_case],
        client=client,
        model="test-model"
    )

    assert result == valid_draft

    client.responses.parse.assert_called_once()

    arguments = (
        client.responses.parse.call_args.kwargs
    )

    assert arguments["text_format"] is (
        RecommendationDraft
    )

    assert arguments["store"] is False


def test_model_refusal(
    memory_request,
    policy,
    historical_case
):

    client = MagicMock()

    client.responses.parse.return_value = (
        SimpleNamespace(
            status="completed",
            output_parsed=None
        )
    )

    with pytest.raises(LLMError):

        generate_recommendation(
            request=memory_request,
            policy=policy,
            cases=[historical_case],
            client=client,
            model="test-model"
        )


@pytest.mark.parametrize(
    "sensitive, identity_hiding",
    [
        (True, False),
        (False, True),
        (True, True)
    ]
)
def test_restricted_case_policy(
    monkeypatch,
    memory_request,
    policy,
    sensitive,
    identity_hiding
):

    restricted_policy = policy.model_copy(
        update={
            "sensitive": sensitive,
            "identity_hiding": identity_hiding
        }
    )

    client = MagicMock()

    monkeypatch.setattr(
        memory,
        "SessionLocal",
        MagicMock()
    )

    monkeypatch.setattr(
        memory,
        "get_category_policy",
        MagicMock(
            return_value=restricted_policy
        )
    )

    embedding_mock = MagicMock()

    retrieval_mock = MagicMock()

    monkeypatch.setattr(
        memory,
        "embed_text",
        embedding_mock
    )

    monkeypatch.setattr(
        memory,
        "retrieve_cases",
        retrieval_mock
    )

    result = run_case_memory(
        request=memory_request,
        client=client,
        model="test-model",
        config=EmbeddingConfig()
    )

    assert result.status == (
        "human_review_required"
    )

    assert result.steps == []

    assert result.requires_human_review

    embedding_mock.assert_not_called()

    retrieval_mock.assert_not_called()

    client.responses.parse.assert_not_called()


def test_no_relevant_evidence(
    monkeypatch,
    memory_request,
    policy
):

    client = MagicMock()

    monkeypatch.setattr(
        memory,
        "SessionLocal",
        MagicMock()
    )

    monkeypatch.setattr(
        memory,
        "get_category_policy",
        MagicMock(return_value=policy)
    )

    monkeypatch.setattr(
        memory,
        "embed_text",
        MagicMock(
            return_value=[1.0] * 1536
        )
    )

    monkeypatch.setattr(
        memory,
        "retrieve_cases",
        MagicMock(return_value=[])
    )

    result = run_case_memory(
        request=memory_request,
        client=client,
        model="test-model",
        config=EmbeddingConfig()
    )

    assert result.status == (
        "insufficient_evidence"
    )

    assert result.steps == []

    client.responses.parse.assert_not_called()


def test_complete_case_memory(
    monkeypatch,
    memory_request,
    policy,
    historical_case,
    valid_draft
):

    client = MagicMock()

    monkeypatch.setattr(
        memory,
        "SessionLocal",
        MagicMock()
    )

    monkeypatch.setattr(
        memory,
        "get_category_policy",
        MagicMock(return_value=policy)
    )

    monkeypatch.setattr(
        memory,
        "embed_text",
        MagicMock(
            return_value=[1.0] * 1536
        )
    )

    monkeypatch.setattr(
        memory,
        "retrieve_cases",
        MagicMock(
            return_value=[historical_case]
        )
    )

    client.responses.parse.return_value = (
        SimpleNamespace(
            status="completed",
            output_parsed=valid_draft
        )
    )

    result = run_case_memory(
        request=memory_request,
        client=client,
        model="test-model",
        config=EmbeddingConfig()
    )

    assert result.status == "recommendation"

    assert result.requires_human_review

    assert len(result.steps) == 1

    assert result.steps[0].source_id == (
        result.retrieved_cases[0].grievance_id
    )


def test_model_abstention(
    memory_request,
    policy,
    historical_case
):

    client = MagicMock()

    client.responses.parse.return_value = (
        SimpleNamespace(
            status="completed",
            output_parsed=RecommendationDraft(
                steps=[]
            )
        )
    )

    draft = generate_recommendation(
        request=memory_request,
        policy=policy,
        cases=[historical_case],
        client=client,
        model="test-model"
    )

    assert draft.steps == []