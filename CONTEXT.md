# SARA agent handoff

**Reviewed 2026-12-29 against branch `feature/backend-core` (on `c57c135`).** SARA means Smart Agentic Redressal Architecture. Team THE UNMUTED is preparing for HackFusion 4. The project helps citizens submit and track civic grievances, helps officers identify related reports and aims to warn supervisors before deadlines. This checkout contains a working FastAPI backend with a policy engine, SLA intelligence and agent orchestration, plus the Docker environment. Tracing, voice and the frontend are still planned.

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
- [docker/init.sql](docker/init.sql) initializes a fresh volume. Follow its order for [schema](docker/schema.sql), [development](docker/dev.sql) or [test](docker/test.sql) changes, then [views](docker/views.sql), then `sql/008`–`010`. Existing volumes: `docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh` (re-runnable; sets `search_path`, grants new objects to `sara_app`/`sara_developer` or `sara_tester`). The shared database applies the same three files once after `shared.sql`. Other legacy `sql/` scripts assume earlier tables. Avoid replaying them on the Docker baseline or deleting volumes to fix drift.
- [compose.shared.yaml](compose.shared.yaml) switches only the API to hosted PostgreSQL with TLS verification. [docker/shared.sql](docker/shared.sql) bootstraps an empty database once. See README §§2–3. Live hosted provisioning is unconfirmed. Verify the target before any import or write. Keep credentials out of Git, build contexts, screenshots and logs.
- Tests use local `sara_test` and a separate Docker role. [tests/test_api.py](tests/test_api.py) overrides the session dependency inside a rollback transaction. Preserve the host guard and fixture isolation. Use deterministic vectors and mocked model calls. Never run integration tests on shared development data.
- Run `docker compose --env-file .env.docker exec api python -m app.ai.history_ingest` once on an empty demo dataset, then `python -m app.catalog_sync` (re-runnable) to copy the 30 official categories and 20 departments into the live catalog. Never sync `sara_test`: its health check expects 6 categories. Import is separate from indexing. `app.ai.history_index` and `app.ai.vector_demo index <complaint_id>` can call paid embedding APIs. Check target, privacy, model access and budget first. Use `python -m app.create_staff --help` for staff provisioning.

## Implementation map

[main.py](main.py) registers routers and error handlers. Follow requests from [app/routers](app/routers) through [services](app/services.py), [CRUD](app/crud.py), [models](app/models.py) and [database](app/database.py). Pydantic contracts and response mapping live in `app/schemas.py`, `app/ai/schemas.py` and `app/mappers.py`. Keep permissions, transitions, SLA arithmetic and writes in deterministic backend code.

