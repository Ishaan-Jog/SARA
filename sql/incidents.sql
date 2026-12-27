BEGIN;


-- 1. Shared incidents

CREATE TABLE IF NOT EXISTS incidents (

    id SERIAL PRIMARY KEY,

    root_complaint_id INTEGER NOT NULL UNIQUE
        REFERENCES complaints(id),

    created_by INTEGER NOT NULL
        REFERENCES users(id),

    created_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP
);


-- 2. Independent grievance memberships

CREATE TABLE IF NOT EXISTS incident_members (

    complaint_id INTEGER PRIMARY KEY
        REFERENCES complaints(id),

    incident_id INTEGER NOT NULL
        REFERENCES incidents(id),

    added_by INTEGER NOT NULL
        REFERENCES users(id),

    added_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP
);


CREATE INDEX IF NOT EXISTS incident_members_incident_idx
ON incident_members(incident_id);


-- 3. Duplicate proposals

CREATE TABLE IF NOT EXISTS duplicate_proposals (

    id SERIAL PRIMARY KEY,

    incoming_id INTEGER NOT NULL
        REFERENCES complaints(id),

    anchor_id INTEGER NOT NULL
        REFERENCES complaints(id),

    semantic_similarity DOUBLE PRECISION NOT NULL
        CHECK (
            semantic_similarity BETWEEN -1 AND 1
        ),

    hours_apart DOUBLE PRECISION NOT NULL
        CHECK (hours_apart >= 0),

    duplicate_score DOUBLE PRECISION NOT NULL
        CHECK (
            duplicate_score BETWEEN 0 AND 1
        ),

    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (
            status IN (
                'pending',
                'approved',
                'rejected'
            )
        ),

    proposed_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    reviewed_at TIMESTAMPTZ,

    reviewed_by INTEGER
        REFERENCES users(id),

    review_note TEXT,

    incident_id INTEGER
        REFERENCES incidents(id),

    CHECK (incoming_id <> anchor_id),

    UNIQUE (incoming_id, anchor_id),

    CHECK (
        (
            status = 'pending'
            AND reviewed_by IS NULL
            AND reviewed_at IS NULL
            AND review_note IS NULL
            AND incident_id IS NULL
        )

        OR

        (
            status = 'approved'
            AND reviewed_by IS NOT NULL
            AND reviewed_at IS NOT NULL
            AND review_note IS NOT NULL
            AND incident_id IS NOT NULL
        )

        OR

        (
            status = 'rejected'
            AND reviewed_by IS NOT NULL
            AND reviewed_at IS NOT NULL
            AND review_note IS NOT NULL
            AND incident_id IS NULL
        )
    )
);


CREATE INDEX IF NOT EXISTS duplicate_proposals_status_idx
ON duplicate_proposals(status);


-- 4. Practice category mapping.
-- Converts existing MiniSARA codes into the
-- illustrative HackFusion Category Master IDs.

CREATE OR REPLACE VIEW duplicate_category_policy AS

SELECT
    c.id AS category_id,

    m.demo_category_id,

    p.sensitive,
    p.identity_hiding

FROM categories c

JOIN (
    VALUES
        ('pothole', 'C001'),
        ('water_leakage', 'C003'),
        ('drainage', 'C008'),
        ('streetlight', 'C009')
) AS m(category_code, demo_category_id)

    ON c.code = m.category_code

JOIN demo_categories p

    ON p.category_id = m.demo_category_id;


-- 5. Eligible complaints and their embeddings

CREATE OR REPLACE VIEW duplicate_eligible AS

SELECT

    c.id,

    c.title,
    c.description,

    c.category_id,
    c.department_id,

    LOWER(
        BTRIM(
            REGEXP_REPLACE(
                c.taluka,
                '[[:space:]]+',
                ' ',
                'g'
            )
        )
    ) AS taluka_key,

    LOWER(
        BTRIM(
            REGEXP_REPLACE(
                c.locality,
                '[[:space:]]+',
                ' ',
                'g'
            )
        )
    ) AS locality_key,

    NULLIF(
        BTRIM(c.pincode),
        ''
    ) AS pincode_key,

    c.created_at,

    e.embedding,
    e.source_hash

FROM complaints c

JOIN complaint_embeddings e

    ON e.complaint_id = c.id

JOIN duplicate_category_policy p

    ON p.category_id = c.category_id

WHERE c.status IN (
    'Pending',
    'Assigned',
    'In Progress'
)

AND p.sensitive = FALSE

AND p.identity_hiding = FALSE

AND e.embedding_model = 'text-embedding-3-small'

AND BTRIM(c.locality) <> ''

AND BTRIM(c.taluka) <> ''

AND c.created_at IS NOT NULL;


COMMIT;