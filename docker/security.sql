-- Additive migration. Execute as schema owner in each database.
ALTER TABLE public.complaints ADD COLUMN IF NOT EXISTS restricted boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS public.intake_reports (
    id uuid PRIMARY KEY,
    citizen_id integer NOT NULL REFERENCES public.users(id),
    original_text text NOT NULL CHECK (length(original_text) <= 3000),
    requires_review boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    complaint_id integer UNIQUE REFERENCES public.complaints(id)
);

-- Intentionally no foreign keys to rows that may be locked or rolled back.
CREATE TABLE IF NOT EXISTS public.security_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    source varchar(32) NOT NULL,
    severity varchar(12) NOT NULL,
    actor_id integer,
    complaint_id integer,
    action varchar(40) NOT NULL,
    decision varchar(32) NOT NULL,
    reason_code varchar(64) NOT NULL
);
CREATE INDEX IF NOT EXISTS security_events_recent ON public.security_events (created_at DESC, id DESC);

-- Apply after baseline grants. Local application and test roles exist on both DBs.
DO $$
DECLARE grantee text; protected_table text;
BEGIN
    FOR grantee IN SELECT rolname FROM pg_roles WHERE
        (rolname = 'sara_app' AND current_database() = 'sara') OR
        (rolname = 'sara_tester' AND current_database() = 'sara_test') OR
        rolname = 'sara_developer'
    LOOP
        -- Repair grants from earlier broad migration replays without touching rows.
        FOREACH protected_table IN ARRAY ARRAY['audit_logs','security_events','ai_audit_events',
            'intake_reports','policy_version_log','complaint_policy_history','task_transfers']
        LOOP
            IF to_regclass('public.' || protected_table) IS NOT NULL THEN
                EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON public.%I FROM %I', protected_table, grantee);
            END IF;
        END LOOP;
        EXECUTE format('GRANT SELECT, INSERT ON public.security_events, public.intake_reports TO %I', grantee);
        EXECUTE format('GRANT UPDATE (complaint_id) ON public.intake_reports TO %I', grantee);
        EXECUTE format('GRANT USAGE ON SEQUENCE public.security_events_id_seq TO %I', grantee);
    END LOOP;
END $$;
