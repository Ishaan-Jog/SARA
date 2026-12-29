#!/bin/sh
# Apply the migrations to an EXISTING Docker volume (fresh volumes
# get them automatically from init.sql). Safe to re-run. Usage, from the repo root:
#   docker compose --env-file .env.docker up -d --wait
#   docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh
set -e
for db in sara sara_test; do
  for f in 008_policy_catalog 009_sla_intelligence 010_orchestration 011_live_policy_schema 012_field_evidence; do
    psql -q -U postgres -d "$db" -v ON_ERROR_STOP=1 -f "/migrations/$f.sql"
  done
  echo "migrated $db"
done
