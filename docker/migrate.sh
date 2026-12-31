#!/bin/sh
# Apply the migrations to an EXISTING Docker volume (fresh volumes
# get them automatically from init.sql). Safe to re-run. Usage, from the repo root:
#   docker compose --env-file .env.docker up -d --wait
#   docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh
# Keep this file with LF line endings (.gitattributes enforces it on Windows).
set -e
for db in sara sara_test; do
  for f in /migrations/008_policy_catalog.sql /migrations/009_sla_intelligence.sql \
           /migrations/010_orchestration.sql /bootstrap/security.sql \
           /migrations/011_live_policy_schema.sql /migrations/012_field_evidence.sql \
           /migrations/012_drafts_and_followups.sql /migrations/012_department_tasks.sql \
           /migrations/013_hotspot_inspections.sql /migrations/013_reopen_escalation.sql \
<<<<<<< HEAD
           /migrations/014_active_policy_flags.sql /migrations/015_description_length.sql /migrations/016_language.sql; do
=======
           /migrations/014_active_policy_flags.sql /migrations/015_description_length.sql \
           /migrations/016_registration_number.sql; do
>>>>>>> 74b217e (feat: add atomic registration counter and reCAPTCHA v2 public status lookup)
    psql -q -U postgres -d "$db" -v ON_ERROR_STOP=1 -f "$f"
  done
  echo "migrated $db"
done
