# Backend: `app/` and `main.py`

FastAPI + Pydantic v2 + SQLAlchemy 2 + psycopg 3. JWT sign-in with three roles: citizen, officer and admin. The guiding rule is **"AI advises, rules decide"**: models extract and suggest, and deterministic code makes every decision that changes a case.

| Path | What it holds |
|---|---|
| `main.py` | App entry point, routers, CORS |
| `app/routers/` | HTTP endpoints: auth, intake, complaints, drafts, tasks, evidence, policy, escalations, hotspots, duplicates, SLA, orchestration, security, assistant, catalog |
| `app/services.py`, `authorization.py`, `policy.py` | Complaint lifecycle, permission checks, policy gate |
| `app/ai/` | Intake extraction (offline-first), `guard.py` (adversarial input + secrets), `urgency.py`, `location.py`, `case_memory.py` / `case_retriever.py` (pgvector similar cases), duplicate scoring, SLA scoring, `evidence.py` (photo verification), `hotspots.py`, speech/transcription |
| `app/orchestration/` | Agent workflow: job queue, orchestrator, worker, actions, outbox delivery |
| `app/policy_updates.py` | Ext 01 live policy packs (validate → activate → roll back) |
| `app/tasks.py` | Ext 03 multi-department tasks and loop detection |
| `app/followups.py` | Ext 05 drafts, idempotent submit, silent-citizen reminders |
| `app/escalations.py` | Ext 07 reopen and escalation ladder |
| `app/receipt.py` | AI decision receipt built only from stored records |
| `app/observability.py` | Langfuse tracing (IDs and codes only) |
| `app/scheduler.py` | Background worker (agent runs, SLA, follow-ups, escalations) |
| `tests/` | 38 pytest modules |
