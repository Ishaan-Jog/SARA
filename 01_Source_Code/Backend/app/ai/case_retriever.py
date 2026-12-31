import re
import numpy as np
from app.ai.guard import cleared_history, event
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
    auto_resolution_allowed: bool = True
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


def usable(case: RetrievedCase, category_id: str) -> bool:
    return (
        case.category_id == category_id
        and bool(re.fullmatch(r"GRV-[0-9]{1,12}", case.grievance_id))
        and case.status in {"Resolved", "Closed"}
        and case.resolution_actor == "HUMAN_OFFICER"
        and -1 <= case.similarity <= 1
        and cleared_history(case)
    )


def get_category_policy(
    db: Session,
    category_id: str
) -> CategoryPolicy:

    statement = text(
        """
        SELECT category_id, category, subcategory, responsible_department_id,
               sensitive, identity_hiding, auto_resolution_allowed, policy_note
        FROM (
            -- The ACTIVE policy version wins over the V1 master (Extension 01).
            SELECT pc.category_id, pc.category, pc.subcategory, pc.responsible_department_id,
                   pc.sensitive, pc.identity_hiding, pc.auto_resolution_allowed, pc.policy_note, 0 AS rank
            FROM policy_categories pc
            JOIN policy_versions pv ON pv.version = pc.version AND pv.is_active
            WHERE pc.category_id = :category_id
            UNION ALL
            SELECT category_id, category, subcategory, responsible_department_id,
                   sensitive, identity_hiding, auto_resolution_allowed, policy_note, 1
            FROM demo_categories
            WHERE category_id = :category_id
        ) rules
        ORDER BY rank
        LIMIT 1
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

        JOIN demo_categories m ON m.category_id=h.category_id
        WHERE h.category_id = :category_id AND m.auto_resolution_allowed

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
            "top_k": top_k + 20
        }
    ).mappings().all()

    results = []
    excluded = False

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

        case = RetrievedCase(
                grievance_id=row["grievance_id"],
                complaint_text=row["complaint_text"],
                resolution_text=row["resolution_text"],
                category_id=row["category_id"],
                status=row["status"],
                citizen_feedback=row["citizen_feedback"],
                resolution_actor=row["resolution_actor"],
                similarity=similarity
        )
        if not usable(case, category_id):
            excluded = True
            continue
        results.append(case)
        if len(results) == top_k:
            break
    if excluded:
        event(db, "SUSPICIOUS_RETRIEVED_CONTEXT", source="RETRIEVED_CASE",
              action="retrieve", decision="EXCLUDE_CONTEXT")
    return results