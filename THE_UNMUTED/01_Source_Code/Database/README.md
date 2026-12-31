# Database: `docker/` and `sql/`

PostgreSQL 19 with **pgvector 1.0.0** (1536-dimension embeddings for similar-case search).

| Path | What it holds |
|---|---|
| `docker/init.sql` | Runs on a fresh volume. Creates the roles `sara_app` and `sara_tester`, the databases `sara` and `sara_test`, the extensions, the full schema and the grants. |
| `docker/security.sql` | Ext 02 security tables (intake reports, security events) |
| `docker/migrate.sh` | Upgrades an existing database by applying every migration in order, to both databases. Safe to re-run. |
| `sql/008_policy_catalog.sql` … `sql/018_complaint_metadata.sql` | Numbered migrations: policy catalog, SLA, orchestration, live policy (Ext 01), tasks (Ext 03), field evidence (Ext 04), drafts/follow-ups (Ext 05), hotspots (Ext 06), reopen/escalation (Ext 07), active policy flags, description length, language, profiles |
| `sql/pgvector.sql`, `case_memory.sql`, `incidents.sql` | Vector store, case memory and incident tables |

Audit tables (`audit_logs`, `security_events`, `ai_audit_events` and others) are append-only: `docker/security.sql` revokes UPDATE, DELETE and TRUNCATE from the application roles.
