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

-- The new owner is notified: allow the senior-officer and human-intervention audiences.
ALTER TABLE notification_outbox DROP CONSTRAINT IF EXISTS notification_outbox_audience_check;
ALTER TABLE notification_outbox ADD CONSTRAINT notification_outbox_audience_check
    CHECK (audience IN ('citizen', 'department_queue', 'restricted_queue', 'review_queue', 'supervisor',
                        'senior_officer', 'human_intervention'));

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE ON public.complaint_escalations TO %I', r);
            EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.complaint_escalations_id_seq TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;