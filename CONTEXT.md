# SARA agent handoff

**Reviewed 2026-12-30 against `main` at `748a904`.** SARA means Smart Agentic Redressal Architecture. Team THE UNMUTED is preparing for HackFusion 4. The project helps citizens submit and track civic grievances, helps officers identify related reports and aims to warn supervisors before deadlines. This checkout contains a working FastAPI backend with a policy engine, SLA intelligence and agent orchestration, plus the Docker environment and Extension 02 security ([EXTENSION_02.md](EXTENSION_02.md)). Langfuse tracing and voice input exist; the built-in demo works and the full frontend is pending ([FRONTEND_BRIEF.md](FRONTEND_BRIEF.md)).

**Start here.** Check Git status and the active database target. Read [README.md](README.md) for setup. Use the running API's `/openapi.json` and `/docs` for contracts. Update this handoff alongside future changes, including what you verified and what remains uncertain. Keep the latest state here and use Git for history.

## Where the requirements came from

These three user-supplied PDFs live outside Git. This summary is intended to work without access to the original laptop.

| Source | How to use it |
|---|---|
| `HackFusion_Dataset_Guide.pdf`, pp. 1–3 | Dataset joins, mandatory safeguards, observability, three scenarios and submission checklist. Its example API paths are suggestions. |
| `SARA.pdf`, pp. 1–14 | Master blueprint, six capabilities, workflows, interfaces, proposed architecture, evaluation and open decisions. Tagline “From Every Voice to Meaningful Action.” |
| `Team Unmuted — HackFusion 4 roadmap.pdf`, pp. 1–12 | Team responsibilities, rubric, 36-hour plan, live demo and fallbacks. Prioritize three complete scenarios and fresh inputs. |
| [SARA_Development_Context.md](SARA_Development_Context.md) | Detailed course notes, design rationale and lesson history. Some modules and numbered migrations described there are absent. Check actual files before continuing a lesson. |

For current behavior, inspect source, tests, deployed schema and configuration. For intended behavior, use the guide and verify official rules with organizers. Keep existing JWT authorization and the root-level `app/` layout. The alternate layouts and role switcher in planning notes are proposals.

## Run and verify

From the repo root with Docker Desktop running, generate credentials once per checkout with `python docker/setup.py` if `.env.docker` is absent. Then run

```sh
docker compose --env-file .env.docker up -d --build --wait
docker compose --env-file .env.docker run --build --rm tests
```

