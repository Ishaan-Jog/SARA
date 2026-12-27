import pytest

from app.ai.duplicate_scoring import (
    calculate_duplicate_score
)


def test_duplicate_score_calculation():

    result = calculate_duplicate_score(
        similarity=0.92,
        hours_apart=24
    )

    assert result.temporal_similarity == (
        pytest.approx(2 / 3)
    )

    assert result.score == (
        pytest.approx(0.8693333333)
    )

    assert result.qualifies is True


@pytest.mark.parametrize(
    "similarity, hours_apart, expected",
    [
        (1.00, 0, True),

        (0.80, 0, True),

        (0.79, 0, False),

        (0.80, 72, False),

        (0.94, 72, True),

        (1.00, 73, False),

        (0.20, 1, False)
    ]
)
def test_duplicate_thresholds(
    similarity,
    hours_apart,
    expected
):

    result = calculate_duplicate_score(
        similarity,
        hours_apart
    )

    assert result.qualifies is expected


@pytest.mark.parametrize(
    "similarity, hours_apart",
    [
        (1.1, 10),

        (-1.1, 10),

        (float("nan"), 10),

        (float("inf"), 10),

        (0.9, -1),

        (0.9, float("nan"))
    ]
)
def test_invalid_duplicate_inputs(
    similarity,
    hours_apart
):

    with pytest.raises(ValueError):

        calculate_duplicate_score(
            similarity,
            hours_apart
        )


def test_negative_similarity():

    result = calculate_duplicate_score(
        similarity=-0.5,
        hours_apart=0
    )

    assert result.semantic_similarity == -0.5

    assert result.score == (
        pytest.approx(0.2)
    )

    assert result.qualifies is False