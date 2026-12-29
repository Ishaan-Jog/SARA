-- 012: Extension 04 — field verification and anti-spoofing.
-- Requires 001 baseline (complaints, users). Safe to re-run.
SET search_path = public;

BEGIN;

-- One row per uploaded photo. The stored image is a re-encoded copy WITHOUT
-- EXIF (no GPS or device data leaves the server); the facts the checks need
-- (hashes, capture time, coordinates, quality) are extracted at upload.
CREATE TABLE IF NOT EXISTS field_evidence (
    id              SERIAL PRIMARY KEY,
    complaint_id    INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('before', 'after')),
    uploaded_by     INTEGER NOT NULL REFERENCES users(id),
    uploader_role   TEXT NOT NULL,
    sha256          CHAR(64) NOT NULL,         -- of the bytes as uploaded
    phash           BIGINT NOT NULL,           -- 64-bit perceptual hash
    crop_hashes     BIGINT[] NOT NULL,         -- hashes of sub-regions, for cropped copies
    width           INTEGER NOT NULL,
    height          INTEGER NOT NULL,
    taken_at        TIMESTAMPTZ,               -- EXIF capture time, if any
    gps_lat         DOUBLE PRECISION,
    gps_lon         DOUBLE PRECISION,
    camera          TEXT,
    sharpness       REAL NOT NULL,
    brightness      REAL NOT NULL,
    image           BYTEA NOT NULL,            -- sanitized JPEG
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS field_evidence_complaint_idx ON field_evidence (complaint_id, kind, created_at);
CREATE INDEX IF NOT EXISTS field_evidence_sha_idx ON field_evidence (sha256);

-- One row per assessment. Deterministic checks decide the verdict; an optional
-- model description is stored separately and never changes it.
CREATE TABLE IF NOT EXISTS evidence_reviews (
    id                  SERIAL PRIMARY KEY,
    complaint_id        INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    before_id           INTEGER REFERENCES field_evidence(id) ON DELETE SET NULL,
    after_id            INTEGER NOT NULL REFERENCES field_evidence(id) ON DELETE CASCADE,
    verdict             TEXT NOT NULL CHECK (verdict IN ('plausible', 'needs_review', 'more_evidence')),
    findings            JSONB NOT NULL,
    explanation         JSONB,
    explanation_model   TEXT,
    status              TEXT NOT NULL CHECK (status IN ('not_required', 'pending', 'approved', 'rejected')),
    requested_by        INTEGER NOT NULL REFERENCES users(id),
    reviewer_id         INTEGER REFERENCES users(id),
    review_note         TEXT,
    decided_at          TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (status <> 'not_required' OR verdict = 'plausible'),
    CHECK ((status IN ('approved', 'rejected')) = (reviewer_id IS NOT NULL AND decided_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS evidence_reviews_complaint_idx ON evidence_reviews (complaint_id, created_at DESC);
CREATE INDEX IF NOT EXISTS evidence_reviews_pending_idx ON evidence_reviews (status) WHERE status = 'pending';

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT, INSERT ON public.field_evidence TO %I', r);
            EXECUTE format('GRANT SELECT, INSERT, UPDATE ON public.evidence_reviews TO %I', r);
            EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.field_evidence_id_seq, public.evidence_reviews_id_seq TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