- API at [localhost:8000](http://127.0.0.1:8000/docs). `GET /health` checks DB connectivity. Rebuild after code edits. The Dockerfile copies source into the image.
- [compose.yaml](compose.yaml) runs Python 3.13, PostgreSQL 19 and pgvector 1.0.0. Docker exposes Postgres on loopback port 55432 by default. Containers use `db:5432`. Native Python reads `.env` and may use a separate local PostgreSQL on 5432.
- [docker/init.sql](docker/init.sql) initializes a fresh volume. Follow its order for [schema](docker/schema.sql), [development](docker/dev.sql) or [test](docker/test.sql) changes, then [views](docker/views.sql). Existing volumes require explicit migrations 008–010 and docker/security.sql. Check README §5 before upgrading. Legacy `sql/` scripts assume earlier tables. Avoid replaying them on the Docker baseline or deleting volumes to fix drift.
- [compose.shared.yaml](compose.shared.yaml) switches only the API to hosted PostgreSQL with TLS verification. [docker/shared.sql](docker/shared.sql) bootstraps an empty database once. See README §§2–3. See the latest verification below for hosted database status. Verify the target before any import or write. Keep credentials out of Git, build contexts, screenshots and logs.
- Tests use local `sara_test` and a separate Docker role. [tests/test_api.py](tests/test_api.py) overrides the session dependency inside a rollback transaction. Preserve the host guard and fixture isolation. Use deterministic vectors and mocked model calls. Never run integration tests on shared development data.
- Run `docker compose --env-file .env.docker exec api python -m app.ai.history_ingest` once on an empty demo dataset. Next run `docker compose --env-file .env.docker exec api python -m app.catalog_sync`. Catalog sync is repeatable. Import is separate from indexing. `app.ai.history_index` and `app.ai.vector_demo index <complaint_id>` can call paid embedding APIs. Check target, privacy, model access and budget first. Use `python -m app.create_staff --help` for staff provisioning.

## Implementation map

[main.py](main.py) registers routers and error handlers. Follow requests from [app/routers](app/routers) through [services](app/services.py), [CRUD](app/crud.py), [models](app/models.py) and [database](app/database.py). Pydantic contracts and response mapping live in `app/schemas.py`, `app/ai/schemas.py` and `app/mappers.py`. Keep permissions, transitions, SLA arithmetic and writes in deterministic backend code.

| Area | Current behavior and entry points |
|---|---|
| Access | `/auth/register`, `/auth/login`, `/auth/me`. [security.py](app/security.py) uses password hashing and JWT bearer tokens, issuer `sara`, audience `sara-api`, 30 minutes. Citizens see their own cases, officers their department and admins across departments. |
| Intake | `POST /intake/extract` accepts citizen text. `app/ai/extraction.py` and `intake.py` return a structured preview with missing fields, errors and optional payload. The prompt and the structured-output enum are built per request from the live catalog (`load_intake_categories`): only the official codes once `catalog_sync` has run, otherwise every live category. The model therefore cannot return a code that `POST /complaints` rejects. Without a catalog (`extract_complaint(..., categories=None)`, CLI demo, unit tests) the six practice codes remain the default. Collect title, description, category code, locality, taluka, six-digit PIN and urgency 1–5. Extension 02 makes extraction offline-first: a local draft, `inspect_input` and a protected `intake_reports` row (response adds `report_id`, `requires_review`); the model is called only for safe, unprotected text with an OpenAI key, receives public civic terms only, and must agree with the local category (practice code ↔ `external_category_id`). Citizens then call `POST /intake/confirm` (owner-bound report UUID, explicit `confirmed: true`, idempotent, 24 h expiry). `POST /complaints` remains the manual path. `POST /intake/transcribe` (citizen; webm/mp4/m4a/mp3/wav ≤10 MB → `{text, languages}`, `gpt-transcribe` via `OPENAI_TRANSCRIBE_MODEL`, audio never stored, traced without text) feeds the same flow. The built-in [demo](app/demo/index.html) handles text. For the full UI see [FRONTEND_BRIEF.md](FRONTEND_BRIEF.md). |
| Tracking | `/categories`, `/departments`, `/complaints` and `/complaints/{complaint_id}`. Creation assigns the category's department, sets Assigned (Pending when Extension 02 marks the report restricted; that flag also counts as a sensitivity hint for the policy gate), records creation, assignment and the policy decision, and queues an agent run in the same transaction. Officers/admins use `/status` for Assigned → In Progress → Resolved. Citizens `/confirm-resolution` (Resolved → Closed) or `/reopen` (dispute; queues a `work_order.reopened` webhook). Only the citizen closes a case. Staff can inspect `/audit-logs`. |
| Assistant | `POST /assistant/chat` uses `app/ai/assistant.py`, `tools.py` and `tool_executor.py`. Tools read owned complaint status/lists, categories and department information. Derive identity from authentication. Keep write actions separate. |
| Memory | `app/ai/history_ingest.py`, `history_index.py`, `case_retriever.py` and `case_memory.py` implement historical retrieval and advisory recommendations with reference validation. Policy precedes retrieval. Sensitive or identity-hidden inputs return human review. This is a Python workflow without a dedicated public route. |
| Incidents | Admin endpoints under `/duplicates` propose matches, list pending proposals, record decisions and inspect incidents. [incident_service.py](app/ai/incident_service.py) is the database workflow. `app/ai/duplicates.py` is an in-memory prototype. Approval links records through `incident_members`. Rejecting a proposed link leaves the grievance intact. |
| Deadlines | Creation uses UTC time plus operational category `sla_hours`. Admin `POST /complaints/escalate-overdue` selects unresolved, previously un-escalated rows with `sla_deadline <= now`, locks them and records escalation. Equality counts here. Run the SLA worker separately for recurring advisory scans. |

## Three data domains that must stay distinct

1. **Operational `sara`.** Fresh Docker development has four codes, `low_water_pressure`, `water_leakage`, `drainage`, `garbage`. The separate test seed also contains streetlight and pothole. [Catalog sync](app/catalog_sync.py) preserves practice entries and adds 30 official category codes and 20 official departments. The model catalog prefers official codes after sync. The offline draft can still suggest a practice code. Compare `external_category_id` when reconciling them.
2. **Synthetic history.** [data](data) contains 20 departments, 30 policy categories and 800 Nanded-area example grievances. Preserve CSV IDs. Join history to the master by `category_id` and directory by `department_id`. Join master `responsible_department_id` to directory `department_id`. Import into `demo_departments`, `demo_categories`, `demo_grievances`. Dates and `sla_days` here differ from operational timestamps and hours. Five current master rows have both privacy flags set and disallow auto-resolution. Evaluate each flag independently. Never contact placeholder addresses or webhook IDs.
3. **Vectors.** Historical `demo_case_embeddings` and live `complaint_embeddings` serve different purposes. Use `text-embedding-3-small`, 1536 dimensions, and source hashes for freshness. Changing embedding space requires coordinated validation, migration and reindexing. `demo_rag_eligible` selects synthetic, resolved/closed, dated human resolutions with text, excluding AI closures and privacy flags on both history and master. Index eligible evidence only. Ingestion alone leaves vectors unpopulated.

**Duplicate prerequisites.** [Migration 008](sql/008_policy_catalog.sql) joins every mapped category by external ID. It also backfills pothole → C001, water_leakage → C003, drainage → C008 and streetlight → C009. The remaining practice codes may be unmapped. Import the master and index eligible complaints first. Check [views.sql](docker/views.sql) for eligible states and privacy filters. Match category, department, normalized taluka and locality, and PIN when both exist. [Scoring](app/ai/duplicate_scoring.py) uses a 72-hour window, semantic similarity ≥ 0.80 and composite ≥ 0.75. Composite = 0.8 × similarity + 0.2 × max(0, 1 − hours apart / 72) for qualifying candidates. Preserve every citizen's ID, history and independent status.

## Policy, orchestration and operations

- [Policy](app/policy.py) records `policy-v1`, the queue, reason, masking and external AI permissions in `complaint_policy_decisions`. A queue and a complaint status are independent. Unmapped categories require human review. Sensitive or identity-hidden categories require restricted review. A sensitivity hint or personal data can block external AI. Confidence below 0.75 requires human review but the pure decision can still allow external analysis. Never infer permission from the queue label alone.
- Check [authorization](app/authorization.py) alongside the pure decision. The Extension 02 restriction also covers disabled auto-resolution. Registration passes restriction as a sensitivity hint. Officers need department scope and restricted clearance for protected visibility. Clearance alone does not allow status changes on restricted complaints. Preserve the service checks and citizen-only closure.
- [Orchestration](app/orchestration/orchestrator.py) processes durable jobs from [jobs.py](app/orchestration/jobs.py). Keep the policy gate ahead of eligible embedding, case memory, duplicate, SLA and recurrence analysis. Persist controlled actions through [actions.py](app/orchestration/actions.py). Preserve idempotency, lease recovery and outbox deduplication. The [worker](app/orchestration/worker.py) runs analysis and delivery. Keep notifications simulated and webhook destinations local.
- Admins use `GET /agent-runs`, `POST /agent-runs/process`, `/outbox/notifications` and `/outbox/webhooks`. Staff use `/review-queue` and `/complaints/{id}/analysis` subject to visibility. Check [router contracts](app/routers/orchestration.py) before connecting the UI.
- [SLA risk](app/ai/sla_scoring.py) combines elapsed SLA fraction (40%), historical department and category breach rates (30% and 20%) and workload versus capacity (10%). Watch starts at 0.60 and high at 0.75. This is an advisory heuristic. `POST /sla/scan` and the [SLA worker](app/ai/sla_worker.py) refresh alerts without changing deadlines or statuses. [Priority](app/priority.py) separately weighs severity, urgency and log-scaled affected population.
- [Langfuse](app/observability.py) uses the API container's credentials. Model extraction, transcription and agent processing produce `intake-preview`, `voice-intake` and `complaint-workflow`. Offline drafts can skip generation traces. Keep public sharing off for private data. Check nested spans and errors for leaks. Database audit records remain authoritative.

## Demo and team handoff

- **Routine:** Marathi streetlight report → follow-up → confirmed preview → department, deadline and tracking ID. Sync the catalog and verify C009 first.
- **Sensitive:** C017 harassment report → mask identity → restricted human queue. Verify unauthorized access fails and AI cannot close it.
- **Incident:** several C003 water leaks near one bus stand → reviewed root incident → distinct IDs → explainable early warning and updates. Demonstrate the audit and sanitized trace.
- The roadmap proposes AI/agents, backend/data and frontend/demo leads. Confirm names and ownership of cross-cutting work. Rehearse unseen cases, aim for all three flows by hour 18, freeze by hour 30 and reserve the last six hours for verification and presentation. Prepare a second-laptop run, repeatable seed, working public trace link checked signed out, README, deck and 2–5 minute backup video.
- Confirm team ID, event rules on prebuilt code, submission format, hosting, model credits and actual SLA definitions. The supplied data cannot validate government policies or production performance.

## Extension 02 · adversarial inputs

Read [the migration, demo and safety notes](EXTENSION_02.md). Keep the model boundary read-only. [authorization.py](app/authorization.py) checks actor permissions and the existing category bridge. [guard.py](app/ai/guard.py) handles multilingual indicators, privacy checks and independently committed event codes. The scanner cannot authorize an action. Preserve quoted evidence in protected storage. Never feed raw preview evidence, tool payloads or credentials into telemetry.

- [security.sql](docker/security.sql) is required on both databases. It adds the restricted flag, protected intake reports and durable security events. Do not reset volumes. Test events intentionally survive business rollbacks.
- The editable [demo](app/demo/index.html) posts a separate confirmation. Replays of a report ID return the same complaint. Existing manual submission remains independent. Admin-only routes are `/security/events` and `/security/review`.
- Citizen text for draft extraction is reduced to public civic terms. RAG requires a current eligible master record and verified synthetic evidence matching the CSV. Review any dataset change before allowing external processing. Security indicators may be false positives. Runtime policy activation, remaining practice mappings, a production evidence retention schedule and full protected-case review tools remain open.

## Latest verification and next steps

**2026-12-30 · main at `748a904`.** Rebuilt the Docker test image and ran the full suite on local `sara_test`. **175 passed**. This includes [Extension 02](tests/test_extension02.py), [catalog intake](tests/test_intake_catalog.py), [backend workflows](tests/test_backend_core.py), [voice and CORS](tests/test_frontend_ready.py) and [in-memory tracing](tests/test_observability.py). PR #9 restored the protected preview and confirmation path after an earlier merge lost it. Keep those tests together when merging intake changes.

Earlier local verification used restricted grants for 008–010 on Docker sara and sara_test. The application roles could append to audit tables without updating or deleting rows. The shipped SQL grants are broader. A private synthetic Langfuse check returned the intake generation and all ten workflow observations using mocked AI. These earlier checks do not establish live model or voice quality on this revision.

The last Neon inspection found the requested compute on the primary production branch, with PostgreSQL 18.7, an empty public schema and pgvector available but uninstalled. Recheck before relying on this observation. Use a separate development branch and verify compatibility before any migration.

Next, integrate the full client against [FRONTEND_BRIEF.md](FRONTEND_BRIEF.md) and current OpenAPI. Exercise fresh multilingual and voice inputs with an approved budget, verify privacy across roles, and rehearse the three scenarios with sanitized traces.
