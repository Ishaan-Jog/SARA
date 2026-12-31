\set ON_ERROR_STOP on
\getenv app_password LOCAL_PASSWORD
\getenv test_password TEST_PASSWORD
CREATE ROLE sara_app LOGIN PASSWORD :'app_password';
CREATE ROLE sara_tester LOGIN PASSWORD :'test_password';
CREATE DATABASE sara_test;
REVOKE CONNECT ON DATABASE sara FROM PUBLIC;
REVOKE CONNECT ON DATABASE sara_test FROM PUBLIC;
GRANT CONNECT ON DATABASE sara TO sara_app;
GRANT CONNECT ON DATABASE sara_test TO sara_tester;

\connect sara
\i /bootstrap/schema.sql
\i /bootstrap/dev.sql
\i /bootstrap/views.sql
\i /migrations/008_policy_catalog.sql
\i /migrations/009_sla_intelligence.sql
\i /migrations/010_orchestration.sql
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sara_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO sara_app;
-- Every later migration goes to BOTH databases, in this order (keep migrate.sh in step).
\i /bootstrap/security.sql
\i /migrations/011_live_policy_schema.sql
\i /migrations/012_field_evidence.sql
\i /migrations/012_drafts_and_followups.sql
\i /migrations/012_department_tasks.sql
\i /migrations/013_hotspot_inspections.sql
\i /migrations/013_reopen_escalation.sql
\i /migrations/014_active_policy_flags.sql
\i /migrations/015_description_length.sql
<<<<<<< HEAD
\i /migrations/016_language.sql
=======
\i /migrations/016_registration_number.sql
>>>>>>> 74b217e (feat: add atomic registration counter and reCAPTCHA v2 public status lookup)

\connect sara_test
\i /bootstrap/schema.sql
\i /bootstrap/test.sql
\i /bootstrap/views.sql
\i /migrations/008_policy_catalog.sql
\i /migrations/009_sla_intelligence.sql
\i /migrations/010_orchestration.sql
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sara_tester;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO sara_tester;
-- Every later migration goes to BOTH databases, in this order (keep migrate.sh in step).
\i /bootstrap/security.sql
\i /migrations/011_live_policy_schema.sql
\i /migrations/012_field_evidence.sql
\i /migrations/012_drafts_and_followups.sql
\i /migrations/012_department_tasks.sql
\i /migrations/013_hotspot_inspections.sql
\i /migrations/013_reopen_escalation.sql
\i /migrations/014_active_policy_flags.sql
\i /migrations/015_description_length.sql
<<<<<<< HEAD
\i /migrations/016_language.sql
=======
\i /migrations/016_registration_number.sql
>>>>>>> 74b217e (feat: add atomic registration counter and reCAPTCHA v2 public status lookup)
