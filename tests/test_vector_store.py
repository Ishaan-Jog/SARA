import numpy as np
import pytest

from app.ai.embeddings import EmbeddingConfig

from app.ai.vector_store import (
    EMBEDDING_DIMENSIONS,
    prepare_complaint_text,
    calculate_source_hash,
    validate_config,
    validate_embedding
)


def test_prepare_complaint_text():

    result = prepare_complaint_text(
        title=" Water leakage ",
        description=" Pipeline is broken. "
    )

    assert result == (
        "Water leakage\nPipeline is broken."
    )


def test_source_hash():

    text = "Water pipeline leakage"

    hash1 = calculate_source_hash(text)
    hash2 = calculate_source_hash(text)

    assert hash1 == hash2
    assert len(hash1) == 64


def test_source_hash_changes():

    hash1 = calculate_source_hash(
        "Water pipeline leakage"
    )

    hash2 = calculate_source_hash(
        "Streetlight not working"
    )

    assert hash1 != hash2


def test_valid_embedding():

    vector = np.ones(
        EMBEDDING_DIMENSIONS
    )

    result = validate_embedding(vector)

    assert isinstance(result, list)

    assert len(result) == EMBEDDING_DIMENSIONS


@pytest.mark.parametrize(
    "vector",
    [
        np.ones(3),
        np.zeros(EMBEDDING_DIMENSIONS),
        np.full(EMBEDDING_DIMENSIONS, np.nan),
        np.full(EMBEDDING_DIMENSIONS, np.inf),
        np.ones((1, EMBEDDING_DIMENSIONS))
    ]
)
def test_invalid_embedding(vector):

    with pytest.raises(ValueError):

        validate_embedding(vector)


def test_valid_config():

    config = EmbeddingConfig(
        model="text-embedding-3-small",
        dimensions=1536
    )

    validate_config(config)


def test_invalid_model():

    config = EmbeddingConfig(
        model="text-embedding-3-large",
        dimensions=1536
    )

    with pytest.raises(ValueError):

        validate_config(config)


def test_invalid_dimensions():

    config = EmbeddingConfig(
        model="text-embedding-3-small",
        dimensions=512
    )

    with pytest.raises(ValueError):

        validate_config(config)