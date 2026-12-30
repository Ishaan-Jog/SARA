-- 008: Official catalog bridge + central policy decisions (Phase B).
-- Requires: migration.sql, case_memory.sql (demo_categories), incidents.sql.
-- Safe to re-run.

-- docker/schema.sql empties search_path; name the schema explicitly.
SET search_path = public;

BEGIN;

-- 1. Link live catalog rows to the official dataset IDs (C001..., D001...).
--    No FK: the demo tables are filled later by history_ingest, and an unknown
--    external ID must fail safe (unmapped -> human review), not block inserts.

ALTER TABLE departments
    ADD COLUMN IF NOT EXISTS external_department_id TEXT UNIQUE;

ALTER TABLE categories
    ADD COLUMN IF NOT EXISTS external_category_id TEXT;

CREATE INDEX IF NOT EXISTS categories_external_idx
    ON categories(external_category_id);

-- Practice codes keep the same bridge the duplicate view already uses.
UPDATE categories SET external_category_id = m.ext
FROM (VALUES ('pothole', 'C001'), ('water_leakage', 'C003'),
             ('drainage', 'C008'), ('streetlight', 'C009')) AS m(code, ext)
WHERE categories.code = m.code AND categories.external_category_id IS NULL;


-- 2. One policy view for every live category. mapped = FALSE means the
--    official rules are unknown, which the policy engine treats as human review.

CREATE OR REPLACE VIEW category_policy AS
SELECT
    c.id AS category_id,
    c.code,
    c.external_category_id,
    (p.category_id IS NOT NULL) AS mapped,
    COALESCE(p.sensitive, TRUE) AS sensitive,
    COALESCE(p.identity_hiding, TRUE) AS identity_hiding,
    COALESCE(p.auto_resolution_allowed, FALSE) AS auto_resolution_allowed,
    p.default_priority,
    p.policy_note,
    p.responsible_department_id AS external_department_id
FROM categories c
LEFT JOIN demo_categories p ON p.category_id = c.external_category_id;


-- 2b. Duplicate detection now covers every mapped category (all 30 official ones),
--     not only the 4 practice codes. Same columns and the same result for those 4.
CREATE OR REPLACE VIEW duplicate_category_policy AS
SELECT
    c.id AS category_id,
    c.external_category_id AS demo_category_id,
    p.sensitive,
    p.identity_hiding
FROM categories c
JOIN demo_categories p ON p.category_id = c.external_category_id;


-- 3. Restricted-case clearance for staff (least privilege, default off).

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS restricted_clearance BOOLEAN NOT NULL DEFAULT FALSE;


-- 4. The deterministic policy decision for each live complaint.

CREATE TABLE IF NOT EXISTS complaint_policy_decisions (
    complaint_id INTEGER PRIMARY KEY
        REFERENCES complaints(id) ON DELETE CASCADE,

    queue TEXT NOT NULL
        CHECK (queue IN ('ROUTINE', 'HUMAN_REVIEW', 'RESTRICTED_REVIEW')),

    reason_code TEXT NOT NULL,
    rule_text TEXT NOT NULL,

    mask_identity BOOLEAN NOT NULL,
    external_ai_allowed BOOLEAN NOT NULL,
    ai_may_propose_resolution BOOLEAN NOT NULL,

    external_category_id TEXT,
    policy_version TEXT NOT NULL,

    decided_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- A restricted case can never be eligible for AI-proposed resolution.
    CHECK (queue <> 'RESTRICTED_REVIEW' OR (
        ai_may_propose_resolution = FALSE AND external_ai_allowed = FALSE
    ))
);

CREATE INDEX IF NOT EXISTS complaint_policy_queue_idx
    ON complaint_policy_decisions(queue);

-- 5. Allow the citizen-confirmed final status. docker/schema.sql has a status
--    CHECK without 'Closed'; the test database has none (dropped by test.sql).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'complaints_status_check'
               AND conrelid = 'public.complaints'::regclass) THEN
        ALTER TABLE complaints DROP CONSTRAINT complaints_status_check;
        ALTER TABLE complaints ADD CONSTRAINT complaints_status_check CHECK (status IN
            ('Pending', 'Assigned', 'In Progress', 'Resolved', 'Rejected', 'Reopened', 'Closed'));
    END IF;
END $$;

-- Docker / shared databases log in as limited roles that only received grants
-- on tables existing at init time. Grant the new objects to whichever exist.
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT ON public.category_policy, public.duplicate_category_policy TO %I', r);
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.complaint_policy_decisions TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
