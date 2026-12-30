-- 010: Multi-agent orchestration (AI-9) + controlled actions (Phase D).
-- Requires: 008_policy_catalog.sql. Safe to re-run.

-- docker/schema.sql empties search_path; name the schema explicitly.
SET search_path = public;

BEGIN;

-- 1. Durable jobs: one per complaint version. Job status != complaint status.
CREATE TABLE IF NOT EXISTS agent_runs (
    id SERIAL PRIMARY KEY,
    run_id UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    source_hash CHAR(64) NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'completed', 'needs_review', 'retry_pending', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts > 0),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    lease_until TIMESTAMPTZ,
    last_error_code TEXT,
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS agent_runs_claim_idx
    ON agent_runs(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS agent_runs_complaint_idx
    ON agent_runs(complaint_id);


-- 2. AI_SYSTEM audit trail in the format the brief requires:
--    actor, model, confidence, timestamp, reasoning (a concise rationale, never hidden reasoning).
CREATE TABLE IF NOT EXISTS ai_audit_events (
    id SERIAL PRIMARY KEY,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    run_id UUID REFERENCES agent_runs(run_id) ON DELETE SET NULL,
    agent TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'AI_SYSTEM' CHECK (actor = 'AI_SYSTEM'),
    model TEXT NOT NULL,
    confidence DOUBLE PRECISION CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
    reason_code TEXT,
    reasoning TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ai_audit_events_complaint_idx
    ON ai_audit_events(complaint_id, created_at);


-- 3. Stored Case Memory output for officers (advisory, with references).
CREATE TABLE IF NOT EXISTS case_recommendations (
    id SERIAL PRIMARY KEY,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    run_id UUID REFERENCES agent_runs(run_id) ON DELETE SET NULL,
    source_hash CHAR(64) NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('recommendation', 'insufficient_evidence', 'human_review_required')),
    steps JSONB NOT NULL DEFAULT '[]'::jsonb,
    source_ids TEXT[] NOT NULL DEFAULT '{}',
    model TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (complaint_id, source_hash)
);


-- 4. Simulated notifications (email / WhatsApp / in-app). Never sent to real people.
CREATE TABLE IF NOT EXISTS notification_outbox (
    id SERIAL PRIMARY KEY,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'whatsapp', 'in_app')),
    audience TEXT NOT NULL
        CHECK (audience IN ('citizen', 'department_queue', 'restricted_queue', 'review_queue', 'supervisor')),
    template TEXT NOT NULL,
    payload JSONB NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'simulated', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    delivered_at TIMESTAMPTZ
);


-- 5. Department work orders / escalations as mock webhooks.
CREATE TABLE IF NOT EXISTS webhook_outbox (
    id SERIAL PRIMARY KEY,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    mock_webhook_id TEXT NOT NULL,
    event TEXT NOT NULL,
    payload JSONB NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'delivered', 'simulated', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    delivered_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS webhook_outbox_pending_idx ON webhook_outbox(status) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS notification_outbox_pending_idx ON notification_outbox(status) WHERE status = 'pending';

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
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.agent_runs, public.case_recommendations, public.notification_outbox, public.webhook_outbox TO %I', r);
            EXECUTE format('GRANT SELECT, INSERT ON public.ai_audit_events TO %I', r);
            EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.agent_runs_id_seq, public.ai_audit_events_id_seq, public.case_recommendations_id_seq, public.notification_outbox_id_seq, public.webhook_outbox_id_seq TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
