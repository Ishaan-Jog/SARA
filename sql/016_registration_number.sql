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

-- Year-scoped counter used by services._next_registration_number().
CREATE TABLE IF NOT EXISTS registration_counters (
    year        INTEGER PRIMARY KEY,
    last_number INTEGER NOT NULL DEFAULT 0
);

-- Start each year's counter after the highest number already issued (backfill uses the id),
-- so new numbers never collide with existing ones.
INSERT INTO registration_counters (year, last_number)
SELECT split_part(registration_number, '-', 2)::int, MAX(split_part(registration_number, '-', 3)::int)
FROM complaints
WHERE registration_number ~ '^SARA-[0-9]{4}-[0-9]+$'
GROUP BY 1
ON CONFLICT (year) DO UPDATE SET last_number = GREATEST(registration_counters.last_number, EXCLUDED.last_number);

DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['sara_app', 'sara_tester'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE ON public.registration_counters TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
