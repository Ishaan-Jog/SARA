import numpy as np
from pydantic import BaseModel
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import text, bindparam
from sqlalchemy.orm import Session
from app.ai.vector_store import (
    EMBEDDING_MODEL,
    EMBEDDING_DIMENSIONS,
    validate_embedding
)

class CategoryPolicy(BaseModel):
    category_id: str
    category: str
    subcategory: str
    responsible_department_id: str
    sensitive: bool
    identity_hiding: bool
    policy_note: str


class RetrievedCase(BaseModel):

    grievance_id: str

    complaint_text: str
    resolution_text: str

    category_id: str
    status: str

    citizen_feedback: str
    resolution_actor: str

    similarity: float


def get_category_policy(
    db: Session,
    category_id: str
) -> CategoryPolicy:

    statement = text(
        """
        SELECT
            category_id,
            category,
            subcategory,
            responsible_department_id,
            sensitive,
            identity_hiding,
            policy_note

        FROM demo_categories

        WHERE category_id = :category_id
        """
    )

    row = db.execute(
        statement,
        {"category_id": category_id}
    ).mappings().one_or_none()

    if row is None:

        raise ValueError(
            "Unknown historical category ID"
        )

    return CategoryPolicy.model_validate(
        dict(row)
    )


def retrieve_cases(
    db: Session,
    query_embedding,
    category_id: str,
    top_k: int = 5,
    min_similarity: float = 0.45
) -> list[RetrievedCase]:

    if not 1 <= top_k <= 10:

        raise ValueError(
            "top_k must be between 1 and 10"
        )

    if not -1.0 <= min_similarity <= 1.0:

        raise ValueError(
            "Invalid similarity threshold"
        )

    vector = validate_embedding(
        query_embedding
    )

    statement = text(
        """
        SELECT
            h.grievance_id,
            h.complaint_text,
            h.resolution_text,
            h.category_id,
            h.status,
            h.citizen_feedback,
            h.resolution_actor,

            e.embedding <=> :query_embedding
                AS distance

        FROM demo_rag_eligible h

        JOIN demo_case_embeddings e
            ON e.grievance_id = h.grievance_id

        WHERE h.category_id = :category_id

          AND e.embedding_model = :embedding_model

        ORDER BY
            e.embedding <=> :query_embedding

        LIMIT :top_k
        """
    ).bindparams(
        bindparam(
            "query_embedding",
            type_=VECTOR(EMBEDDING_DIMENSIONS)
        )
    )

    rows = db.execute(
        statement,
        {
            "query_embedding": vector,
            "category_id": category_id,
            "embedding_model": EMBEDDING_MODEL,
            "top_k": top_k
        }
    ).mappings().all()

    results = []

    for row in rows:

        similarity = float(
            np.clip(
                1.0 - row["distance"],
                -1.0,
                1.0
            )
        )

        if similarity < min_similarity:
            continue

        results.append(
            RetrievedCase(
                grievance_id=row["grievance_id"],
                complaint_text=row["complaint_text"],
                resolution_text=row["resolution_text"],
                category_id=row["category_id"],
                status=row["status"],
                citizen_feedback=row["citizen_feedback"],
                resolution_actor=row["resolution_actor"],
                similarity=similarity
            )
        )

    return results