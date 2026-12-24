import numpy as np

from numpy.typing import ArrayLike, NDArray


def normalize_vector(
    vector: ArrayLike
) -> NDArray[np.float64]:

    vector = np.asarray(
        vector,
        dtype=np.float64
    )

    if vector.ndim != 1:

        raise ValueError(
            "Expected a one-dimensional vector."
        )

    if vector.size == 0:

        raise ValueError(
            "Vector cannot be empty."
        )

    if not np.all(np.isfinite(vector)):

        raise ValueError(
            "Vector contains invalid numerical values."
        )

    magnitude = np.linalg.norm(vector)

    if magnitude == 0 or not np.isfinite(magnitude):

        raise ValueError(
            "Invalid or zero vector magnitude."
        )

    return vector / magnitude


def cosine_similarity(
    a: ArrayLike,
    b: ArrayLike
) -> float:

    a_normalized = normalize_vector(a)

    b_normalized = normalize_vector(b)

    if a_normalized.shape != b_normalized.shape:

        raise ValueError(
            "Vector dimensions must match."
        )

    similarity = np.dot(
        a_normalized,
        b_normalized
    )

    return float(
        np.clip(similarity, -1.0, 1.0)
    )


def cosine_distance(
    a: ArrayLike,
    b: ArrayLike
) -> float:

    return 1.0 - cosine_similarity(a, b)


def cosine_scores(
    query: ArrayLike,
    candidates: ArrayLike
) -> NDArray[np.float64]:

    query = normalize_vector(query)

    matrix = np.asarray(
        candidates,
        dtype=np.float64
    )

    if matrix.ndim != 2:

        raise ValueError(
            "Candidates must be a two-dimensional matrix."
        )

    if matrix.shape[1] != query.shape[0]:

        raise ValueError(
            "Vector dimensions must match."
        )

    if not np.all(np.isfinite(matrix)):

        raise ValueError(
            "Candidate matrix contains invalid values."
        )

    norms = np.linalg.norm(
        matrix,
        axis=1,
        keepdims=True
    )

    if np.any(norms == 0) or not np.all(np.isfinite(norms)):

        raise ValueError(
            "Candidate matrix contains invalid or zero vectors."
        )

    normalized_matrix = matrix / norms

    scores = normalized_matrix @ query

    return np.clip(scores, -1.0, 1.0)