| Area | Current behavior and entry points |
|---|---|
| Access | `/auth/register`, `/auth/login`, `/auth/me`. [security.py](app/security.py) uses password hashing and JWT bearer tokens, issuer `sara`, audience `sara-api`, 30 minutes. Citizens see their own cases, officers their department and admins across departments. |
| Intake | `POST /intake/extract` accepts citizen text. `app/ai/extraction.py` and `intake.py` return a structured preview with missing fields, errors and optional payload. Collect title, description, category code, locality, taluka, six-digit PIN and urgency 1–5. Preview does not persist. Require citizen review before a separate `POST /complaints`. No voice UI or end-to-end confirmation flow yet. |
| Tracking | `/categories`, `/departments`, `/complaints` and `/complaints/{complaint_id}`. Creation assigns the category's department, sets Assigned, records creation, assignment and the policy decision, and queues an agent run in the same transaction. Officers/admins use `/status` for Assigned → In Progress → Resolved. Citizens `/confirm-resolution` (Resolved → Closed) or `/reopen` (dispute; queues a `work_order.reopened` webhook). Only the citizen closes a case. Staff can inspect `/audit-logs`. |
| Assistant | `POST /assistant/chat` uses `app/ai/assistant.py`, `tools.py` and `tool_executor.py`. Tools read owned complaint status/lists, categories and department information. Derive identity from authentication. Keep write actions separate. |
| Memory | `app/ai/history_ingest.py`, `history_index.py`, `case_retriever.py` and `case_memory.py` implement historical retrieval and advisory recommendations with reference validation. Policy precedes retrieval. Sensitive or identity-hidden inputs return human review. This is a Python workflow without a dedicated public route. |
| Incidents | Admin endpoints under `/duplicates` propose matches, list pending proposals, record decisions and inspect incidents. [incident_service.py](app/ai/incident_service.py) is the database workflow. `app/ai/duplicates.py` is an in-memory prototype. Approval links records through `incident_members`. Rejecting a proposed link leaves the grievance intact. |
| Policy | [policy.py](app/policy.py) `evaluate_policy()` is a pure function over the `category_policy` view (008). Queues ROUTINE / HUMAN_REVIEW / RESTRICTED_REVIEW with reason codes (unmapped, sensitive, identity hiding, model-flagged, personal data, low confidence, auto-resolution eligibility). Stored in `complaint_policy_decisions`. Officers need `users.restricted_clearance` to see restricted cases. Optional `intake_confidence` / `intake_sensitive_hint` on `POST /complaints` can only tighten decisions. `GET /review-queue`. |
| Deadlines | Creation uses UTC time plus operational category `sla_hours`. Admin `POST /complaints/escalate-overdue` selects unresolved (not Resolved/Closed), previously un-escalated rows with `sla_deadline <= now`. AI-8: [sla_scoring.py](app/ai/sla_scoring.py) (pure, R = 0.4T + 0.3D + 0.2H + 0.1B, Laplace smoothing, warnings) and [sla_service.py](app/ai/sla_service.py) (incident-aware workload, recurrence, alert upsert). Admin `/sla/risks`, `/sla/risks/{id}`, `/sla/scan`, `/sla/alerts`; worker `python -m app.ai.sla_worker`. Advisory only. |
| Orchestration | [app/orchestration](app/orchestration): durable `agent_runs` (claim with SKIP LOCKED, lease, retry with backoff, idempotency per text version). Policy gate → embedding reuse-or-create → case memory, duplicates, SLA, recurrence (concurrent, own sessions) → one write stage: recommendation, pending proposals, alert, notification and webhook outboxes, `ai_audit_events` (AI_SYSTEM, model, confidence, reasoning). Restricted cases never reach external AI. Worker `python -m app.orchestration.worker`; admin `POST /agent-runs/process`; staff `GET /complaints/{id}/analysis`. Webhooks only to a localhost `MOCK_WEBHOOK_URL`, else simulated. |

## Three data domains that must stay distinct

1. **Operational `sara`.** Fresh Docker development has four codes, `low_water_pressure`, `water_leakage`, `drainage`, `garbage`. Test fixtures and the extraction schema also support `streetlight` and `pothole`. A valid preview can therefore fail on submission. Test and development constraints and department labels differ too. Verify both targets when changing contracts.
2. **Synthetic history.** [data](data) contains 20 departments, 30 policy categories and 800 Nanded-area example grievances. Preserve CSV IDs. Join history to the master by `category_id` and directory by `department_id`. Join master `responsible_department_id` to directory `department_id`. Import into `demo_departments`, `demo_categories`, `demo_grievances`. Dates and `sla_days` here differ from operational timestamps and hours. Five current master rows have both privacy flags set and disallow auto-resolution. Evaluate each flag independently. Never contact placeholder addresses or webhook IDs.
3. **Vectors.** Historical `demo_case_embeddings` and live `complaint_embeddings` serve different purposes. Use `text-embedding-3-small`, 1536 dimensions, and source hashes for freshness. Changing embedding space requires coordinated validation, migration and reindexing. `demo_rag_eligible` selects synthetic, resolved/closed, dated human resolutions with text, excluding AI closures and privacy flags on both history and master. Index eligible evidence only. Ingestion alone leaves vectors unpopulated.

**Duplicate prerequisites.** `duplicate_category_policy` (redefined in 008) now uses `categories.external_category_id`: the four practice bridges (pothole → C001, water_leakage → C003, drainage → C008, streetlight → C009) plus every official code after `catalog_sync`. Import the master and index eligible complaints first. Check [views.sql](docker/views.sql) for eligible states and privacy filters. Match category, department, normalized taluka and locality, and PIN when both exist. [Scoring](app/ai/duplicate_scoring.py) uses a 72-hour window, semantic similarity ≥ 0.80 and composite ≥ 0.75. Composite = 0.8 × similarity + 0.2 × max(0, 1 − hours apart / 72) for qualifying candidates. Preserve every citizen's ID, history and independent status.

## What to build next

The following is a recommended order based on the observed gaps. The six intended capabilities are conversational intake, safety and policy, case memory, duplicate detection, predictive intelligence and controlled actions.

