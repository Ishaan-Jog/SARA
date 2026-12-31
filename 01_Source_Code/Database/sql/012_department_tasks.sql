-- Extension 03: Department dependencies and hand-off loops
SET lock_timeout = '5s';
BEGIN;

CREATE TABLE IF NOT EXISTS complaint_tasks (
    id                  SERIAL PRIMARY KEY,
    complaint_id        INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    department_id       INTEGER NOT NULL REFERENCES departments(id),
    title               TEXT NOT NULL,
    owner_user_id       INTEGER REFERENCES users(id),
    status              TEXT NOT NULL CHECK (status IN ('blocked', 'ready', 'in_progress', 'done', 'escalated')),
    required            BOOLEAN NOT NULL DEFAULT TRUE,
    deadline_at         TIMESTAMPTZ,
    loop_flagged        BOOLEAN NOT NULL DEFAULT FALSE,
    escalated_to_id     INTEGER REFERENCES users(id),
    last_progress_at    TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS complaint_tasks_cid_idx
    ON complaint_tasks (complaint_id);

CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id             INTEGER NOT NULL REFERENCES complaint_tasks(id) ON DELETE CASCADE,
    depends_on_task_id  INTEGER NOT NULL REFERENCES complaint_tasks(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, depends_on_task_id),
    CHECK (task_id <> depends_on_task_id)
);

CREATE TABLE IF NOT EXISTS task_transfers (
    id                  SERIAL PRIMARY KEY,
    task_id             INTEGER NOT NULL REFERENCES complaint_tasks(id) ON DELETE CASCADE,
    from_department_id  INTEGER NOT NULL REFERENCES departments(id),
    to_department_id    INTEGER NOT NULL REFERENCES departments(id),
    reason              TEXT NOT NULL,
    transferred_by      INTEGER REFERENCES users(id),
    had_progress        BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS task_transfers_tid_idx
    ON task_transfers (task_id, created_at);

DO $$
DECLARE
    r TEXT;
BEGIN
    FOREACH r IN ARRAY ARRAY['sara_app', 'sara_tester'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.complaint_tasks, public.task_dependencies TO %I', r);
            EXECUTE format('GRANT SELECT, INSERT ON public.task_transfers TO %I', r);
            EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.complaint_tasks_id_seq, public.task_transfers_id_seq TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
