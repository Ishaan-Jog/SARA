from dataclasses import replace
from datetime import datetime, timezone, timedelta

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from app.ai.llm import LLMError

from app.ai.similarity import (
    normalize_vector,
    cosine_similarity,
    cosine_distance,
    cosine_scores
)

from app.ai.embeddings import (
    EmbeddingConfig,
    embed_texts
)

from app.ai.duplicates import (
    ComplaintSnapshot,
    metadata_matches,
    find_duplicate_candidates
)


def test_vector_normalization():

    vector = normalize_vector([3, 4])

    assert np.allclose(
        vector,
        [0.6, 0.8]
    )

    assert np.linalg.norm(vector) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "a, b, expected",
    [
        ([1, 2], [2, 1], 0.8),

        ([1, 0], [1, 0], 1.0),

        ([1, 0], [0, 1], 0.0),

        ([1, 0], [-1, 0], -1.0),

        ([1, 2], [10, 20], 1.0)
    ]
)
def test_cosine_similarity(
    a,
    b,
    expected
):

    assert cosine_similarity(
        a,
        b
    ) == pytest.approx(expected)


def test_cosine_distance():

    assert cosine_distance(
        [1, 2],
        [2, 1]
    ) == pytest.approx(0.2)


@pytest.mark.parametrize(
    "a, b",
    [
        ([0, 0], [1, 0]),

        ([1, 2], [1, 2, 3]),

        ([float("nan"), 1], [1, 0]),

        ([], [])
    ]
)
def test_invalid_vectors(a, b):

    with pytest.raises(ValueError):

        cosine_similarity(a, b)


def test_cosine_scores():

    scores = cosine_scores(
        query=[1, 0],

        candidates=[
            [1, 0],
            [0, 1],
            [-1, 0]
        ]
    )

    assert np.allclose(
        scores,
        [1.0, 0.0, -1.0]
    )


def test_batch_embeddings():

    client = Mock()

    config = EmbeddingConfig(
        dimensions=2
    )

    client.embeddings.create.return_value = SimpleNamespace(
        data=[
            SimpleNamespace(
                index=1,
                embedding=[0.0, 1.0]
            ),

            SimpleNamespace(
                index=0,
                embedding=[1.0, 0.0]
            )
        ]
    )

    result = embed_texts(
        texts=[
            "Water leakage",
            "Broken streetlight"
        ],

        client=client,

        config=config
    )

    assert result.shape == (2, 2)

    assert np.allclose(
        result,
        [
            [1.0, 0.0],
            [0.0, 1.0]
        ]
    )

    client.embeddings.create.assert_called_once()


def test_invalid_embedding_dimensions():

    client = Mock()

    client.embeddings.create.return_value = SimpleNamespace(
        data=[
            SimpleNamespace(
                index=0,

                embedding=[1.0, 0.0, 0.0]
            )
        ]
    )

    with pytest.raises(
        LLMError,
        match="dimensions"
    ):

        embed_texts(
            texts=["Water leakage"],

            client=client,

            config=EmbeddingConfig(
                dimensions=2
            )
        )


def test_empty_embedding_input():

    client = Mock()

    with pytest.raises(ValueError):

        embed_texts(
            texts=["   "],

            client=client
        )

    client.embeddings.create.assert_not_called()


@pytest.fixture
def incoming():

    return ComplaintSnapshot(
        complaint_id=None,

        title="Water pipeline leakage",

        description="Water leaking near a school.",

        category_code="water_leakage",

        locality="Pimpri",

        taluka="Haveli",

        pincode="411018",

        reported_at=datetime(
            2026, 12, 24, 10, 0,

            tzinfo=timezone.utc
        )
    )


def test_metadata_filter(incoming):

    candidate = replace(
        incoming,

        complaint_id=101,

        reported_at=(
            incoming.reported_at
            - timedelta(hours=10)
        )
    )

    assert metadata_matches(
        incoming,
        candidate
    )

    assert not metadata_matches(
        incoming,

        replace(
            candidate,
            locality="Nashik"
        )
    )

    assert not metadata_matches(
        incoming,

        replace(
            candidate,
            category_code="streetlight"
        )
    )

    assert not metadata_matches(
        incoming,

        replace(
            candidate,

            reported_at=(
                incoming.reported_at
                - timedelta(days=10)
            )
        )
    )


def test_duplicate_detection(incoming):

    client = Mock()

    historical = [
        replace(
            incoming,
            complaint_id=101
        ),

        replace(
            incoming,
            complaint_id=102,
            description="An unrelated incident."
        ),

        replace(
            incoming,
            complaint_id=103,
            locality="Nashik"
        )
    ]

    client.embeddings.create.return_value = (
        SimpleNamespace(
            data=[
                SimpleNamespace(
                    index=0,
                    embedding=[1.0, 0.0]
                ),

                SimpleNamespace(
                    index=1,
                    embedding=[1.0, 0.0]
                ),

                SimpleNamespace(
                    index=2,
                    embedding=[0.0, 1.0]
                )
            ]
        )
    )

    matches = find_duplicate_candidates(
        incoming=incoming,

        historical=historical,

        client=client,

        config=EmbeddingConfig(
            dimensions=2
        ),

        threshold=0.80
    )

    assert len(matches) == 1

    assert matches[0].complaint_id == 101

    assert matches[0].similarity == pytest.approx(1.0)

    arguments = (
        client.embeddings.create.call_args.kwargs
    )

    assert len(arguments["input"]) == 3


def test_no_eligible_candidates(incoming):

    client = Mock()

    historical = [
        replace(
            incoming,

            complaint_id=101,

            locality="Nashik"
        )
    ]

    results = find_duplicate_candidates(
        incoming=incoming,

        historical=historical,

        client=client
    )

    assert results == []

    client.embeddings.create.assert_not_called()