Items 1–3 below are now largely implemented on `feature/backend-core` (see the implementation map). Remaining from them: jurisdiction checks against `jurisdiction_mapping`, threshold calibration against held-out dates, and capturing affected population at intake.

1. **Unify policy and routing.** Agree on OpenAPI shapes with the frontend. Replace the limited category bridge with explicit master mappings and jurisdiction checks. Handle unknown categories, missing locations, low confidence and sensitive cases through restricted human review. Test fresh Marathi, Hindi, English and mixed inputs. A memory filter alone cannot protect the whole submission path.
2. **Implement and evaluate AI-8.** Start with advisory risk `R = 0.4T + 0.3D + 0.2H + 0.1B`. Normalize elapsed SLA fraction, historical department delay, historical category delay and current backlog respectively. Define sparse-data fallbacks, recurrence, thresholds and deduplicated supervisor alerts. Evaluate false positives and missed breaches. This heuristic has no validated accuracy. Consider severity, urgency and affected population separately from report count.
3. **Orchestrate controlled actions (AI-9).** Use explicit Python state transitions and typed tools. Sequence confirmation, policy checks, retrieval, duplicate review, risk and authorized actions. Make retries idempotent. Add simulated work orders, notification outbox, dispute history and per-citizen updates. Never let generated text grant permissions, auto-reject a grievance, determine liability or close sensitive cases. Routing does not establish resolution.
4. **Instrument and build interfaces.** Add sanitized traces early. Record actor (including `AI_SYSTEM`), model, time, affected ID, tool, confidence, evidence IDs, policy reason, outcome and errors. Keep private reasoning, secrets, identifying text and precise locations out of public traces. Label AI recommendations and uncertainty. Proposed Next.js/TypeScript views cover voice/text intake, preview, tracking, dispute, officer queues, restricted review, summaries, sentiment, incident groups and supervisor risk factors. No frontend or Langfuse integration is present here.

## Demo and team handoff

- **Routine:** Marathi streetlight report → follow-up → confirmed preview → department, deadline and tracking ID. Resolve the catalog mismatch first: the intake prompt still lists the six practice codes; point it at the official codes (`C001`…) that `catalog_sync` adds.
- **Sensitive:** harassment report → mask identity → restricted human queue. Verify unauthorized access fails and AI cannot close it.
- **Incident:** several water leaks near one bus stand → reviewed root incident → distinct IDs → explainable early warning and updates. Demonstrate the audit and sanitized trace.
- The roadmap proposes AI/agents, backend/data and frontend/demo leads. Confirm names and ownership of cross-cutting work. Rehearse unseen cases, aim for all three flows by hour 18, freeze by hour 30 and reserve the last six hours for verification and presentation. Prepare a second-laptop run, repeatable seed, working public trace link checked signed out, README, deck and 2–5 minute backup video.
- Confirm team ID, event rules on prebuilt code, submission format, hosting, model credits and actual SLA definitions. The supplied data cannot validate government policies or production performance.

## Latest verification and open work

**2026-12-29** — Added this handoff and [maintenance instructions](AGENTS.md). Checked the three PDFs, source, Docker SQL, CSV counts and generated OpenAPI paths. The preceding Docker setup run passed 95 tests, checked health and test-role isolation, imported 800 mock rows locally and exercised shared bootstrap on a disposable database. No fresh test run for this documentation change. Live cloud provisioning, paid indexing, public traces and complete demo scenarios remain unverified. Start with the catalog and privacy gaps above.

**2026-12-29, `feature/backend-core`** — Added the policy engine and official catalog sync (008), AI-8 SLA intelligence (009), AI-9 orchestration with outboxes and AI_SYSTEM audit (010), and the citizen confirm/dispute loop. `docker/init.sql` applies 008–010 on new volumes; `docker/migrate.sh` handles existing ones. Verified by replaying `docker/init.sql` on PostgreSQL 16 (not the pg19 image): 132 tests pass as `sara_tester` (95 existing + 37 new); history import, catalog sync, a concurrent orchestration run and the SLA worker run as `sara_app`. One existing test now expects 6 audit lines (policy line added). Not verified: the pg19/pgvector 1.0.0 image itself, paid embedding/LLM calls, the shared database. Next: Langfuse tracing on the `agent_runs.run_id` correlation ID, intake prompt on the official catalog, voice (`gpt-transcribe`), then the frontend against `/openapi.json`.
