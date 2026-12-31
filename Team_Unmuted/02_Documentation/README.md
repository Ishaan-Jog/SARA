# SARA: Smart Agentic Redressal Architecture

**Team THE UNMUTED · HackFusion 4.0**

SARA is a civic grievance system for Nanded district. Citizens report a problem in their own words: typed or spoken, in English, Hindi or Marathi. SARA turns it into a complete complaint, routes it to the right department under the current policy, and helps officers resolve it with evidence. Every case is tracked until the citizen confirms the fix. All data is synthetic.

**Design rule: AI advises, rules decide.** Language models read text, extract fields, find similar past cases and write suggestions. Deterministic code decides everything that changes a case: routing, deadlines, restriction, escalation and closure. Every AI step is recorded, and the AI Decision Receipt shows it.

## Features

**Citizens**
- Chat intake in EN/HI/MR, with voice input and a Listen button. The citizen reviews the draft and confirms before anything is filed.
- The citizen's original words are stored exactly as entered. Place names are also transcribed into English letters for officers.
- Server-suggested urgency with reasons, which the citizen confirms.
- Autosaved drafts, an offline waiting list, and idempotent submission (a retry never creates a duplicate).
- Track status, reply to follow-up questions, add before photos, then confirm or dispute the resolution. Only the citizen can close a case.

**Officers**
- Department-scoped queue and case analysis: similar past cases (pgvector), the policy decision and suggested actions.
- Multi-department tasks with dependencies.
- Before and after repair evidence.
- SLA alerts and an escalation timeline.

**Admins**
- Live policy versions, evidence review queue, silent citizens, recurring hotspots, security events, agent runs and notification outbox.
- **Grievance Impact Map**: a geographic heat map of every complaint across the Nanded talukas.

**Trust and safety**
- Adversarial-input guard (prompt injection, secrets, Aadhaar/PAN/bank numbers).
- Restricted handling for sensitive matters, with masked contact details on public screens and in AI inputs.
- Append-only audit tables.
- Langfuse traces that hold IDs and codes only.

## The 7 extensions: where to see each one

| # | Extension | Implementation | Screens | Tests |
|---|---|---|---|---|
| 01 | **Live policy & schema updates.** Activate V2→V3→V4 without a restart. Invalid packs are rejected with row and cause, and the previous version stays active. | `app/policy_updates.py`, `app/routers/policy.py`, `sql/011`, `sql/014` | Staff → Policy | `tests/test_extension01.py` |
| 02 | **Adversarial inputs.** Offline-first intake, injection and secret detection, protected intake reports, explicit confirmation. | `app/ai/guard.py`, `app/ai/intake.py`, `app/ai/relevance.py`, `docker/security.sql` | Citizen chat, Staff → Security | `tests/test_extension02.py`, `test_chat_relevance.py` |
| 03 | **Multi-department tasks.** Dependencies, owners, deadlines. Transfer loops are detected and escalated. | `app/tasks.py`, `app/routers/tasks.py`, `sql/012_department_tasks.sql` | Case view → Tasks | `tests/test_extension03.py`, `test_task_permissions.py` |
| 04 | **Field verification & anti-spoofing.** Reused, cropped or re-saved photos, location and time checks. Doubtful cases go to admin review, and Resolved is blocked until a person decides. | `app/ai/evidence.py`, `app/routers/evidence.py`, `sql/012_field_evidence.sql` | Case view → Repair evidence, Staff → Evidence review | `tests/test_evidence.py` |
| 05 | **Silent citizens & drafts.** Autosave, resume, idempotent submit, reminders, then a human after the cap. Silence never closes a case. | `app/followups.py`, `app/routers/drafts.py`, `sql/012_drafts_and_followups.sql` | Citizen chat, Staff → Silent citizens | `tests/test_extension05.py`, `test_drafts.py` |
| 06 | **Recurring hotspots.** Incidents grouped by place and category. Recurring vs single vs unrepaired, rule-based cause, inspection proposals. Admin impact map. | `app/ai/hotspots.py`, `app/routers/hotspots.py`, `sql/013_hotspot_inspections.sql` | Staff → Recurring hotspots | `tests/test_hotspots.py`, `test_map_points.py` |
| 07 | **Reopening & escalation.** Dispute or missed SLA moves the case one tier (duty officer → supervisor → senior officer → human intervention), keeping the history under one complaint ID. | `app/escalations.py`, `app/routers/escalations.py`, `sql/013_reopen_escalation.sql` | Case view → Escalation, citizen dispute | `tests/test_extension07.py` |

