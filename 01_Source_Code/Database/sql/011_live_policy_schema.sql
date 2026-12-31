-- 011: Extension 01 — Live policy and schema updates (V2-V4).
-- Requires: 008_policy_catalog.sql, 009_sla_intelligence.sql, 010_orchestration.sql.
-- Safe to re-run. Does NOT overwrite append-only grants on security_events/intake_reports.

SET search_path = public;

BEGIN;

-- 1. Version registry (at most one active version at a time)
CREATE TABLE IF NOT EXISTS policy_versions (
    version         TEXT PRIMARY KEY,
    snapshot_hash   CHAR(64) NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT FALSE,
    activated_by    INTEGER REFERENCES users(id),
    activated_at    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    summary         JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE UNIQUE INDEX IF NOT EXISTS policy_versions_single_active
    ON policy_versions (is_active) WHERE is_active = TRUE;

-- 2. Immutable activation / rejection log
CREATE TABLE IF NOT EXISTS policy_version_log (
    id              SERIAL PRIMARY KEY,
    version         TEXT NOT NULL,
    snapshot_hash   CHAR(64),
    outcome         TEXT NOT NULL CHECK (outcome IN ('activated', 'noop_idempotent', 'rejected')),
    actor_id        INTEGER REFERENCES users(id),
    errors          JSONB NOT NULL DEFAULT '[]'::jsonb,
    re_evaluated    INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. Versioned policy snapshot tables
CREATE TABLE IF NOT EXISTS policy_departments (
    version                 TEXT NOT NULL REFERENCES policy_versions(version) ON DELETE CASCADE,
    department_id           TEXT NOT NULL,
    department_name         TEXT NOT NULL,
    service_scope           TEXT NOT NULL,
    jurisdiction_type       TEXT NOT NULL,
    jurisdiction_mapping    TEXT NOT NULL,
    contact_email_demo      TEXT NOT NULL,
    contact_channel         TEXT NOT NULL,
    mock_webhook_id         TEXT NOT NULL,
    is_real_contact         BOOLEAN NOT NULL CHECK (is_real_contact = FALSE),
    notes                   TEXT NOT NULL,
    PRIMARY KEY (version, department_id)
);

CREATE TABLE IF NOT EXISTS policy_fields (
    version         TEXT NOT NULL REFERENCES policy_versions(version) ON DELETE CASCADE,
    field_id        TEXT NOT NULL,
    prompt          TEXT NOT NULL,
    field_type      TEXT NOT NULL CHECK (field_type IN ('text', 'integer', 'boolean', 'enum')),
    constraint_spec TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (version, field_id)
);

CREATE TABLE IF NOT EXISTS policy_categories (
    version                     TEXT NOT NULL REFERENCES policy_versions(version) ON DELETE CASCADE,
    category_id                 TEXT NOT NULL,
    category                    TEXT NOT NULL,
    subcategory                 TEXT NOT NULL,
    responsible_department_id   TEXT NOT NULL,
    responsible_department      TEXT NOT NULL,
    default_assignee            TEXT NOT NULL,
    sla_days                    INTEGER NOT NULL CHECK (sla_days > 0),
    sensitive                   BOOLEAN NOT NULL,
    identity_hiding             BOOLEAN NOT NULL,
    default_priority            TEXT NOT NULL CHECK (default_priority IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    auto_resolution_allowed     BOOLEAN NOT NULL,
    policy_note                 TEXT NOT NULL,
    required_fields             TEXT[] NOT NULL DEFAULT '{}',
    evidence_mode               TEXT CHECK (evidence_mode IS NULL OR evidence_mode IN ('before_after', 'officer_note')),
    supervisor_hours            INTEGER NOT NULL DEFAULT 24 CHECK (supervisor_hours > 0),
    senior_hours                INTEGER NOT NULL DEFAULT 12 CHECK (senior_hours > 0),
    PRIMARY KEY (version, category_id),
    FOREIGN KEY (version, responsible_department_id)
        REFERENCES policy_departments(version, department_id),
    CHECK (NOT (sensitive OR identity_hiding) OR auto_resolution_allowed = FALSE)
);

CREATE TABLE IF NOT EXISTS policy_local_rules (
    version         TEXT NOT NULL REFERENCES policy_versions(version) ON DELETE CASCADE,
    category_id     TEXT NOT NULL,
    taluka          TEXT NOT NULL,
    department_id   TEXT NOT NULL,
    sla_days        INTEGER NOT NULL CHECK (sla_days > 0),
    require_review  BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (version, category_id, taluka),
    FOREIGN KEY (version, category_id) REFERENCES policy_categories(version, category_id),
    FOREIGN KEY (version, department_id) REFERENCES policy_departments(version, department_id)
);

-- 4. Dynamic intake answers & policy tracking on complaints
ALTER TABLE complaints
    ADD COLUMN IF NOT EXISTS policy_version TEXT,
    ADD COLUMN IF NOT EXISTS answers_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS missing_fields TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS invalid_fields JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 5. Preserve prior routing / deadline / schema decisions per complaint
CREATE TABLE IF NOT EXISTS complaint_policy_history (
    id                  SERIAL PRIMARY KEY,
    complaint_id        INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    policy_version      TEXT NOT NULL,
    previous_dept_id    INTEGER REFERENCES departments(id),
    new_dept_id         INTEGER REFERENCES departments(id),
    previous_deadline   TIMESTAMPTZ,
    new_deadline        TIMESTAMPTZ,
    reason_code         TEXT NOT NULL,
    missing_fields      TEXT[] NOT NULL DEFAULT '{}',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS complaint_policy_history_cid_idx
    ON complaint_policy_history(complaint_id, created_at);

-- 6. Scoped grants only (keeps security_events and intake_reports append-only)
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE ON public.policy_versions, public.policy_departments, '
                'public.policy_fields, public.policy_categories, public.policy_local_rules TO %I', r);
            EXECUTE format(
                'GRANT SELECT, INSERT ON public.policy_version_log, public.complaint_policy_history TO %I', r);
            EXECUTE format(
                'GRANT USAGE, SELECT ON SEQUENCE public.policy_version_log_id_seq, '
                'public.complaint_policy_history_id_seq TO %I', r);
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE, DELETE ON public.policy_versions, public.policy_departments, '
                'public.policy_fields, public.policy_categories, public.policy_local_rules TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;