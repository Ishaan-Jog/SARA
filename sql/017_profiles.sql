-- Username already has a UNIQUE constraint in migration.sql.
-- Existing users complete their profile at their next edit.
ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS name varchar(120),
    ADD COLUMN IF NOT EXISTS phone varchar(16),
    ADD COLUMN IF NOT EXISTS email varchar(254),
    ADD COLUMN IF NOT EXISTS profile_photo bytea;