Screenshots of each are in [`03_Demo/Screenshots`](../03_Demo/Screenshots).

## Technologies
- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2, psycopg 3, JWT, Pillow
- **Database:** PostgreSQL 19 + pgvector 1.0.0
- **AI:** OpenAI chat, embeddings, transcription and speech models, all optional, with an offline fallback
- **Observability:** Langfuse
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS 4, Leaflet + leaflet.heat, Recharts
- **Infrastructure:** Docker Compose (db, api, worker, tests, web)

## Architecture
See [Architecture_Diagram.png](Architecture_Diagram.png) and [Project_Overview.pdf](Project_Overview.pdf).

1. The citizen writes or speaks.
2. **Intake**: guard → local extraction → optional model → urgency and location. The citizen confirms.
3. **Complaint service**: the policy gate (active policy version) decides routing, SLA and restriction, writes audit records and queues an agent run in the same transaction.
4. The **Worker** runs the agent workflow: classification, similar cases, duplicates, case analysis. Results are stored as advice. Actions go through an outbox.
5. Officers act. Tasks, evidence checks and escalations are all rule-based.
6. The citizen confirms or disputes.

## Observability (Langfuse)

Every AI step is traced in Langfuse. The traces hold IDs, codes, scores, token counts and timings only: no complaint text, names, phone numbers or addresses.

- **Project:** https://cloud.langfuse.com/project/cmy8s2h6r01tnad0epzfsxnjz
- Example traces:
  - Agent workflow run (classification, similar cases, duplicates, case analysis): https://cloud.langfuse.com/project/cmy8s2h6r01tnad0epzfsxnjz/traces/8b383759fa57a2fb5860995a218c2739
  - Marathi intake preview: https://cloud.langfuse.com/project/cmy8s2h6r01tnad0epzfsxnjz/traces/c34e1bfaa25130eb25284dc9ee5dd1df
  - Voice intake: https://cloud.langfuse.com/project/cmy8s2h6r01tnad0epzfsxnjz/traces/8594cc0991a2d54ee9e2a081b379dd67
  - Field-evidence description: https://cloud.langfuse.com/project/cmy8s2h6r01tnad0epzfsxnjz/traces/ffcde3a847738d458a1d2792e6cad757

Export of 31 Dec 2026: 52 traces (intake-preview 24, complaint-workflow 15, voice-intake 8, evidence 1, voice output 1, QA 3), no errors, 38,164 tokens.

## Setup
See [`06_Setup_Instructions`](../06_Setup_Instructions):
- [Installation guide](../06_Setup_Instructions/Installation_Guide.md)
- [Environment variables](../06_Setup_Instructions/Environment_Configuration.md)
- [Requirements](../06_Setup_Instructions/Requirements.txt)

Short version:
```
python docker/setup.py
docker compose --env-file .env.docker up -d --build --wait
docker compose --env-file .env.docker exec api python -m app.ai.history_ingest
docker compose --env-file .env.docker exec api python -m app.catalog_sync
docker compose --env-file .env.docker --profile web up -d web     # http://127.0.0.1:5173
```

## Testing
See [`04_Test_Cases`](../04_Test_Cases): `Test_Cases.pdf` and `Sample_Test_Data/`.

## Features that need external credentials, and known limits
- **Need `OPENAI_API_KEY`:**
  - the AI agent workflow (classification, case analysis, duplicate reasoning);
  - model-based extraction;
  - voice transcription;
  - server text-to-speech;
  - the optional photo description;
  - building the similar-case embedding index (`python -m app.ai.history_index`, which costs money).

  Without a key, intake uses the offline extractor and every rule-based feature still works.
- **Need Langfuse keys:** observability traces. Without them, tracing is off and nothing else changes.
- **Notifications and work orders** are mock. They are written to an outbox, and webhooks go only to your own local `MOCK_WEBHOOK_URL`. No real SMS, e-mail or external system is contacted.
- **Map tiles** come from OpenStreetMap and need internet access. Complaint locations are placed at taluka centres with a fixed offset per locality, because the synthetic data has no real coordinates.
- **The escalation "senior officer"** is a role tier. Where no such user exists, the case goes to an admin.
- **Phone photos in HEIC format** must be converted to JPEG, PNG or WebP before upload.
- The system is a prototype on synthetic Nanded data. It has not been load-tested beyond the local checks in the test report.
