import math
from dataclasses import dataclass

WINDOW_HOURS = 72
MIN_SEMANTIC_SIMILARITY = 0.80
MIN_DUPLICATE_SCORE = 0.75
SEMANTIC_WEIGHT = 0.80
TEMPORAL_WEIGHT = 0.20

@dataclass(frozen=True)
class DuplicateScore:
    semantic_similarity: float
    temporal_similarity: float
    hours_apart: float
    score: float
    qualifies: bool


def calculate_duplicate_score(
    similarity: float,
    hours_apart: float
) -> DuplicateScore:

    if not math.isfinite(similarity):
        raise ValueError(
            "Similarity must be finite"
        )

    if not -1.0 <= similarity <= 1.0:
        raise ValueError(
            "Similarity must be between -1 and 1"
        )

    if (
        not math.isfinite(hours_apart)
        or hours_apart < 0
    ):
        raise ValueError(
            "Invalid time difference"
        )

    semantic = max(
        0.0,
        similarity
    )

    temporal = max(
        0.0,
        1.0 - hours_apart / WINDOW_HOURS
    )

    score = (
        SEMANTIC_WEIGHT * semantic
        +
        TEMPORAL_WEIGHT * temporal
    )

    qualifies = (
        hours_apart <= WINDOW_HOURS
        and similarity >= MIN_SEMANTIC_SIMILARITY
        and score >= MIN_DUPLICATE_SCORE
    )

    return DuplicateScore(
        semantic_similarity=similarity,
        temporal_similarity=temporal,
        hours_apart=hours_apart,
        score=score,
        qualifies=qualifies
    )