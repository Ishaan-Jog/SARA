BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS complaint_embeddings (
    complaint_id INTEGER PRIMARY KEY,

    embedding VECTOR(1536) NOT NULL,

    embedding_model TEXT NOT NULL,

    source_hash CHAR(64) NOT NULL,

    indexed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_embedding_complaint
        FOREIGN KEY (complaint_id)
        REFERENCES complaints(id)
        ON DELETE CASCADE,

    CONSTRAINT ck_embedding_model
        CHECK (embedding_model = 'text-embedding-3-small'),

    CONSTRAINT ck_embedding_nonzero
        CHECK (vector_norm(embedding) > 0)
);

COMMIT;