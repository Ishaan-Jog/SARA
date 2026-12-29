from app.authorization import protected
from app.ai.guard import plain, public_terms, scan
from dataclasses import dataclass
import hashlib
from collections.abc import Sequence
import numpy as np
from openai import OpenAI
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from app.database import SessionLocal
from app.models import Complaint, ComplaintEmbedding
from app.ai.embeddings import (
    EmbeddingConfig,
    embed_text
)

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536

@dataclass(frozen=True)
class SearchResult:
    complaint_id: int
    title: str
    distance: float
    similarity: float


def prepare_complaint_text(
    title: str,
    description: str
) -> str:

    return f"{title.strip()}\n{description.strip()}".strip()


def calculate_source_hash(text: str) -> str:

    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


def validate_config(
    config: EmbeddingConfig
) -> None:

    if config.model != EMBEDDING_MODEL:
        raise ValueError(
            f"Expected embedding model {EMBEDDING_MODEL}"
        )

    if config.dimensions != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSIONS} dimensions"
        )


def validate_embedding(
    embedding: Sequence[float] | np.ndarray
) -> list[float]:

    vector = np.asarray(
        embedding,
        dtype=np.float32
    )

    if vector.shape != (EMBEDDING_DIMENSIONS,):
        raise ValueError(
            f"Expected a one-dimensional vector "
            f"with {EMBEDDING_DIMENSIONS} elements"
        )

    if not np.all(np.isfinite(vector)):
        raise ValueError(
            "Embedding must contain finite values"
        )

    if not np.any(vector):
        raise ValueError(
            "Embedding must not be a zero vector"
        )

    return vector.tolist()


def upsert_embedding(
    db: Session,
    complaint_id: int,
    embedding: Sequence[float] | np.ndarray,
    source_text: str
) -> None:

    vector = validate_embedding(embedding)

    stmt = insert(ComplaintEmbedding).values(
        complaint_id=complaint_id,
        embedding=vector,
        embedding_model=EMBEDDING_MODEL,
        source_hash=calculate_source_hash(source_text)
    )

    stmt = stmt.on_conflict_do_update(
        index_elements=[
            ComplaintEmbedding.complaint_id
        ],
        set_={
            "embedding": stmt.excluded.embedding,
            "embedding_model": stmt.excluded.embedding_model,
            "source_hash": stmt.excluded.source_hash,
            "indexed_at": func.now()
        }
    )

    db.execute(stmt)


def index_complaint(
    complaint_id: int,
    client: OpenAI,
    config: EmbeddingConfig
) -> bool:

    validate_config(config)

    with SessionLocal() as db:

        complaint = db.get(
            Complaint,
            complaint_id
        )

        if complaint is None:
            raise ValueError("Complaint not found")

        if complaint.restricted or protected(db, complaint.category_id):
            raise ValueError("Report requires human review")
        source_text = prepare_complaint_text(
            complaint.title,
            complaint.description
        )

        source_hash = calculate_source_hash(
            source_text
        )

        existing = db.get(
            ComplaintEmbedding,
            complaint_id
        )

        if (
            existing is not None
            and existing.source_hash == source_hash
            and existing.embedding_model == config.model
        ):
            return False

    cleared = public_terms(source_text)
    if scan(source_text).suspicious or not cleared:
        raise ValueError("Report requires human review")
    vector = embed_text(
        text=cleared,
        client=client,
        config=config
    )

    with SessionLocal() as db:

        stmt = (
            select(Complaint)
            .where(Complaint.id == complaint_id)
            .with_for_update()
        )

        complaint = db.execute(
            stmt
        ).scalar_one_or_none()

        if complaint is None:
            raise ValueError(
                "Complaint was deleted during indexing"
            )

        current_text = prepare_complaint_text(
            complaint.title,
            complaint.description
        )

        if complaint.restricted or protected(db, complaint.category_id, lock=True):
            raise ValueError("Report requires human review")
        if current_text != source_text:
            raise ValueError(
                "Complaint changed during indexing. Retry."
            )

        upsert_embedding(
            db=db,
            complaint_id=complaint_id,
            embedding=vector,
            source_text=source_text
        )

        db.commit()

    return True


def search_my_complaints(
    db: Session,
    citizen_id: int,
    query_embedding: Sequence[float] | np.ndarray,
    top_k: int = 5,
    min_similarity: float = 0.0
) -> list[SearchResult]:

    vector = validate_embedding(
        query_embedding
    )

    if not 1 <= top_k <= 50:
        raise ValueError(
            "top_k must be between 1 and 50"
        )

    if not -1.0 <= min_similarity <= 1.0:
        raise ValueError(
            "Similarity must be between -1 and 1"
        )

    distance = (
        ComplaintEmbedding.embedding.cosine_distance(
            vector
        )
    )

    stmt = (
        select(
            Complaint.id,
            Complaint.title,
            distance.label("distance")
        )
        .join(
            ComplaintEmbedding,
            Complaint.id ==
            ComplaintEmbedding.complaint_id
        )
        .where(
            Complaint.citizen_id == citizen_id,
            ComplaintEmbedding.embedding_model ==
            EMBEDDING_MODEL,
            distance <= 1.0 - min_similarity
        )
        .order_by(distance)
        .limit(top_k)
    )

    rows = db.execute(stmt).all()

    return [
        SearchResult(
            complaint_id=complaint_id,
            title=plain(title),
            distance=float(distance_value),
            similarity=float(
                np.clip(
                    1.0 - distance_value,
                    -1.0,
                    1.0
                )
            )
        )
        for complaint_id, title, distance_value in rows
    ]