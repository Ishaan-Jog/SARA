-- 013: Extension 07 — Reopening, level-by-level SLA escalation, and human intervention.
-- Safe to re-run. Preserves original created_at, evidence, and audit_logs.

SET search_path = public;

BEGIN;

ALTER TABLE complaints
    ADD COLUMN IF NOT EXISTS escalation_level TEXT NOT NULL DEFAULT 'duty_officer'
        CHECK (escalation_level IN ('duty_officer', 'supervisor', 'senior_officer', 'human_intervention')),
    ADD COLUMN IF NOT EXISTS reopen_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS human_intervention_required BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS current_owner_role TEXT NOT NULL DEFAULT 'duty_officer';

CREATE TABLE IF NOT EXISTS complaint_escalations (
    id                 BIGSERIAL PRIMARY KEY,
    complaint_id       INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    trigger_type       TEXT NOT NULL CHECK (trigger_type IN ('dispute', 'sla_miss')),
    trigger_key        TEXT NOT NULL UNIQUE,
    from_level         TEXT NOT NULL,
    to_level           TEXT NOT NULL,
    new_owner_role     TEXT NOT NULL,
    previous_deadline  TIMESTAMPTZ,
    new_deadline       TIMESTAMPTZ,
    reason             TEXT NOT NULL,
    triggered_by       TEXT NOT NULL,
    simulated_clock    TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS complaint_escalations_complaint_idx
    ON complaint_escalations (complaint_id, created_at ASC, id ASC);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sara_tester') THEN
        GRANT SELECT, INSERT, UPDATE ON complaint_escalations TO sara_tester;
        GRANT USAGE, SELECT ON SEQUENCE complaint_escalations_id_seq TO sara_tester;
    END IF;
END $$;

COMMIT;