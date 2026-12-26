BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;


-- 1. Department directory

CREATE TABLE IF NOT EXISTS demo_departments (
    department_id TEXT PRIMARY KEY,
    department_name TEXT NOT NULL,
    service_scope TEXT NOT NULL,
    jurisdiction_type TEXT NOT NULL,
    jurisdiction_mapping TEXT NOT NULL,
    contact_email_demo TEXT NOT NULL,
    contact_channel TEXT NOT NULL,
    mock_webhook_id TEXT NOT NULL,
    is_real_contact BOOLEAN NOT NULL,
    notes TEXT NOT NULL
);


-- 2. Category Master

CREATE TABLE IF NOT EXISTS demo_categories (
    category_id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,

    responsible_department_id TEXT NOT NULL
        REFERENCES demo_departments(department_id),

    responsible_department TEXT NOT NULL,
    default_assignee TEXT NOT NULL,

    sla_days INTEGER NOT NULL
        CHECK (sla_days > 0),

    sensitive BOOLEAN NOT NULL,
    identity_hiding BOOLEAN NOT NULL,

    default_priority TEXT NOT NULL
        CHECK (
            default_priority IN (
                'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
            )
        ),

    auto_resolution_allowed BOOLEAN NOT NULL,
    policy_note TEXT NOT NULL
);


-- 3. Historical grievance records

CREATE TABLE IF NOT EXISTS demo_grievances (
    grievance_id TEXT PRIMARY KEY,

    complaint_text TEXT NOT NULL,

    category_id TEXT NOT NULL
        REFERENCES demo_categories(category_id),

    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,

    department_id TEXT NOT NULL
        REFERENCES demo_departments(department_id),

    broad_location_taluka TEXT NOT NULL,
    broad_location_locality TEXT NOT NULL,

    submission_date DATE NOT NULL,
    resolution_date DATE,

    status TEXT NOT NULL
        CHECK (
            status IN (
                'Submitted',
                'In Progress',
                'Resolved',
                'Closed'
            )
        ),

    resolution_text TEXT NOT NULL,
    citizen_feedback TEXT NOT NULL,

    priority TEXT NOT NULL
        CHECK (
            priority IN (
                'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
            )
        ),

    sla_days INTEGER NOT NULL
        CHECK (sla_days > 0),

    sensitive BOOLEAN NOT NULL,
    identity_hiding BOOLEAN NOT NULL,

    resolution_actor TEXT NOT NULL
        CHECK (
            resolution_actor IN (
                'HUMAN_OFFICER',
                'AI_SYSTEM_DEMO',
                'NOT_RESOLVED'
            )
        ),

    ai_auto_closed BOOLEAN NOT NULL,

    data_origin TEXT NOT NULL
        CHECK (data_origin = 'SYNTHETIC_DEMO'),

    CHECK (
        resolution_date IS NULL
        OR resolution_date >= submission_date
    )
);


-- 4. Historical grievance embeddings

CREATE TABLE IF NOT EXISTS demo_case_embeddings (
    grievance_id TEXT PRIMARY KEY
        REFERENCES demo_grievances(grievance_id)
        ON DELETE CASCADE,

    embedding VECTOR(1536) NOT NULL,

    embedding_model TEXT NOT NULL
        CHECK (
            embedding_model = 'text-embedding-3-small'
        ),

    indexed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CHECK (vector_norm(embedding) > 0)
);


-- 5. Metadata search index

CREATE INDEX IF NOT EXISTS demo_grievances_category_idx
ON demo_grievances(category_id);


-- 6. Eligible RAG evidence

CREATE OR REPLACE VIEW demo_rag_eligible AS
SELECT h.*
FROM demo_grievances h

JOIN demo_categories c
    ON c.category_id = h.category_id

WHERE h.status IN ('Resolved', 'Closed')

  AND h.resolution_date IS NOT NULL

  AND TRIM(h.resolution_text) <> ''

  AND h.resolution_actor = 'HUMAN_OFFICER'

  AND h.ai_auto_closed = FALSE

  AND h.sensitive = FALSE
  AND h.identity_hiding = FALSE

  AND c.sensitive = FALSE
  AND c.identity_hiding = FALSE

  AND h.data_origin = 'SYNTHETIC_DEMO';

COMMIT;