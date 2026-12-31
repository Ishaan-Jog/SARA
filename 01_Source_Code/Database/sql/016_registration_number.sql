-- 016: public-facing unique registration_number on complaints.
-- Safe to re-run. Backfills existing rows deterministically as SARA-<year>-<6-digit-id>.

SET search_path = public;

BEGIN;

ALTER TABLE complaints
    ADD COLUMN IF NOT EXISTS registration_number TEXT;

UPDATE complaints
SET registration_number = 'SARA-'
    || EXTRACT(YEAR FROM COALESCE(created_at, NOW()))::int::text
    || '-'
    || LPAD(id::text, 6, '0')
WHERE registration_number IS NULL;

ALTER TABLE complaints
    ALTER COLUMN registration_number SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_complaints_registration_number_upper
    ON complaints (UPPER(registration_number));

COMMIT;
