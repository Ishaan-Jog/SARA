-- 012: Extension 05 — Silent citizens, resumable drafts, and offline-safe idempotent submissions.
-- Safe to re-run. Does NOT modify append-only grants on security_events or intake_reports.

SET search_path = public;

BEGIN;

-- 1. Editable, resumable citizen drafts (separate from append-only intake_reports)
CREATE TABLE IF NOT EXISTS complaint_drafts (
    id              UUID PRIMARY KEY,
    citizen_id      INTEGER NOT NULL REFERENCES users(id),
    status          TEXT NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'submitted', 'discarded')),
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    missing_fields  TEXT[] NOT NULL DEFAULT '{}',
    complaint_id    INTEGER UNIQUE REFERENCES complaints(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS complaint_drafts_citizen_status_idx
    ON complaint_drafts (citizen_id, status, updated_at DESC);

-- 2. Idempotent retry key on complaints so flaky reconnects produce exactly one grievance
ALTER TABLE complaints
    ADD COLUMN IF NOT EXISTS client_submission_id UUID;
CREATE UNIQUE INDEX IF NOT EXISTS complaints_client_submission_uniq
    ON complaints (citizen_id, client_submission_id)
    WHERE client_submission_id IS NOT NULL;

-- 3. Missing-reply follow-up tracker (silence never auto-closes a complaint)
CREATE TABLE IF NOT EXISTS citizen_followups (
    id                  SERIAL PRIMARY KEY,
    complaint_id        INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    reason              TEXT NOT NULL CHECK (reason IN ('missing_info', 'confirm_resolution')),
    status              TEXT NOT NULL DEFAULT 'waiting'
                            CHECK (status IN ('waiting', 'reminded', 'escalated_human', 'answered')),
    reminder_count      INTEGER NOT NULL DEFAULT 0 CHECK (reminder_count >= 0),
    max_reminders       INTEGER NOT NULL DEFAULT 2 CHECK (max_reminders >= 1),
    urgent              BOOLEAN NOT NULL DEFAULT FALSE,
    next_action_at      TIMESTAMPTZ NOT NULL,
    last_notified_at    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS citizen_followups_due_idx
    ON citizen_followups (status, next_action_at)
    WHERE status IN ('waiting', 'reminded');
CREATE INDEX IF NOT EXISTS citizen_followups_complaint_idx
    ON citizen_followups (complaint_id, status);

-- 4. Scoped grants only for roles that exist on the current database
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE, DELETE ON public.complaint_drafts TO %I', r);
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE ON public.citizen_followups TO %I', r);
            EXECUTE format(
                'GRANT USAGE, SELECT ON SEQUENCE public.citizen_followups_id_seq TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
