-- 015: keep the citizen's words whole.
--
-- A complaint is saved exactly as the citizen typed it. The old 1,000-character
-- cap made the chat cut long complaints, so the limit is now 4,000 characters
-- (about two pages), matching app.schemas.DESCRIPTION_MAX. Safe to re-run.

SET search_path = public;

BEGIN;
ALTER TABLE complaints DROP CONSTRAINT IF EXISTS complaints_description_check;
ALTER TABLE complaints ADD CONSTRAINT complaints_description_check
    CHECK (char_length(btrim(description)) <= 4000);
COMMIT;
