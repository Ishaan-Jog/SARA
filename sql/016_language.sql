-- Existing accounts keep the previous default. No new table grants.
ALTER TABLE users ADD COLUMN IF NOT EXISTS preferred_language varchar(2)
    NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'mr', 'hi'));
