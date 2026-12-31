from openai import OpenAI
from app.ai.guard import cleared_history, event
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import text, bindparam
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.ai.llm import create_client
from app.ai.embeddings import (
    EmbeddingConfig,
    embed_texts
)
from app.ai.vector_store import (
    EMBEDDING_MODEL,
    EMBEDDING_DIMENSIONS,
    validate_config,
    validate_embedding
)


def store_case_embedding(
    db: Session,
    grievance_id: str,
    embedding
) -> None:

    vector = validate_embedding(
        embedding
    )

    statement = text(
        """
        INSERT INTO demo_case_embeddings (
            grievance_id,
            embedding,
            embedding_model
        )
        VALUES (
            :grievance_id,
            :embedding,
            :embedding_model
        )
        ON CONFLICT (grievance_id)
        DO NOTHING
        """
    ).bindparams(
        bindparam(
            "embedding",
            type_=VECTOR(EMBEDDING_DIMENSIONS)
        )
    )

    db.execute(
        statement,
        {
            "grievance_id": grievance_id,
            "embedding": vector,
            "embedding_model": EMBEDDING_MODEL
        }
    )


def index_history(
    client: OpenAI,
    config: EmbeddingConfig
) -> int:

    validate_config(config)

    with SessionLocal() as db:

        rows = db.execute(
            text(
                """
                SELECT
                    h.grievance_id,
                    h.complaint_text, h.resolution_text, h.category_id, h.citizen_feedback
                FROM demo_rag_eligible h

                JOIN demo_categories m ON m.category_id=h.category_id
                LEFT JOIN demo_case_embeddings e
                    ON e.grievance_id = h.grievance_id

                WHERE e.grievance_id IS NULL AND m.auto_resolution_allowed

                ORDER BY h.grievance_id
                """
            )
        ).all()

        eligible = [r for r in rows if cleared_history(r)]
        if len(eligible) != len(rows):
            event(db, "SUSPICIOUS_RETRIEVED_CONTEXT", source="RETRIEVED_CASE",
                  action="index", decision="EXCLUDE_CONTEXT")
        rows = eligible
    if not rows:

        print("All eligible cases are already indexed.")

        return 0

    batch_size = 32

    total = len(rows)
    processed = 0

    print(
        f"Cases requiring embeddings: {total}"
    )

    for start in range(
        0,
        total,
        batch_size
    ):

        batch = rows[
            start:start + batch_size
        ]

        texts = [
            row.complaint_text
            for row in batch
        ]

        vectors = embed_texts(
            texts=texts,
            client=client,
            config=config
        )

        if len(vectors) != len(batch):

            raise ValueError(
                "Embedding count does not match batch"
            )

        with SessionLocal() as db:

            with db.begin():

                for row, vector in zip(
                    batch,
                    vectors
                ):

                    store_case_embedding(
                        db,
                        row.grievance_id,
                        vector
                    )

        processed += len(batch)

        print(
            f"Indexed {processed}/{total} cases"
        )

    return processed


def main():

    client = create_client()

    config = EmbeddingConfig.from_env()

    indexed = index_history(
        client,
        config
    )

    print(
        f"Finished. Processed {indexed} cases."
    )


if __name__ == "__main__":
    main()