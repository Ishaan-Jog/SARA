-- Run ONCE via psql as the owner of a new, empty shared development DB.
\set ON_ERROR_STOP on
BEGIN;
\ir schema.sql
\ir dev.sql
\ir views.sql
CREATE ROLE sara_developer NOLOGIN;
GRANT USAGE ON SCHEMA public TO sara_developer;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sara_developer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO sara_developer;
\ir security.sql
COMMIT;
