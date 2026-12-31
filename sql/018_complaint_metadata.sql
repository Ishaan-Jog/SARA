-- Older native installations can predate the metadata column in docker/schema.sql.
ALTER TABLE public.complaints
    ADD COLUMN IF NOT EXISTS ai_metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
