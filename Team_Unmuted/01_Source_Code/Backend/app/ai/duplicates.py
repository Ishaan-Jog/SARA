from dataclasses import dataclass
from datetime import datetime

from collections.abc import Sequence

from openai import OpenAI

from app.schemas import ComplaintCreate

from app.ai.embeddings import (
    EmbeddingConfig,
    embed_texts
)

from app.ai.similarity import cosine_scores


@dataclass(frozen=True)
class ComplaintSnapshot:

    complaint_id: int | None

    title: str

    description: str

    category_code: str

    locality: str

    taluka: str

    pincode: str | None

    reported_at: datetime


@dataclass(frozen=True)
class DuplicateMatch:

    complaint_id: int

    similarity: float


def snapshot_from_payload(
    data: ComplaintCreate,
    reported_at: datetime
) -> ComplaintSnapshot:

    return ComplaintSnapshot(
        complaint_id=None,

        title=data.title,

        description=data.description,

        category_code=data.category_code,

        locality=data.location.locality,

        taluka=data.location.taluka,

        pincode=data.location.pincode,

        reported_at=reported_at
    )


def normalize_location(value: str) -> str:

    return " ".join(
        value.casefold().split()
    )


def complaint_text(
    complaint: ComplaintSnapshot
) -> str:

    return (
        f"{complaint.title}\n"
        f"{complaint.description}"
    ).strip()


def validate_timestamp(
    value: datetime
) -> None:

    if (
        value.tzinfo is None
        or value.utcoffset() is None
    ):

        raise ValueError(
            "Complaint timestamps must be timezone-aware."
        )


def metadata_matches(
    incoming: ComplaintSnapshot,
    candidate: ComplaintSnapshot,
    window_hours: int = 72
) -> bool:

    validate_timestamp(incoming.reported_at)

    validate_timestamp(candidate.reported_at)

    if candidate.complaint_id is None:

        return False

    if incoming.complaint_id == candidate.complaint_id:

        return False


    if incoming.category_code != candidate.category_code:

        return False


    incoming_locality = normalize_location(
        incoming.locality
    )

    candidate_locality = normalize_location(
        candidate.locality
    )

    if (
        not incoming_locality
        or incoming_locality != candidate_locality
    ):

        return False


    incoming_taluka = normalize_location(
        incoming.taluka
    )

    candidate_taluka = normalize_location(
        candidate.taluka
    )

    if (
        not incoming_taluka
        or incoming_taluka != candidate_taluka
    ):

        return False


    if (
        incoming.pincode
        and candidate.pincode
        and incoming.pincode != candidate.pincode
    ):

        return False


    hours_apart = (
        incoming.reported_at
        - candidate.reported_at
    ).total_seconds() / 3600


    return 0 <= hours_apart <= window_hours


def find_duplicate_candidates(
    incoming: ComplaintSnapshot,
    historical: Sequence[ComplaintSnapshot],
    client: OpenAI,
    config: EmbeddingConfig = EmbeddingConfig(),
    threshold: float = 0.80,
    window_hours: int = 72,
    top_k: int = 5
) -> list[DuplicateMatch]:

    if not -1.0 <= threshold <= 1.0:

        raise ValueError(
            "Similarity threshold must be between -1 and 1."
        )

    if window_hours <= 0:

        raise ValueError(
            "Time window must be positive."
        )

    if top_k <= 0:

        raise ValueError(
            "top_k must be positive."
        )

    validate_timestamp(incoming.reported_at)


    eligible = [
        complaint
        for complaint in historical
        if metadata_matches(
            incoming,
            complaint,
            window_hours
        )
    ]


    if not eligible:

        return []


    texts = [
        complaint_text(incoming),

        *[
            complaint_text(complaint)
            for complaint in eligible
        ]
    ]


    vectors = embed_texts(
        texts=texts,
        client=client,
        config=config
    )


    scores = cosine_scores(
        query=vectors[0],
        candidates=vectors[1:]
    )


    matches = []

    for complaint, score in zip(
        eligible,
        scores
    ):

        if (
            score >= threshold
            and complaint.complaint_id is not None
        ):

            matches.append(
                DuplicateMatch(
                    complaint_id=complaint.complaint_id,
                    similarity=float(score)
                )
            )


    matches.sort(
        key=lambda match: (
            -match.similarity,
            match.complaint_id
        )
    )

    return matches[:top_k]