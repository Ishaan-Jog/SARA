-- Extension 06: preventive inspections proposed for recurring hotspots.
-- Hotspots themselves are computed on request from complaints and the synthetic
-- history (app/ai/hotspots.py); only the proposals and the officer's decision are stored.
-- Safe to re-run.
BEGIN;

CREATE TABLE IF NOT EXISTS hotspot_inspections (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotspot_key      TEXT NOT NULL,                     -- taluka|locality|group
    taluka           TEXT NOT NULL,
    locality         TEXT NOT NULL,
    category_codes   TEXT[] NOT NULL,
    departments      TEXT[] NOT NULL,                   -- official codes (D002) or live:<id>
    department_id    INTEGER REFERENCES departments(id), -- department asked to inspect
    cause            TEXT NOT NULL,
    inspection       TEXT NOT NULL,
    confidence       NUMERIC(3, 2) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    confidence_level TEXT NOT NULL CHECK (confidence_level IN ('low', 'medium', 'high')),
    evidence         JSONB NOT NULL,                    -- incidents: case IDs, dates, repairs (no complaint text)
    evidence_hash    CHAR(64) NOT NULL,
    uncertainty      JSONB NOT NULL,
    status           TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
    as_of            TIMESTAMPTZ NOT NULL,              -- clock used by the scan (may be simulated)
    proposed_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    refreshed_at     TIMESTAMPTZ,
    reviewed_by      INTEGER REFERENCES users(id),
    reviewed_at      TIMESTAMPTZ,
    review_note      TEXT,
    CONSTRAINT hotspot_inspections_same_evidence UNIQUE (hotspot_key, evidence_hash),
    CONSTRAINT hotspot_inspections_review CHECK (
        (status = 'proposed') = (reviewed_at IS NULL)
    )
);

-- At most one open proposal per hotspot; a later scan refreshes it instead of adding another.
CREATE UNIQUE INDEX IF NOT EXISTS hotspot_inspections_one_open
    ON hotspot_inspections (hotspot_key) WHERE status = 'proposed';
CREATE INDEX IF NOT EXISTS hotspot_inspections_department
    ON hotspot_inspections (department_id, status);

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE ON public.hotspot_inspections TO %I', r);
            EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.hotspot_inspections_id_seq TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
