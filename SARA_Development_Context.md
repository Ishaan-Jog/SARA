# SARA — Complete Development Context & Technical Roadmap

**Project:** SARA (Smart Agentic Redressal Architecture)  
**Team:** THE UNMUTED / HackFusion 4 preparation  
**Context snapshot:** 29 December 2026  
**Purpose:** A self-contained reference for future developers and coding assistants. Read this before adding features, changing the database, or generating the next lesson.

> **Status and source of truth:** This is a reconstruction of the SARA learning project from the development conversation, user-reported tests and outputs, the SARA master blueprint, the HackFusion roadmap, and the illustrative datasets. The actual local Python repository was not available for inspection when this document was created. Names and signatures below describe the course baseline; verify against the current source code, database and OpenAPI schema before editing. Do not assume every supplied lesson was implemented verbatim, or that planned features are already working. The checked-in code and migrations take precedence over this context document.

---

## 1. Project overview

SARA is a multilingual, proactive and accountable civic grievance management system. Instead of a conventional complaint portal that only accepts forms and displays status, SARA helps citizens describe a problem naturally, extracts structured information, assigns it to the appropriate department, retrieves prior resolutions, detects reports of the same physical incident, and recommends intervention before a service deadline is breached.

The current SARA backend is an incremental training implementation used to learn the actual technologies before the 36-hour hackathon. It focuses on building a reliable Python backend and integrating AI into deterministic civic workflows. The eventual SARA application adds an integrated citizen-facing experience, officer and supervisor dashboards, controlled agent orchestration and observability.

The system is designed around **assistive AI under backend control**, not an unrestricted autonomous chatbot. It cannot physically fix a road or repair a pipeline. It facilitates routing, coordination, evidence retrieval, monitoring and communication; authorized humans remain accountable for actual resolution.

### Problems being addressed

- Citizens may not know which department handles their issue, or may be more comfortable reporting in Marathi or Hindi than in English.
- Unstructured descriptions often lack required data such as locality or taluka.
- Different citizens can report the same incident. Treating every report as unrelated duplicates work.
- Departments may resolve cases late; a passive overdue report is less useful than a proactive alert.
- Officers need relevant historical evidence without treating previous resolutions as guaranteed answers.
- Sensitive complaints need restricted handling and privacy protection.
- AI decisions and database changes need traceability and explicit accountability.

### Six target SARA capabilities

| Capability | Responsibility | SARA status |
|---|---|---|
| Conversational Intake Agent | Multilingual extraction, missing fields, follow-up, citizen preview and confirmation | Text extraction and preview developed; unified multi-turn and voice intake planned |
| Safety & Policy Agent | Category-master rules, sensitivity, identity hiding and action eligibility | Policy filters exist in historical retrieval, matching and risk; centralized sensitive-case handling planned |
| Case Memory Agent | Semantic retrieval of historical complaints and resolution evidence (RAG) | Lesson AI-6 implementation supplied; full test result not confirmed |
| Duplicate Detection Agent | Semantic, spatial, category and temporal matching; incident proposals | Lesson AI-7 supplied; successful pending proposal observed |
| Predictive SLA Intelligence Agent | Explainable SLA risk, workload, recurrence and supervisor alerts | Lesson AI-8 supplied; local execution and test outcome not confirmed |
| Autonomous Action Agent | Controlled assignment, notifications, escalation and mock department integrations | Original backend assignment and lifecycle implemented; coordinated actions planned |

The existing citizen assistant is an additional read-only conversational interface, not a replacement for the intake or action agent.

### Important project boundary

The HackFusion sample datasets are illustrative synthetic data, not guaranteed to be the actual competition datasets. Exact problem statement, scoring rubric, permitted technologies, final data schema, policy constraints and pre-written code rules must be checked with the organizers. SARA is preparation; do not assume this practice code can be submitted or copied into the competition repository unless the rules allow it.

---

## 2. Current progress and verification

Two learning courses led to the current implementation.

### Backend course (SARA)

| Lesson | Topic and output |
|---|---|
| 1 | FastAPI fundamentals, HTTP routes and complaint API |
| 2 | Pydantic data validation, nested location, defined request/response models |
| 3 | PostgreSQL, relational schema for departments, complaints and audit logs |
| 4 | SQLAlchemy ORM, relationships, database engine and sessions |
| 5 | Integration of FastAPI, Pydantic, SQLAlchemy, PostgreSQL; dependency injection, CRUD, response mappers |
| 6 | Complete API: routers, services, category-to-department assignment, status transitions, SLAs, escalation, JWT authentication, RBAC and Pytest |

### SARA Agentic AI Development course

| Lesson | Topic and output |
|---|---|
| AI-1 | OpenAI API, message/prompt fundamentals, token/context limits and complaint summarization |
| AI-2 | Structured outputs, multilingual complaint extraction, missing-field detection, validated preview |
| AI-3 | OpenAI function calling, read-only assistant tools, authorization and bounded tool loop |
| AI-4 | Embeddings and NumPy cosine similarity; prototype duplicate detection |
| AI-5 | pgvector, vector indexing, model metadata, semantic complaint search |
| AI-6 | Dataset ingestion, historical vector index, grounded Case Memory Agent (RAG) |
| AI-7 | Composite duplicate scoring, proposals, approval and incident grouping |
| AI-8 | Historical SLA analysis, workload, recurrence, explainable SLA risk and persistent alerts |
| AI-9 (next, planned) | Multi-agent orchestration, automatic indexing, shared typed workflow state, durable jobs, controlled actions |
| Later (planned) | Real Langfuse instrumentation, unified conversational intake, voice, policy hardening, notifications, frontend, evaluation and deployment |

### What has actually been confirmed

- The five backend tests passed after fixing database type/constraint mismatches.
- Early AI tests passed after fixing imports and test collection issues.
- The urgency scale was explicitly changed to **1 = least urgent, 5 = critical**. Never reverse it.
- PostgreSQL/pgvector indexing and semantic search were reported working; the user reported all tests passing after AI-5.
- AI-7 initially returned empty duplicate proposals. A new complaint (#16) produced a pending proposal against complaint #13, with semantic similarity 0.9321273427 and composite duplicate score 0.9446634505.
- There is no confirmed result of approving that proposal, no verified multilingual duplicate success, and no confirmed cumulative test count for AI-6, AI-7 or AI-8.
- AI-8 implementation and testing instructions were provided; rerun the tests before depending on them.
- Langfuse setup and a simulated trace example were taught after AI-8. Its local execution and real SARA instrumentation are not confirmed.
- No complete frontend, production deployment or end-to-end orchestration has been confirmed.

Use these distinctions in project reports. A lesson being delivered is not proof that the user ran all code successfully.

---

## 3. Technologies and prerequisites

### 3.1 Current development stack

| Technology | How SARA uses it | Concepts to know |
|---|---|---|
| Python (user environment: 3.13.2 on Windows) | Language for HTTP services, database access, agents, workers and tests | Functions, type hints, modules, classes, dataclasses, exceptions, context managers, datetime, async/await |
| FastAPI | REST endpoints, automatic OpenAPI/Swagger, dependencies, routing, validation | HTTP methods, JSON, status codes, route parameters, dependencies, middleware |
| Uvicorn | ASGI server serving the FastAPI app | Import path, host/port, development reload |
| Pydantic v2 | Typed request/response schemas, nested models, structured LLM outputs and policy/tool contracts | BaseModel, Field, config, validators, model_validate, model_dump, strict types |
| PostgreSQL | Transactional source of truth for complaints, users, catalog, audit logs, historical data and risk alerts | Tables, foreign keys, joins, views, aggregate queries, indexes, constraints, transactions, timestamptz |
| SQLAlchemy 2.x | ORM models, relationships, database sessions and queries | Mapped, mapped_column, relationship, select, flush, commit, rollback, SessionLocal |
| psycopg (v3) | PostgreSQL driver underneath SQLAlchemy | Connection URLs and database errors |
| pgvector (PostgreSQL extension + Python package) | VECTOR(1536), cosine distance queries, vector indexing | Vectors, distance vs similarity, exact vs approximate nearest neighbors |
| NumPy | Numerical arrays and cosine similarity calculations | dot products, L2 norm, dimensions, finite numbers |
| OpenAI Python SDK | Responses API, structured extraction, tool calls and embeddings | Prompt instructions, model configuration, JSON schema, token budgets, refusal/failure handling |
| python-dotenv | Load local environment settings and credentials | .env, .gitignore, OS environment |
| JWT + password hashing | Login and bearer tokens, role checks | Hashing vs encryption, token expiration, scopes; inspect app/security.py for actual package and algorithm |
| Pytest + FastAPI TestClient | Mock LLM calls and PostgreSQL-backed endpoint integration tests | Fixtures, mocking, dependency overrides, isolated transactions |
| psql and Swagger UI | Database inspection, API experimentation and debugging | SQL CLI, JSON payloads, JWT authorization |

For someone familiar with Java/Hibernate/MySQL, SQLAlchemy serves a similar object-relational mapping purpose to Hibernate. A SQLAlchemy Session is a unit of work, not a permanent global database connection. PostgreSQL is the relational replacement for MySQL here; PostgreSQL-specific extensions, types, dialect SQL and case-sensitivity/encoding rules make it important not to copy MySQL syntax blindly.

### 3.2 Technologies expected for the next phases

| Technology | Purpose | Decision status |
|---|---|---|
| asyncio / asyncio.to_thread | Concurrent independent agent analyses after policy and vector readiness | Planned for AI-9; prefer a simple Python orchestrator initially |
| Langfuse | Trace AI generations, agent spans, latency, cost and outcomes | Demo taught; production-safe tracing planned |
| Speech-to-text API (OpenAI audio transcription or selected alternative) | Marathi/Hindi/English spoken grievances, with text confirmation | Planned; model and browser audio format not locked |
| Next.js + React + TypeScript | Citizen and staff web interfaces | Proposed full SARA stack, not implemented |
| Tailwind CSS + shadcn/ui | Accessible responsive interface components | Proposed |
| React Hook Form + Zod | Frontend input validation and preview editing | Proposed; backend validation remains authoritative |
| Alembic | Versioned schema migrations | Recommended for mature deployment; practice uses manual SQL scripts |
| Docker / Docker Compose | Reproducible local database/backend/frontend environment | Planned |
| Notification adapter / mock HTTP webhook | Simulated citizen updates and department task delivery | Planned; do not contact placeholder addresses |
| Playwright | Complete browser workflow tests | Optional after core API and UI work |
| Redis, Celery/RQ, LangGraph, n8n, Leaflet | Advanced job queue, graph orchestration, integration automation or GIS | Optional; not required today |

### 3.3 Environment setup (Windows-oriented)

Prerequisites: Python, Git, PostgreSQL server and psql, pgvector built/installed for the actual PostgreSQL version, an IDE, an OpenAI project/API key with usable credits. For future UI work add Node.js and a package manager; for deployment add Docker. Use UTF-8 terminals and files.

Example commands from the SARA root (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
# Prefer pinned, verified project dependencies if requirements.txt exists:
python -m pip install -r requirements.txt
# If reconstructing a development environment, install the known core stack:
python -m pip install fastapi "uvicorn[standard]" "sqlalchemy>=2" "psycopg[binary]" pydantic python-dotenv openai numpy pgvector pytest httpx
# Install actual JWT/password hashing packages used by app/security.py.
python -m uvicorn main:app --reload
```

The second install line is a reconstruction aid, not a verified lockfile. Inspect the repository's imports and installed versions; do not blindly upgrade a working environment. The user historically used Pytest 9.2.0 and Pydantic 2.x.

Swagger UI: http://127.0.0.1:8000/docs  
OpenAPI JSON: http://127.0.0.1:8000/openapi.json

### 3.4 Environment settings

Use a local .env file; add .env and .venv to .gitignore. Never include real passwords, tokens, keys or private citizen records in this context file, logs or examples.

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_USER=your-user
DB_PASSWORD=your-password
DB_NAME=sara
# Integration tests use a separate sara_test database on the same server.

# Use the existing security settings expected by app/security.py.
# Configure a strong JWT signing secret and token lifetime.

OPENAI_API_KEY=your-key
OPENAI_MODEL=your-configured-compatible-model
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_EMBEDDING_DIMENSIONS=1536

# Optional future tracing configuration; choose your project's region.
LANGFUSE_PUBLIC_KEY=your-public-key
LANGFUSE_SECRET_KEY=your-secret-key
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_TRACING_ENVIRONMENT=development
```

The LLM model is configurable rather than hard-coded to a potentially unavailable name. The vector index, however, is explicitly coupled to the embedding model and dimensions. Changing embeddings requires a migration/reindex strategy.

### 3.5 Database setup and running migrations

- Create a development database named sara and a separate sara_test database.
- Use a non-superuser application role with appropriate table and sequence permissions. Use an authorized setup account to install pgvector and create/alter schema objects.
- Run `CREATE EXTENSION IF NOT EXISTS vector;` in **both** databases after installing pgvector on the server.
- Apply original backend schema and Lesson 6 migrations, then AI migrations in order. Verify role, connection URL and target DB before changing schema.
- Course SQL files: sql/005_pgvector.sql, sql/006_case_memory.sql, sql/007_incidents.sql, sql/008_sla_intelligence.sql. Earlier migration names should be checked locally.
- Seed the required catalog (departments and six practice categories); import illustrative history into development database. Test fixtures should insert their own history inside transactions; avoid prepopulating the test DB with development data.
- SQLAlchemy create_all does not add missing columns or modify existing column types. Use explicit migrations for schema drift.
- Use timezone-aware timestamps (timestamptz) for live deadlines. Historical CSV dates have date granularity; risk analysis uses an explicit Indian Standard Time date cutoff.
- For Marathi/Hindi in psql: set client encoding to UTF8 with `\encoding UTF8`; if needed use `chcp 65001` and `$env:PGCLIENTENCODING="UTF8"` before connecting. Ensure actual text was stored correctly, not just displayed correctly.

---

## 4. Architecture and data flow

### Current architecture (separately callable components)

```mermaid
flowchart TD
    Client["Swagger / API client"] --> Auth["JWT authentication + RBAC"]
    Auth --> Intake["POST /intake/extract"]
    Auth --> Assistant["POST /assistant/chat"]
    Auth --> Complaints["Complaint API"]
    Intake --> LLM["OpenAI Responses API"]
    Intake --> Preview["Pydantic validated preview"]
    Preview --> Review["Citizen reviews and submits"]
    Review --> Complaints
    Assistant --> Tools["Read-only authorized tools"]
    Tools --> DB[(PostgreSQL)]
    Complaints --> Services["Service / CRUD / response mapper"]
    Services --> DB
    Admin["Admin endpoints / local CLI"] --> V["Indexing + pgvector"]
    Admin --> Memory["Case Memory"]
    Admin --> Dup["Duplicate proposal / approval"]
    Admin --> SLA["SLA Intelligence"]
    V --> DB
    V --> Emb["OpenAI embeddings"]
    Memory --> DB
    Memory --> LLM
    Dup --> DB
    SLA --> DB
```

### Target architecture (after orchestration)

```mermaid
flowchart TD
    UI["Citizen chat: voice / text"] --> Intake["Intake + multi-turn draft"]
    Intake --> Confirm["Preview, corrections, explicit confirmation"]
    Confirm --> Register["Existing authenticated complaint creation"]
    Register --> Job["Durable orchestration job"]
    Job --> Policy["Deterministic policy + privacy gate"]
    Policy -->|Restricted or uncertain| Human["Restricted human review"]
    Policy -->|Eligible / cleared| Embed["Generate or reuse current embedding"]
    Embed --> RAG["Case Memory Agent"]
    Embed --> DD["Duplicate Agent"]
    Embed --> Risk["SLA Intelligence Agent"]
    RAG --> Decision["Validate results and permitted actions"]
    DD --> Decision
    Risk --> Decision
    Decision --> Action["Controlled backend actions"]
    Action --> DB[(Operational PostgreSQL + pgvector)]
    Action --> Outbox["Mock notifications and work-order webhooks"]
    DB --> Officer["Officer / supervisor dashboards"]
    DB --> Citizen["Citizen tracking and dispute"]
    Job -.-> Trace["Sanitized Langfuse traces"]
    Action -.-> Audit["Persistent audit records"]
```

Backend is the source of truth. An LLM cannot grant roles, invent departments, change SLA arithmetic, bypass policy checks, silently submit a citizen's draft, or close complaints just because historical text suggests a solution.

### 4.1 Current layered backend

- Router: HTTP request, dependency injection, auth and status-code translation.
- Pydantic schemas: input constraints, typed contracts and serialized responses.
- Service: business rules, department selection, authorization, transitions, deadline computation and transaction boundaries.
- CRUD/repository: SQLAlchemy queries and persistence.
- ORM models: relational SQL table mapping.
- Response mappers: turn ORM objects into API models; for example ORM relation Complaint.department is a Department object, but response department is its display name.
- AI modules: purpose-specific extraction, tools, retrieval, scoring, and analysis. Agents use existing services and narrowly scoped queries; they do not expose unrestricted SQL execution to LLMs.

### 4.2 Course directory layout

The user reorganized the project: routers/ contains router-related files, app/ contains other Python files, and main.py remains at the root. The following is the course layout / expected inventory, not a filesystem audit. Some helpers may have been renamed or locally changed.

```text
SARA/
├── main.py
├── .env                       # local only
├── .gitignore
├── requirements.txt           # maintain actual pins
├── pytest.ini                 # testpaths = tests
├── app/
│   ├── __init__.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── crud.py
│   ├── services.py
│   ├── security.py
│   ├── mappers.py
│   └── ai/
│       ├── __init__.py
│       ├── llm.py
│       ├── prompts.py
│       ├── schemas.py
│       ├── extraction.py
│       ├── intake.py
│       ├── tools.py
│       ├── assistant.py
│       ├── similarity.py
│       ├── embeddings.py
│       ├── duplicates.py       # older in-memory duplicate prototype
│       ├── vector_store.py
│       ├── vector_demo.py
│       ├── history_schemas.py
│       ├── history_ingest.py
│       ├── history_index.py
│       ├── case_retriever.py
│       ├── case_memory.py
│       ├── case_memory_demo.py
│       ├── duplicate_scoring.py
│       ├── incident_service.py
│       ├── sla_scoring.py
│       ├── sla_service.py
│       ├── sla_worker.py
│       └── tracing_demo.py    # tutorial, local existence unconfirmed
├── routers/
│   ├── __init__.py
│   ├── auth.py
│   ├── catalog.py
│   ├── complaints.py
│   ├── intake.py
│   ├── assistant.py
│   ├── duplicates.py
│   └── sla.py
├── sql/
│   ├── ...                    # earlier backend schema/updates
│   ├── 005_pgvector.sql
│   ├── 006_case_memory.sql
│   ├── 007_incidents.sql
│   └── 008_sla_intelligence.sql
├── data/
│   ├── grievance_category_master.csv
│   ├── department_directory.csv
│   └── mock_grievance_history.csv
└── tests/
    ├── test_api.py
    ├── test_ai.py
    ├── test_extraction.py
    ├── ...                    # tool, similarity, vector and RAG tests
    └── test_sla_scoring.py
```

Use absolute imports such as `from app.models import Complaint` and `from app.ai.embeddings import embed_text`. Avoid `from models import Complaint` after moving files into app/. Run modules from the root with `python -m app.ai.<module>`, not by directly executing a nested source file. Ensure package __init__.py files exist and include routers in main.py.

---

## 5. Operational backend and API contracts

### 5.1 Core relational data model

| Table | Purpose / important fields |
|---|---|
| departments | Integer PK id, name, default sla_hours |
| categories | Integer PK id, unique code, display name, department_id FK, sla_hours |
| users | User PK, username, password hash, role, department_id (for officers), active status |
| complaints | One independently trackable citizen record: id, title, description, citizen_id, category_id, department_id, locality, taluka, optional pincode, integer urgency, status, created_at, sla_deadline, resolved_at, escalated_at, resolution_note |
| audit_logs | Complaint lifecycle/business events, actor and timestamp; verify original columns before extending |

Each complaint belongs to a citizen, category and department. Department has many categories and complaints. Do not replace the relational department_id with a string. A category code in a request is resolved to a database Category; the backend chooses the configured department and SLA.

Practice catalog (not the full official category master):

| category_code | Department | Practice SLA |
|---|---|---:|
| water_leakage | Water Supply | 48 h |
| low_water_pressure | Water Supply | 72 h |
| streetlight | Electrical | 48 h |
| pothole | Road Maintenance | 120 h |
| garbage | Sanitation | 24 h |
| drainage | Sanitation | 36 h |

These operational deadlines differ from historical dataset sla_days. Preserve each live complaint's configured/stored deadline; never substitute a historical SLA when evaluating live time consumption. Actual department names and mappings must be checked against local seed.

**Modeling conventions:** SQLAlchemy 2.x annotations `Mapped[str]`, `Mapped[int]`, etc. map fields; at instance access, description is a string and urgency is int. Define relationships as `Mapped[Department]` for a required department relation. Use a separate scalar FK `department_id: Mapped[int]`. Match API filter types to the intended contract (e.g., department name str | None vs department object or int ID); perform the translation in an appropriate layer. Pydantic v2 nesting and manual mappers handle flattened/related data.

### 5.2 Authentication and permissions

- Citizen registers/logs in and receives a JWT bearer token.
- Citizen can submit and read their own complaints, see status/history and use allowed reopening workflow.
- Officers can access complaints allocated to their own department and update permitted statuses.
- Admin has supervisory access and can trigger escalation, duplicate review and SLA intelligence endpoints.
- Public registration must not allow choosing elevated roles.
- Cross-citizen ID access is hidden (typically 404); unauthorized functions return 403.
- No LLM or client-supplied user_id/role can override server-side identity.
- Existing auth is real backend RBAC; retain it despite the older hackathon roadmap suggesting a role-switcher as a time-saving demo alternative.
- General officer/admin access is not sufficient as a final restricted-case privacy policy. Add explicit restricted roles/clearance and field-level access later.

### 5.3 Complaint lifecycle

The course supports Pending, Assigned, In Progress, Resolved, Reopened. Creation typically produces Assigned. Officers cannot skip directly from Assigned to Resolved, and a resolution requires an appropriate note. Citizen can dispute/reopen a resolved record using the authorized reopening endpoint. The exact Reopened transition matrix must be checked in app/services.py before extending it. Historical data additionally has Submitted and Closed; these are historical labels, not a license to introduce unapproved live transitions.

The normal creation operation:
1. Validate title, description, category code, nested location and urgency.
2. Identify citizen from authenticated user.
3. Resolve live category and department and determine SLA hours.
4. Insert complaint with created_at and computed sla_deadline; record audit event.
5. Commit atomically and return mapped response including independent ID.

Current API escalates already overdue complaints on administrator command. AI-8 separately generates advisory alerts for at-risk cases before breach; it must not silently alter the original status, SLA deadline or escalation timestamps.

### 5.4 Existing endpoint inventory (course baseline)

| Method | Route | Purpose / access |
|---|---|---|
| POST | /auth/register | Citizen account creation |
| POST | /auth/login | Token issuance |
| GET | /auth/me | Current account |
| GET | /categories | Public catalog |
| GET | /departments | Public catalog |
| POST | /complaints | Register validated complaint, citizen |
| GET | /complaints | List visible complaints, scoped to authenticated role |
| GET | /complaints/{id} | Read authorized complaint |
| PATCH | /complaints/{id}/status | Authorized status transition |
| POST | /complaints/{id}/reopen | Reopen through allowed citizen workflow |
| GET | /complaints/{id}/audit-logs | Authorized audit history |
| POST | /complaints/escalate-overdue | Admin-triggered overdue escalation |
| POST | /intake/extract | Citizen natural-language extraction/preview; does not save |
| POST | /assistant/chat | Citizen read-only assistant |
| POST | /duplicates/{complaint_id}/propose?top_k=5 | Admin: generate/persist pending proposals |
| GET | /duplicates/proposals | Admin: inspect proposals |
| POST | /duplicates/proposals/{proposal_id}/decision | Admin: approve/reject |
| GET | /duplicates/incidents/{incident_id} | Admin: inspect incident grouping |
| GET | /sla/risks | Admin: ranked risk assessments |
| GET | /sla/risks/{complaint_id} | Admin: assessment and recurrence |
| POST | /sla/scan | Admin: evaluate and upsert advisory alerts |
| GET | /sla/alerts | Admin: view current alerts |

Verify route spelling, request/response schemas, query parameters and router registration in Swagger. There is no confirmed public Case Memory HTTP endpoint; the course runs that agent through a local CLI. Semantic search is also provided as a CLI/data-access helper, not necessarily an existing API route.

### 5.5 How a citizen submits a complaint today

The read-only assistant cannot currently register a grievance. The working flow is:

1. Register/login as citizen in Swagger and authorize with JWT.
2. Call POST /intake/extract with text such as:
   ```json
   {"text":"भोकर शहर, भोकर तालुक्यात कालपासून पाण्याची पाइपलाइन फुटली आहे."}
   ```
3. Inspect the extracted draft, missing fields, validation errors, readiness and payload. Provide missing information and rerun extraction using the combined text until ready.
4. Explicitly review and submit the validated payload using POST /complaints. An illustrative payload (not guaranteed to be the model's exact output):
   ```json
   {
     "title": "Water pipeline leakage",
     "description": "A water pipeline has been leaking since yesterday.",
     "category_code": "water_leakage",
     "location": {"locality": "Bhokar Town", "taluka": "Bhokar", "pincode": null},
     "urgency": 4
   }
   ```
5. Receive the complaint ID, department, status and SLA deadline. Track through GET /complaints or chat tools.
6. At this stage, indexing and AI analyses use their separate CLI/API entry points. They are not automatically triggered by successful submission.

The intended future citizen portal exposes one assistant experience: classify citizen intent, launch intake or tracking, ask follow-ups in the preferred language, review and confirm the draft, then submit via existing authenticated service. Backend confirmation and authorization must not be delegated to the LLM.

## 6. AI foundations, intake and assistant

### 6.1 LLM integration (AI-1)

app/ai/llm.py contains a client factory (create_client), an LLMError exception, and summarize_complaint(complaint, client, model). The summarizer uses the OpenAI Responses API with instructions, input, configured model, a bounded output-token budget and store=False. Prompts belong in app/ai/prompts.py (including COMPLAINT_SUMMARY_PROMPT). SDK timeout and bounded retries prevent unending calls. Inspect configured arguments for the chosen model; not all models support the same parameters.

- A prompt or instruction tells a model what task to perform; user content is untrusted data, not privileged instructions.
- Tokens are the units used for model inputs/outputs, context limits and billing. Keep inputs bounded and retrieve only useful context.
- A context window is a model's finite capacity for conversation and input history. Stateless calls need the relevant context passed explicitly.
- Check response status, incomplete responses, refusals and empty output. Do not silently treat them as success.
- Inject/mock the client for tests instead of invoking a paid external API.
- store=False is not a blanket guarantee about provider-side retention. Review provider settings and privacy requirements before handling real personal data.

### 6.2 Structured extraction (AI-2)

Important Pydantic contracts in app/ai/schemas.py:

| Model/type | Meaning |
|---|---|
| Language | Full literals english, marathi, hindi, mixed, unknown |
| CategoryCode | Six current SARA practice category codes |
| AISchema | Shared strict/extra-forbidden model behavior as defined in course |
| ExtractedLocation | Nullable locality, taluka and pincode fields (known vs missing) |
| ComplaintDraft | Detected language; nullable title/description/category/location/urgency |
| ComplaintPreview | draft, missing_fields, validation_errors, ready_for_confirmation, payload (ComplaintCreate or null) |
| IntakeRequest | Citizen text, bounded to 3000 characters in course |

extraction.py: extract_complaint(text, client, model) calls client.responses.parse with ComplaintDraft as text_format; validates completed response and output_parsed, detects refusals/incomplete output. COMPLAINT_EXTRACTION_PROMPT tells the model to identify information that is actually stated, not invent missing details.

intake.py: get_missing_fields and build_preview determine missing values; convert draft to ComplaintCreate only after validation. payload excludes the AI-only language field if the existing backend schema does not persist it. The practice database did not originally contain a language column, so persisting language is a future schema decision. Pincode is optional in the operational API/database, although the course preview may require it depending on local implementation; reconcile this deliberately.

**Language and urgency invariants:** Use language identifiers english, marathi, hindi, mixed, unknown throughout. Do not accidentally reintroduce short codes en/mr/hi unless using a provider adapter. Urgency 1 least, 5 critical; a model suggestion is not a final validated priority.

Missing data should produce a follow-up/preview, not a fake locality or default department. Voice, multi-turn state, structured follow-up questions, correction of prior fields and server-backed confirmation are not yet unified.

### 6.3 Function calling and secure tools (AI-3)

app/ai/tools.py provides typed definitions, an allowlist and scoped implementation with ReadOnlyTools(db, user), covering:
- get_complaint_status — retrieve only the authenticated citizen's authorized complaint.
- list_my_complaints — citizen's visible records.
- list_categories — approved category catalog.

app/ai/assistant.py implements run_assistant(message, client, model, executor). The model may return function-call requests. The backend parses arguments, validates them with Pydantic, dispatches via the allowlist, checks scope again, and returns function_call_output associated with the call ID. The loop is bounded (up to four tool calls and five model requests in the lesson). Invalid arguments and unsupported tools are safely handled.

No complaint creation, status mutation, raw SQL or arbitrary network access is exposed to this model. Tool parameters never authorize a different user's records. Preserve these controls when adding a unified assistant or approved write actions.

---

## 7. Embeddings, vector similarity and semantic search

### 7.1 Mathematical basis

An embedding maps a piece of text to a numerical vector. Semantically similar phrases may point in similar directions even if they use different words/languages.

For two nonzero vectors A and B:

```text
A · B = sum(A[i] * B[i])
||A|| = sqrt(sum(A[i]^2))
cosine_similarity(A,B) = (A · B) / (||A|| * ||B||)
cosine_distance(A,B) = 1 - cosine_similarity(A,B)
```

Similarity ranges from -1 to 1; cosine distance ranges from 0 to 2. Identical direction means similarity 1 and distance 0. A similarity is not a calibrated probability of duplication. Zero vectors and nonfinite values are invalid.

app/ai/similarity.py contains normalize_vector, cosine_similarity, cosine_distance and cosine_scores with validation. app/ai/embeddings.py contains EmbeddingConfig, embed_texts and embed_text. The default is text-embedding-3-small, 1536 dimensions; validate returned vector dimensions, indices, batch length and finiteness. The course batches up to 32 texts and bounds each text length (3000 characters). Keep accepted model and dimensions consistent for every comparison.

A prototype app/ai/duplicates.py implements in-memory duplicate matching. AI-7 moves the real proposal workflow into database-backed incident_service.py; do not confuse these two modules.

### 7.2 PostgreSQL vector storage (AI-5)

sql/005_pgvector.sql and ComplaintEmbedding ORM:
- complaint_embeddings.complaint_id: PK and FK to complaints; cascade deletion.
- embedding: VECTOR(1536) NOT NULL, nonzero vector check.
- embedding_model: TEXT, expected text-embedding-3-small.
- source_hash: CHAR(64), SHA-256 of canonical source text.
- indexed_at: timezone-aware timestamp.

app/ai/vector_store.py:
- prepare_complaint_text(title, description): canonical combined text.
- calculate_source_hash(text): SHA-256 of UTF-8 text.
- validate_config / validate_embedding: consistent vector model/dimension and finite values.
- upsert_embedding(db, complaint_id, embedding, source_text): conflict-safe PostgreSQL write; commit belongs to caller.
- index_complaint(complaint_id, client, config): reads snapshot and existing metadata, skips unchanged index, releases session before external call, rechecks source under lock before persisting. Uses its own SessionLocal, so it should not be called blindly from a transaction-bound test or before submission commits.
- search_my_complaints(db, citizen_id, query_embedding, top_k=5, min_similarity=0.0): owner-scoped query via pgvector distance.

A typical query concept:

```sql
-- :query_vector represents a typed bound parameter, not pasted user input.
SELECT complaint_id,
       1 - (embedding <=> :query_vector) AS similarity
FROM complaint_embeddings
WHERE embedding_model = 'text-embedding-3-small'
ORDER BY embedding <=> :query_vector
LIMIT 5;
```

Actual user-facing queries must join complaints and scope by citizen or authorized staff. The <=> operator is cosine distance. Use parameterization with the pgvector SQLAlchemy type rather than raw string interpolation.

Exact search is a useful correctness baseline on small datasets. HNSW and IVFFlat (using vector_cosine_ops) were taught as approximate nearest-neighbor indexes. HNSW uses a graph, often excellent recall/latency with greater index build/memory overhead; IVFFlat groups vectors into lists, requiring training data and appropriate list/probe tuning. Neither is mandatory for 800 sample rows. Benchmark recall, filters and latency before adopting approximate search; exact candidate filtering matters for duplicate eligibility.

CLI examples from project root:

```powershell
python -m app.ai.vector_demo index 16
python -m app.ai.vector_demo search 1 "water pipeline leakage"
```

The search argument is a citizen ID, not complaint ID. Use the relevant local ID, and inspect the CLI's help if its argument names changed. Index each needed complaint; missing vectors mean no semantic results.

---

## 8. HackFusion illustrative datasets

The provided files are synthetic demonstrations, not verified municipal records. Counts below were rechecked from the supplied CSVs.

| Filename | Records | Usage |
|---|---:|---|
| grievance_category_master.csv | 30 | Category taxonomy, service mapping, SLA policy, sensitive and identity-hiding rules |
| department_directory.csv | 20 | Department names, service scope, jurisdiction and fake notification/webhook info |
| mock_grievance_history.csv | 800 | Historical text, dates, resolution, feedback and AI/human provenance |
| HackFusion_Dataset_Guide.pdf | Documentation | Dataset schema, synthetic data constraints and example usage |

The sample spans 16 talukas. IDs such as C003, D002 and GRV-00145 are external dataset strings; SARA's complaints.id and categories.id are integer operational IDs. Do not mistake these ID namespaces.

### Dataset column dictionary

**Category master:** category_id, category, subcategory, responsible_department_id, responsible_department, default_assignee, sla_days, sensitive, identity_hiding, default_priority, auto_resolution_allowed, policy_note.

**Department directory:** department_id, department_name, service_scope, jurisdiction_type, jurisdiction_mapping, contact_email_demo, contact_channel, mock_webhook_id, is_real_contact, notes.

**Grievance history:** grievance_id, complaint_text, category_id, category, subcategory, department_id, broad_location_taluka, broad_location_locality, submission_date, resolution_date, status, resolution_text, citizen_feedback, priority, sla_days, sensitive, identity_hiding, resolution_actor, ai_auto_closed, data_origin.

History status values include Submitted, In Progress, Resolved and Closed. Priority values: LOW, MEDIUM, HIGH and CRITICAL. Resolution actor values: HUMAN_OFFICER, AI_SYSTEM_DEMO, NOT_RESOLVED. data_origin is SYNTHETIC_DEMO. A historical auto-closure is not proof that an action is permitted or effective. Category master flags are authoritative for safety; history flags are additional safeguards.

### Course separation of imported and operational data

sql/006_case_memory.sql creates:
- demo_departments — imported directory.
- demo_categories — imported category master.
- demo_grievances — imported historical records, linked by external IDs.
- demo_case_embeddings — one historical case embedding per grievance_id, VECTOR(1536), model, indexed_at and nonzero constraint.
- demo_rag_eligible — view selecting acceptable human-resolved historical evidence.

history_schemas.py defines strict CSV models DepartmentRecord, CategoryRecord and GrievanceRecord, with date and flag validation. history_ingest.py loads files using read_csv, load_dataset and insert_snapshot; latter expects empty demo raw tables and is called within a transaction. Treat it as a controlled snapshot import rather than running it every application startup. Resolve updates through explicit replacement/versioning logic later.

```powershell
python -m app.ai.history_ingest
python -m app.ai.history_index
```

history_index.py indexes eligible cases in batches, keeps DB reads/writes separate from network calls, and avoids inserting unnecessary duplicates. Do not embed the entire historical dataset on every request.

### Current mapping from live category codes to sample policy

| Live code | External category | External department |
|---|---|---|
| pothole | C001 | D001 |
| water_leakage | C003 | D002 |
| drainage | C008 | D003 |
| streetlight | C009 | D005 |

This is a deliberate, limited bridge in the course SQL view duplicate_category_policy. low_water_pressure and garbage are not mapped because the relevant illustrative categories are not necessarily exact lexical/semantic equivalents. Unknown mappings should lead to unavailable automated analysis or review, not a fabricated match. In full SARA, establish a canonical catalog adapter based on the final official data rather than maintaining ad hoc mappings.

### Snapshot statistics useful for development

| Statistic | Illustrative sample |
|---|---:|
| Total history | 800 |
| Completed Resolved/Closed | 496 (202 Resolved, 294 Closed) |
| Active Submitted/In Progress | 304 (84 Submitted, 220 In Progress) |
| Completed human-resolved | 403 |
| Completed AI demo closures | 93 |
| Restricted history rows (sensitive or identity hiding) | 127 |
| Eligible historical resolution examples under course RAG filter | 342 |
| Eligible resolutions exceeding their own recorded SLA | 210 / 342 |
| All completed exceeding recorded SLA (unfiltered; not the risk baseline) | 324 / 496 |

The eligible count and statistics apply to the original illustrative snapshot and filter used in lessons, not a new dataset or real-world forecast. The latest eligible resolution date in that snapshot was 2026-11-09. There were no eligible active-history pairs with the same category, locality and taluka within three calendar days in the examined sample. Use controlled synthetic live complaints for duplicate demonstrations; do not relax safeguards just to manufacture a match.

---

## 9. Case Memory Agent — RAG (AI-6)

Retrieval-Augmented Generation combines historical evidence retrieval with LLM generation. The LLM's internal knowledge is not the authoritative case database; retrieved records provide examples, references and limitations.

### Eligibility policy

demo_rag_eligible includes history only when:
- Status is Resolved or Closed and a valid resolution date and nonblank resolution_text exist.
- resolution_actor is HUMAN_OFFICER and ai_auto_closed is false.
- Both record-level and category-master sensitive and identity_hiding flags are false.
- Origin is synthetic sample data.

This conservative practice filter is not a full organization-wide policy engine. Historical evidence should be anonymized and approved before a live deployment.

### Retrieval and generation

1. get_category_policy(db, category_id) retrieves the authoritative sample flags; unknown category raises a validation error.
2. If restricted, the agent stops and requests human review before external embedding or generation.
3. Embed incoming text (or reuse an already generated current matching embedding in the future orchestration).
4. retrieve_cases(db, query_embedding, category_id, top_k=5, min_similarity=0.45) queries same-category eligible history with cosine similarity.
5. Construct bounded case context: grievance IDs, text/resolution excerpts, feedback, status, similarity. Treat all retrieved content as untrusted data.
6. The LLM generates structured recommendation steps with source references using CASE_MEMORY_PROMPT.
7. Validate every source_id against actually retrieved cases and every nonempty evidence_quote as a verbatim substring of the stored resolution_text.
8. Return advisory recommendation with references, or abstain if evidence is insufficient. No automatic action is performed.

Modules and interfaces:
- case_retriever.py: CategoryPolicy, RetrievedCase, get_category_policy, retrieve_cases.
- case_memory.py: CaseMemoryRequest(text, category_id, language), RecommendationStep(action, source_id, evidence_quote), RecommendationDraft(steps), CaseMemoryResult(status, message, requires_human_review, steps, retrieved_cases).
- Result statuses: recommendation, insufficient_evidence, human_review_required.
- build_context, validate_references, generate_recommendation and run_case_memory. Recommendation steps are limited and actions bounded in size. requires_human_review remains true.
- run_case_memory uses separate database sessions around remote calls. For orchestration, prefer reuse of stored live embeddings with the lower-level policy/retrieval/generation helpers instead of embedding twice.

```powershell
python -m app.ai.case_memory_demo C003 "भोकर परिसरात पाण्याची पाइपलाइन गळत आहे" --language marathi
```

Example source: GRV-00145 (C003, Biloli/Kuntur, submitted 2025-10-27, resolved 2025-11-01) contains a historical sample resolution note about a leakage/pressure check. This supports suggesting an inspection, not claiming the new leak has been inspected or repaired. Citizen feedback may be missing or negative even for resolved statuses.

---

## 10. Intelligent Duplicate Detection and Incident Grouping (AI-7)

### Purpose

Many citizen reports can describe the same physical problem. Link them to a common root incident to coordinate work, while keeping each complaint's ID, status, SLA, audit log and notification history independent. Semantic similarity alone is insufficient; a water leak in a different taluka is a different possible incident.

### Candidate eligibility and mathematical score

The course first applies hard gates:
- Incoming and candidate are active Pending, Assigned or In Progress (Reopened excluded in the duplicate policy baseline).
- Category is mapped, nonrestricted and identical; department matches.
- Normalized taluka and locality both match; if both pincodes are present they must match.
- Anchor must precede incoming by time (ID tiebreaker); within 72 hours.
- Current valid model/source hash embeddings exist.
- Anchor must be ungrouped or root of its incident; do not use arbitrary non-root members to create transitive merges.
- Incoming is not already linked to an incident.

Then calculate:
```text
S = cosine_similarity(incoming_embedding, anchor_embedding)
h = absolute elapsed time between submissions in hours
T_duplicate = max(0, 1 - h / 72)
duplicate_score = 0.8 * max(0, S) + 0.2 * T_duplicate

Minimum semantic similarity = 0.80
Minimum composite duplicate score = 0.75
```

Both thresholds and hard gates must pass. These are practice heuristics, not experimentally calibrated probabilities. The duplicate temporal factor is unrelated to the SLA time consumed factor in Section 11.

### Database structures

sql/007_incidents.sql:
- incidents: id PK, root_complaint_id UNIQUE FK, created_by, created_at.
- incident_members: complaint_id PK/FK, incident_id FK, added_by, added_at. One membership per complaint; root membership is also persisted.
- duplicate_proposals: id, incoming_id, anchor_id, semantic_similarity, hours_apart, duplicate_score, status pending/approved/rejected, proposed_at, reviewed_at/by, review_note, incident_id; unique incoming/anchor pair and status constraints.
- duplicate_category_policy: mapping of practice categories to authoritative sample flags.
- duplicate_eligible: view joining operational complaints, mapping and valid embedding metadata, exposing canonical location keys and timestamps.

### Code and workflow

duplicate_scoring.py contains WINDOW_HOURS, MIN_SEMANTIC_SIMILARITY, MIN_DUPLICATE_SCORE and calculate_duplicate_score, returning DuplicateScore. incident_service.py contains:
- has_current_embedding, get_membership and find_candidates(db, incoming_id).
- create_proposals(db, incoming_id, top_k=5): insert pending proposals idempotently and do not reopen decisions.
- review_proposal(db, proposal_id, reviewer_id, decision, note): lock proposal and involved complaints, revalidate candidate and current membership, approve/reject. Existing root incident can gain an eligible member; avoid accidental incident-to-incident merges. add_member handles membership insertion.
- IncidentError conveys meaningful business conflicts.

Caller controls commit/rollback. routers/duplicates.py requires admin. The system must not auto-approve or delete reports. An authorized human confirms grouping.

### Observed debugging case

The user had complaint IDs 13, 14, 15:
- #13 and #14: Bhokar Town, Bhokar; same category/department, but actual similarity only 0.1733.
- #13 and #15: similarity 0.8070, but #15 is Kuntur, Biloli; rejected by location gate.
- #14 and #15: similarity 0.1122.

A new compatible report #16 yielded:
```json
[
  {
    "id": 1,
    "incoming_id": 16,
    "anchor_id": 13,
    "semantic_similarity": 0.9321273427290246,
    "hours_apart": 0.37383254222222223,
    "duplicate_score": 0.9446634504548247,
    "status": "pending"
  }
]
```

This is user-reported successful proposal generation, not confirmation that an incident was approved or multilingual cross-language retrieval is reliable. Investigate unexpectedly low Marathi/English similarity by checking stored original text, encoding, embedding model, current hashes and canonical inputs. Use labeled evaluation cases before tuning thresholds. Never mix vectors from different embedding models or text representations without rebuilding the index.

---

## 11. Predictive SLA Intelligence (AI-8)

### 11.1 Meaning and formula

A service-level agreement (SLA) defines the expected time for action/resolution. The existing backend calculates deadline from policy upon creation. Predictive intelligence estimates which active cases warrant earlier attention, not merely which cases are overdue.

The original SARA master blueprint defines:

```text
R = 0.4T + 0.3D + 0.2H + 0.1B

T = normalized fraction of SLA time consumed
D = historical department-delay indicator
H = historical category-delay indicator
B = current department backlog indicator
```

All factors are normalized into [0,1]. Weights sum to 1. Recurrence is a separate advisory measurement; do not redefine H as recurrence or B as the number of duplicate reports.

Course implementation:
```text
T = clamp((now - created_at) / (sla_deadline - created_at), 0, 1)
D = (historical_department_breaches + 1) / (historical_department_total + 2)
H = (historical_category_breaches + 1) / (historical_category_total + 2)
B = clamp(active_work_units / reference_capacity, 0, 1)
```

D and H use Laplace smoothing to avoid unstable extremes with very small samples. With no historical observations, the smoothed result is 0.5, accompanied by an evidence warning; it is not an observed 50% breach rate. Warn on small sample counts (under 10 in lesson). Capacity is demo configuration, not measured real staff throughput; missing capacity uses a neutral 0.5 with warning.

Work units count each confirmed incident once within a department and each ungrouped active complaint once. Retain raw active report counts separately. A popular issue should not artificially inflate operational workload merely because multiple citizens report it.

Example:
```text
T = 0.75
D = (32 + 1)/(46 + 2) = 0.6875
H = (11 + 1)/(17 + 2) = 0.6315789
B = 0.35

R = 0.3000 + 0.20625 + 0.1263158 + 0.035
  = 0.6675658  (approximately 0.668)
```

This is a composite heuristic score, not a validated 66.8% probability of breach. A real predictive model needs labeled outcomes, time-respecting evaluation, calibration and bias analysis.

### 11.2 Risk levels and intervention

Illustrative thresholds: normal below 0.60, watch at 0.60 or above, high at 0.75 or above. Additional deterministic review reasons include near deadline (T >= 0.8), critical urgency (5) and reached/passed deadline. Actual overdue is now > sla_deadline; at exactly the deadline, the deadline has been reached but duration is not yet strictly past it. Preserve exact implementation semantics when writing tests. Recommendations explain factors and require authorized review, rather than modifying complaints automatically.

### 11.3 SQL objects

sql/008_sla_intelligence.sql:
- sla_department_capacity: department_id FK PK, max_active_work_units > 0; practice seed 10 per department, explicitly illustrative.
- sla_history_outcomes: eligible historical resolution days, recorded sla_days, breached boolean (resolution_days > sla_days). Filters use human-resolved nonrestricted examples.
- sla_department_workload: counts active_reports and active_work_units per department, using incident membership; includes Reopened for active workload.
- sla_risk_eligible: active operational complaints with valid deadline, mapped nonrestricted category/policy, sample category and department identifiers.
- sla_risk_alerts: complaint_id + sla_deadline composite PK, risk_score, JSONB alert_details, active, first_seen_at, last_evaluated_at. Latest snapshot per complaint/deadline, not a complete audit event history.

When department reassignment is introduced, ensure live category mapping and the actual assigned department agree, or adapt the department mapping explicitly. Historical SLA counts use the same sample's own sla_days, not the live SLA. Restrict source dates to those available before evaluation date, using IST cutoff, to avoid future-data leakage. Live workload snapshots cannot reconstruct historical workload from the CSV alone.

### 11.4 Python modules and endpoints

sla_scoring.py:
- RiskFactors(T,D,H,B), RiskMetrics with factor contributions, score, level, elapsed/remaining hours, overdue, sample counts, warnings, alert reasons, recommendation, requires_review.
- clamp, smoothed_breach_rate, calculate_backlog, require_aware_datetime, calculate_sla_risk.
- Reject invalid counts, ranges, timestamps and zero/negative SLA duration; keep pure functions testable.

sla_service.py:
- RiskAssessment includes complaint, department, sample category, status, urgency, timestamps, workload/capacity and risk metrics.
- assess_risks(db, complaint_id=None, now=None) computes per-case scores from database aggregates, ranking for supervisory attention.
- find_recurrences(db, complaint_id, window_days=180, min_similarity=0.70, top_k=5): checks eligible current embedding/hash, finds similar previously resolved cases in same category, taluka and locality within the preceding 180 days, based on dates. Returns RecurrenceResult with status and historical references, not proof of a reopened incident.
- run_sla_scan(db, now=None): evaluates all eligible live cases; serializes refresh of alerts, deactivates outdated ones, upserts alerts by complaint/deadline, avoids duplicate alert rows. Does not commit itself, change live deadlines or send real notifications.

routers/sla.py exposes admin-only risks, single risk with recurrence, scan and alerts routes. sla_worker.py runs a scan once or periodically in a separate process:

```powershell
python -m app.ai.sla_worker
python -m app.ai.sla_worker --interval 60
```

Inspect arguments locally. An overdue complaint can be alerted by the SLA worker without repeating LLM calls. This worker should not replace authentication or the existing audited backend escalation rules. Active alerts are not the same as actually notifying a supervisor.

### 11.5 Evaluation required

- Historical risk sample is synthetic and excludes sensitive/AI-closed cases. Report selection bias and sample counts.
- Evaluate with held-out later dates rather than random leakage-prone snapshots.
- Measure missed breaches (recall), false alerts (precision), calibration if converting score to probability, lead time and workload by department/category.
- Calibrate weights/thresholds against data and review with operational owners. The current formula is intentionally explainable, not trained ML.
- Treat urgency and holistic priority separately: full SARA should incorporate severity, urgency and affected population, not just duplicate count. Priority is different from SLA risk. Need explicit policy and reviewed scoring; don't conflate the two.

---

## 12. Langfuse observability

Langfuse is a platform for observing LLM and agent workflows, not another model or autonomous agent framework. A trace is one workflow execution, a span is an operation, a generation is an LLM call, and a session groups related traces. It can record execution duration, token usage and estimated cost where supported, operation outcomes, errors, tool calls and evaluations.

Current practice tutorial: app/ai/tracing_demo.py simulates a root sara-complaint-workflow observation and child policy_check, duplicate_detection and sla_intelligence observations using @observe(). load_dotenv, get_client and flush are used; the simulated script can run without OpenAI or database access. Installation and API credentials are separate from OpenAI credentials.

```powershell
python -m pip install langfuse
python -m app.ai.tracing_demo
```

The intended AI-9+ trace:
```text
complaint workflow (correlation / run ID)
├── policy-and-safety
├── embedding-read-or-generate
├── case-memory
│   ├── retrieve-approved-context
│   └── generate-grounded-recommendation
├── duplicate-detection
├── sla-intelligence
├── validate-permitted-actions
└── transactional-backend-actions
    └── enqueue-mock-notification
```

Use current SDK get_client, @observe and/or start_as_current_observation; avoid obsolete trace()/span() API examples. Check installed SDK version and official docs when implementing. Langfuse integration with the OpenAI SDK can collect raw inputs/outputs, so use it only on authorized synthetic data or with verified sanitization. Prefer manual safe metadata for actual citizen data. Disable decorator input/output capture where appropriate; that alone does not sanitize nested model integration, exception messages or third-party telemetry. Flush before a short-lived script exits; manage client shutdown through application lifecycle.

Useful safe fields: agent name, internal nonidentifying run correlation, elapsed time, success/failure category, score, counts of retrieved candidates, policy reason code, model name and token usage. Do not log raw complaint text, identities, exact private locations, credentials, JWTs, hidden reasoning, raw tool payloads or unrestricted historical content. A shared demo trace should contain only sanitized synthetic information and be reviewed before sharing.

PostgreSQL audit logs remain the durable business accountability record of who changed what and when. Langfuse is diagnostic monitoring; it complements rather than replaces audit logs. Real trace instrumentation remains planned/needs verification.

## 13. Remaining development — prioritized roadmap

This section defines recommended next steps, not existing implementation. Preserve current service contracts and migrate incrementally rather than rewriting the learning project. The exact sequence after AI-9 may change.

### Phase A — AI-9: Multi-Agent Orchestration (highest priority)

**Objective:** Connect the citizen-confirmed operational complaint to the specialized analyses and controlled backend actions automatically.

Proposed design:
1. Authenticate and validate citizen submission via existing service. Return independent complaint ID promptly.
2. In the same transactional registration boundary, insert a durable orchestration job (recommended future table agent_runs or equivalent). A job should reference complaint ID, canonical source version/hash or revision, a run/correlation ID, status, attempt count, and timestamps. Use a unique idempotency key for the intended version/workflow.
3. Worker claims a committed job with locking/lease, validates policy and authorization using server data, and checks whether text can be sent to an external service. Missing mapping, uncertain safety classification, restricted category or uncleared PII should lead to human review or restricted handling, not an external AI call.
4. Generate/reuse matching embedding only for safe eligible data. Do not hold SQL transactions or pooled connections while waiting for external network calls.
5. Run independent Case Memory, Duplicate and SLA analysis concurrently using asyncio. Existing SQLAlchemy access is synchronous: use asyncio.to_thread only with independent sessions created inside each thread/task, or deliberately migrate to async SQLAlchemy with fully compatible driver and sessions. Never share a Session across concurrently running tasks. Risk assessment can run without embeddings; recurrence does need them.
6. Collect typed results, errors and skip reasons. RAG may reuse the live embedding for retrieval if text canonicalization is compatible; ensure the same embedding model and dimensions. If a source hash/version no longer matches, re-evaluate rather than reuse stale decisions.
7. Let the deterministic action layer validate current state, permissions and proposal eligibility, then persist controlled results atomically. Parallel analysis functions should be read-only wherever possible; create_proposals and other consequential operations belong in a validated write stage, not uncontrolled worker threads.
8. Record business audit events and a notification outbox row if applicable. Mock notification delivery runs independently and is retryable.
9. Expose authorized job status/results to officer/admin UI. Citizen sees only their own case state, not other citizens' matched records or sensitive analysis.
10. On transient failure, retry with bounded exponential backoff, jitter and a maximum attempt count. Permanent policy/validation failure becomes needs_review or failed with a safe reason. A failed AI analysis must not erase the original complaint.

Suggested typed shared workflow state: complaint_id, source_hash/revision, policy_decision, embedding readiness, case_memory_result, duplicate_candidates, sla_assessment, recurrence_result, permitted_actions, agent_outcomes, human_review flag, trace/run correlation and safe error codes.

Suggested durable states: queued, running, completed, needs_review, retry_pending, failed (select exact names during implementation). Distinguish job lifecycle from complaint status. A successful job means analyses ran, not that the physical grievance is resolved.

Idempotency and concurrency:
- API-level creation should support a citizen-scoped submission key to prevent duplicate registration from retried requests. Distinguish accidental retry from a genuine second citizen report.
- Use one active job/version or explicit rerun semantics.
- Prevent duplicate alert/proposal/outbox creation with unique keys and conflict-safe writes.
- Revalidate state before each consequential write and record actor/authorization.
- Use bounded concurrency and model timeouts. asyncio.wait_for does not terminate an already-running synchronous worker thread; avoid racing duplicated side effects after timeout.
- Keep long-running jobs out of the web request; FastAPI BackgroundTasks are convenient but are not durable across process crashes. Start with a simple PostgreSQL-backed worker and adopt Redis/Celery/RQ only if needed.
- Unit test workflow with fake clients and agent adapters; integration-test duplicate runs, partial failures, stale data and transaction rollback.

### Phase B — Central safety and policy engine

Existing RAG/duplicate/risk filters protect their individual functions, but a complete common policy layer is essential.

- Import/adapt the authoritative final category master and department directory into versioned operational catalog.
- Use sensitivity, identity_hiding, auto_resolution_allowed and policy_note in deterministic backend rules. Department jurisdiction must also be validated.
- Add case-level privacy classification/clearance and explicit human-review workflow. Do not treat an LLM-proposed category or confidence as permission.
- Sensitive/identity-hidden/uncertain cases go to a restricted queue with least-privilege routing and redacted officer views; fail safely when policy is missing.
- Do not automatically reject complaints or determine legal liability. No automated closure of sensitive cases; prefer human authorization for all actual resolution and closure.
- Prevent raw confidential text/identifiers from reaching external models, embeddings, telemetry or general case search; evaluate redaction and consent requirements.
- Ensure status transitions, duplicate review, assistant tools, exports, traces and notifications all consult the same policy and access checks.
- Add audit events for policy decisions with reason codes and version (not private reasoning or full prompts).

### Phase C — Unified conversational intake and voice

The current assistant and extraction are separate. Build one citizen-facing experience with explicit modes/intents: report issue, track a complaint, list cases, ask catalog questions, dispute resolution. Use persistent conversation/draft IDs owned by the authenticated citizen.

Proposed workflow:
- Input voice/text in Marathi, Hindi, English; provider languages may use codes translated at adapter boundaries.
- Transcribe voice into text; show transcription for correction. Browser records audio only with consent. Limit size/duration and avoid unnecessary raw-audio retention.
- Reuse extract_complaint; merge prior validated draft with new answers rather than forgetting previous turns.
- Ask specific missing-field questions in citizen language; do not fill unspecified location from guesses.
- Generate editable preview; require explicit confirmation of current revision. Allow cancellation.
- Confirm endpoint validates draft ownership/revision, readiness, policy, and idempotency before calling the existing complaint-creation service.
- After successful commit, return real complaint ID and enqueue eligible agent work.
- Keep status lookup and FAQs read-only. Any dispute/write intent requires an authorized, explicit confirmation path.

Potential new entities: conversations, conversation_messages (retention/redaction policy), complaint_drafts, draft revisions and confirmed submission keys. Exact routes/schema are design choices not existing contracts.

### Phase D — Controlled Action Agent and notification delivery

Deterministic backend tool layer implements typed, allowlisted operations:
- Assign eligible complaint to supported department/officer queue (existing category-based routing is a foundation).
- Store Case Memory recommendation for human use with references, model/version and provenance.
- Generate pending incident proposals; only approved reviewers may link members.
- Persist risk alerts and propose supervisor intervention; do not falsify escalated_at or automatically change resolution state.
- Enqueue simulated department work-order webhook and citizen status updates.
- Implement resolution confirmation/dispute workflow explicitly, reusing authorized reopening, including status and audit event.
- Record actor AI_SYSTEM for automated committed actions, plus run identifier, version, reason, timestamp and result. Human approvals use actual human actor identity. If existing audit schema cannot express AI_SYSTEM, design a migration or linked agent event log. Store concise decision rationale/evidence, not hidden chain-of-thought.
- Mock webhook and outbox payloads must target local controlled endpoints; organizer emails and webhook IDs are placeholders.

Suggested future tables: agent_runs, agent_events, case_recommendations, notifications/outbox, webhook_attempts, assignments (if separate history required), disputes, restricted-case policy records. Define constraints/FKs, retention, replay behavior, status transition rules and uniqueness before adding them. Existing incidents, complaint records and sla_risk_alerts should be reused, not recreated under competing names.

### Phase E — Real observability, operational reporting and evaluation

- Instrument root workflow and child observations in Langfuse; propagate a correlation ID through async execution.
- Capture safe latency, token usage, estimated cost, error classes, decision outputs and evidence counts; enforce strict redaction.
- Build departmental queue and status report endpoints, SLA alert counts, incident summaries, audit access and trend aggregates.
- Use separate labeled evaluation datasets for extraction field accuracy, multilingual retrieval quality, duplicate precision/recall, human approval outcomes, RAG groundedness/refusal, policy bypass resistance and SLA prediction evaluation.
- Test system under concurrent submissions and provider outages.
- A public demo trace (if required by final rules) must be from synthetic, reviewed data only.

### Phase F — Citizen, officer and supervisor frontend

Use proposed Next.js + TypeScript, Tailwind CSS and shadcn/ui unless the team chooses a different frontend stack. Use FastAPI OpenAPI as authoritative contract; optional generated client types. Add explicit CORS origins, safe auth token handling and API error mapping.

Citizen features:
- Single multilingual chat interface, text/voice, progress/error states and easy correction.
- Intake preview and explicit confirm button; independent grievance ID.
- Track own complaints, official status timeline and notifications.
- Resolve confirmation/dispute and reopening with user consent.
- Accessible keyboard use, language support, readable labels and text fallback.

Officer console:
- Department queue with allowed filters and sorting.
- Complaint detail, AI-assisted summary and provenance, historical evidence with sources, policy reasons, status transition form and resolution notes.
- Duplicate proposal review; incident view linking members without collapsing their rights.
- Restricted review screen only for authorized clearance.
- At-risk SLA queue with T/D/H/B breakdown, remaining time and reason codes.

Supervisor/admin:
- Department workload (reports vs incident-level work units), alerts, escalation controls and performance aggregates.
- Audit history, agent run status, failed/retry jobs and Langfuse links with proper access.
- Account/catalog/role management if in scope.

Clearly label recommendations, AI summaries, similarity/risk scores and limitations rather than presenting them as verified facts. Confidence values must have a defined meaning, not invented precision.

### Phase G — Deployment and full SARA adaptation

- Separate full SARA source repository if hackathon rules require a fresh build.
- Use environment templates without secrets, real dependency lockfile, repeatable migrations and seed import, Docker Compose for PostgreSQL+pgvector, FastAPI, worker and frontend.
- Verify clean installation on a second laptop; no hidden dependence on one Windows psql environment.
- Use TLS, least-privilege DB/auth permissions, safe secret storage, backup/restore and logging redaction before real deployment.
- Support bounded API costs and external-service failures. A synthetic demo replay may be a labeled fallback, not misrepresented as a live LLM result.
- Optional GIS hotspot map, n8n webhook integration, image evidence review and test-inbox email only after core workflows pass. Do not integrate real government systems or send actual messages without authorized access and verified requirements.
- Replace sample CSVs with the final dataset through a validated adapter. Recheck category flags, mapping, identifiers, SLA units, jurisdiction, row semantics and provenance. Rebuild indexes and recalibrate scoring as required.

---

## 14. Testing and reliability

### Test setup

Run from project root:
```powershell
python -m pytest -v
python -m pytest tests/test_api.py -v
python -m pytest tests/test_sla_scoring.py -v
```

pytest.ini should contain:
```ini
[pytest]
testpaths = tests
```

This prevents an old test_results.txt with UTF-16 PowerShell encoding from being collected as a doctest/other unintended input. Keep actual tests under tests/.

The course test_env fixture in tests/test_api.py creates an outer transaction on a connection and uses a dependency-overridden session with join_transaction_mode="create_savepoint". Each test rolls back the enclosing transaction. It returns (TestClient, connection). Test staff fixtures include test_admin, test_water and test_electrical; passwords remain in the test setup, not this context file. register_citizen(client, username), login(client, username) and submit_complaint(client, headers) are course helpers. Use separate sara_test database. Seed test records within the fixture, not through production session factories. Never call an external paid API in unit tests; use Mock/SimpleNamespace or explicit test doubles and sample vectors. If a fixture fails to rollback, check query/connection scope before wiping or reseeding.

### Test inventory and acceptance criteria

| Area | Expected test coverage |
|---|---|
| Backend | Authentication, privilege escalation rejected, auto-routing, citizen ownership and officer department scoping, valid/invalid transitions, required resolution note, SLA overdue escalation |
| Summarization | Correct response, empty input, incomplete and empty model output |
| Extraction | Missing/invalid category, urgency, pincode, complete preview, refusal, incomplete response, multilingual structure |
| Tools | Allowlist, argument validation, owner scoping, bounded call loop, invalid tool responses |
| Embeddings | Dimensions, nonfinite/zero vectors, empty inputs, cosine math, batching and SDK response handling |
| Vector store | Model/hash validation, stale detection, idempotent indexing, owner-scoped retrieval, database type checks |
| Dataset and RAG | CSV schema/relationships, restricted history exclusion, grounded source references, fabricated ID/quote rejection, insufficient evidence, model refusal |
| Duplicates | Hard gates (location/time/category), similarity/score thresholds, stale hash, pending proposals, admin review, conflict prevention, independent complaint identity and deadlines |
| SLA scoring | Smoothed rates, backlog bounds, invalid timestamps/counts, low evidence, deadline/critical urgency overrides and contribution math |
| SLA integration | Grouped workload, history filtering, recurrence matches, persistent idempotent alerts, complaint state unchanged |
| Orchestration (future) | Policy deny before remote call, independent session ownership, failure/partial results, retry and idempotency, stale jobs, concurrent requests, rollback, outbox deduplication |
| UI (future) | End-to-end intake/confirm, status tracking, sensitive-case authorization, review and dispute |

Do not rely on predicted cumulative test counts from course lessons; local test names and counts may vary. Run and record actual results. The last user-reported all-green state was after semantic search/pgvector; newer provided tests require verification.

### Known debugging history

| Symptom | Likely cause / prior resolution |
|---|---|
| ModuleNotFoundError after moving files | Use app.* absolute imports, package __init__.py, launch from root |
| Cannot import COMPLAINT_SUMMARY_PROMPT | Keep prompts from earlier lessons when adding new constants; align imports |
| UnicodeDecodeError on test_results.txt | Restrict Pytest collection to tests/; save text UTF-8 |
| Expected HTTP 201, got 409 on submission | Inspect response detail and database constraints/catalog; optional pincode should agree with ORM/schema |
| Pydantic strict urgency expected int, got '4' str | PostgreSQL urgency previously varchar; migrate to integer and align Mapped[int] and schema |
| ORM-to-Pydantic Mapped[str] warning | Correct ORM 2.x annotations and instance-vs-class usage; inspect actual relationship type |
| Department vs str filter mismatch | Separate the ORM Department relationship from API department display string or ID |
| UndefinedColumn complaint_embeddings.embedding_model | Apply correct SQL migration; create_all will not update existing tables |
| ADD COLUMN ... NOT NULL fails due existing rows | Add nullable/backfill verified compatible rows before enforcing NOT NULL; discard/reindex incompatible vectors explicitly after backup |
| pgvector dimension mismatch | Actual column, model and returned dimension must match; old 3-D test data is incompatible with 1536-D index |
| WIN1252 cannot represent Marathi UTF-8 | Set UTF-8 client/terminal encoding; inspect stored text |
| Semantic search returns no records | Verify complaint owner ID, indexed rows and current model/hash, similarity threshold and actual filters |
| Duplicate endpoint returns [] | May be correct: verify policy mapping/status, vector, prior timestamp, same category/department/location and thresholds; do not force a match |
| Forgot admin account | Query username/role using authorized local DB access; password hashes cannot be reversed. Reset password with existing security hashing function and scoped update; avoid plaintext or disclosure |

---

## 15. Non-negotiable development invariants

1. Every citizen retains an independent grievance ID even when reports share an incident. Do not delete/overwrite individuals for deduplication.
2. Authenticated backend identity and authorization determine visibility and permitted actions. Never trust model-generated identities, roles, raw SQL or client-provided privileges.
3. Do not automatically reject grievances. Never automatically close sensitive grievances. Physical resolution requires human-accountable verification.
4. Citizen must explicitly confirm the current intake draft before registration; a model may not silently act on natural-language intent.
5. Category-master policy flags and actual jurisdiction are authoritative; uncertain/unmapped cases need review. Do not hardcode arbitrary sensitive keyword rules as the only safeguard.
6. Use urgency 1 (least) to 5 (critical), and full language identifiers english/marathi/hindi/mixed/unknown.
7. Preserve PostgreSQL transaction consistency, FK integrity, original deadlines and distinct report statuses; audit consequential activity.
8. Only compare compatible vectors from the same model/dimensions and valid current source representation. Do not re-embed unchanged cases.
9. Keep RAG recommendations grounded in authorized source records and validate source citations. Similarity and historical precedent are not proofs of fact.
10. Keep formula R = 0.4T + 0.3D + 0.2H + 0.1B as documented unless calibrated update is explicitly versioned. Recurrence and holistic priority are distinct. Risk and duplicate scores are heuristics, not probabilities.
11. Treat model calls and retrieved text as untrusted output/data. Validate typed contracts; use clear failure/abstention paths and bounded tools/retries.
12. Do not send real private data or contact placeholder addresses. Keep credentials, tokens, PII and hidden reasoning out of traces, logs, repository and shared artifacts.
13. Never hold a database session across concurrent threads or network calls unnecessarily. Commit/rollback at designated transaction boundary.
14. Maintain independent test database and mock model calls. Apply and test migrations in both DB schemas.
15. Preserve existing working functions and user changes. Verify with actual code before proposing changes, avoid creating a duplicate implementation of an existing module.

---

## 16. Hackathon execution plan (full SARA)

Three members, 36-hour event. Suggested workstreams (team can adjust):
- Backend/infrastructure (Ishaan's likely focus): catalog, PostgreSQL/pgvector, protected REST APIs, data ingestion, service policies, status transitions, audit, mock integrations and deployment.
- AI/orchestration: multilingual extraction/voice adapters, Case Memory, duplicate and risk analysis adapters, orchestration, Langfuse and evaluation.
- Frontend/UX: citizen chat, preview/confirmation, tracking, officer and supervisor consoles, accessibility and demo integration.

Agree on endpoint contracts, database naming, typed models, mock data and shared interface boundaries first. Use feature branches, small commits and integration checkpoints. Do not duplicate authentication or persistence in each agent. Confirm organizers' pre-written-code and data rules before bringing any practice implementation into the real project.

Suggested schedule (adapt to official timetable):
| Hours | Target checkpoint |
|---|---|
| 0–6 | Repo, environments, final dataset/schema, core API contract, policy and trace setup |
| 6–12 | Working citizen text intake → preview → confirm → authenticated save; catalog and officer queue |
| 12–18 | RAG + duplicate proposal/review + SLA factors wired through a basic orchestrator; sensitive review path |
| 18–24 | Controlled mock actions, notifications, citizen tracking/dispute, frontend and real sanitized tracing |
| 24–30 | Integration, multilingual/unseen complaints, security/retry checks, demo seed, clean deployment |
| 30–36 | Freeze scope; rehearse three scenarios, capture backup video, fix high-priority bugs, final documentation/submission |

Three end-to-end scenarios to prove:
1. Routine case: Marathi/Hindi/English text or voice → follow-up → preview/confirm → ID, assigned department, SLA, grounded historical recommendation, officer queue.
2. Sensitive case: authorized privacy handling, restricted review, no automatic close/reject; prove ordinary users cannot access protected details.
3. Duplicate + escalation: compatible multiple reports form a human-approved incident, retain per-citizen IDs, show incident-aware workload, risk-factor breakdown and supervisor alert.

Demonstrate actual traces and audit events for these workflows. Do not claim the system is production-ready, a real municipal integration or an accurate trained predictor unless verified. Prioritize a working and responsible demonstration over additional frameworks or bonus features.

---

## 17. Developer handoff: start here on the next session

When continuing development with this document:

1. Ask for or inspect the actual SARA repository, especially main.py, app/database.py, app/models.py, app/services.py, app/security.py, schemas, routers, app/ai and sql/. Do not generate a second competing backend.
2. Check the Git status/branch, active environment, requirements and database target. Do not read or print real .env secrets.
3. Compare operational and test schema with the course objects; check applied migrations, especially 006–008.
4. Run Pytest and record actual results. Verify Swagger routes. Check whether tracing_demo and AI-8 code exist and whether #16 duplicate proposal was reviewed.
5. Complete AI-8 validation if still pending. Confirm the sample history import and 1536-dimensional eligible embeddings.
6. Build **AI-9 Multi-Agent Orchestration** next, beginning with a typed interface and safe, durable workflow. Do not bypass citizen confirmation or policy through tool calling. Reuse existing vector store, retrieval and scoring functions.
7. Keep a changelog of new SQL migrations, renamed files, contracts, test outcomes, decisions and limitations. Update this reference as development progresses.

Suggested future-context prompt:

> This Markdown document is the current SARA development context. Follow the existing FastAPI/Pydantic/PostgreSQL/SQLAlchemy/pgvector/OpenAI architecture and user modifications. Inspect the actual files before editing; treat planned features as not implemented until verified. Continue from the latest passing milestone, maintain independent citizen records and strict policy/RBAC, preserve language and urgency conventions, and add deterministic tests for all new behavior. Use only synthetic data for development and keep secrets/PII out of logs.

---

## 18. Learning and reference resources

These are documentation starting points rather than a claim that a particular package version is current. Check the relevant official docs for the installed version when writing code.

| Topic | Resource |
|---|---|
| Python | https://docs.python.org/3/tutorial/ |
| FastAPI | https://fastapi.tiangolo.com/tutorial/ |
| Pydantic | https://docs.pydantic.dev/latest/ |
| PostgreSQL | https://www.postgresql.org/docs/current/tutorial.html |
| SQLAlchemy ORM | https://docs.sqlalchemy.org/en/20/tutorial/ |
| psycopg | https://www.psycopg.org/psycopg3/docs/ |
| pgvector | https://github.com/pgvector/pgvector |
| NumPy | https://numpy.org/learn/ |
| OpenAI API | https://platform.openai.com/docs/ |
| Pytest | https://docs.pytest.org/ |
| asyncio | https://docs.python.org/3/library/asyncio.html |
| Langfuse | https://langfuse.com/docs |
| Next.js | https://nextjs.org/docs |
| TypeScript | https://www.typescriptlang.org/docs/ |
| Tailwind CSS | https://tailwindcss.com/docs |
| Docker Compose | https://docs.docker.com/compose/ |
| HackFusion problem statement | https://hackfusion.in/problem-statement |

### Primary project sources used

- SARA.pdf — SARA master blueprint, especially six core capabilities, exact risk formula, planned technology stack, responsibility principles, product interfaces and roadmap.
- Team Unmuted — HackFusion 4 roadmap.pdf — original hackathon scope, proposed stack, practice build and demonstration plan. Some time-saving proposals are superseded by the stronger SARA practice implementation.
- HackFusion_Dataset_Guide.pdf and the three illustrative CSV files listed in Section 8; dataset counts were checked against the supplied CSVs. Detailed course filter statistics derive from the earlier lesson's sample analysis.
- SARA backend course Lessons 1–6, SARA Agentic AI course Lessons 1–8 and subsequent conversation about citizen complaint submission and Langfuse.
- User-reported Pytest outcomes, PostgreSQL problems and duplicate proposal JSON.

The original SARA blueprint is a design proposal; this repository contains the training implementation. Final organizer requirements and the user's live source code must always be verified separately.

---

## 19. Changelog

### 2026-12-29 — Backend core (branch `feature/backend-core`)

Verified locally on PostgreSQL 16 + pgvector: **132 tests pass** (95 existing + 37 new). No paid API is called in tests.

**Database setup.** Docker is now the standard (README). docker/init.sql builds sara and sara_test from docker/schema.sql and then applies sql/008, 009 and 010. Existing volumes: `docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh`. The three migrations set `search_path = public` (schema.sql clears it), are re-runnable, and grant new tables to sara_app / sara_developer (or sara_tester in the test database). After importing history, run `python -m app.catalog_sync` in the api container. The test database's health check expects exactly 6 categories, so never run catalog_sync against sara_test; the tests sync inside a rolled-back transaction.

Verified against a replay of docker/init.sql as the limited roles: 132 tests pass as sara_tester; history import, catalog sync, orchestration and the SLA worker run as sara_app.

**Phase B — central policy engine (`app/policy.py`, `sql/008_policy_catalog.sql`)**
- `categories.external_category_id` / `departments.external_department_id` link the live catalog to official IDs. `category_policy` view = one policy row per live category; `mapped = FALSE` fails safe.
- `app/catalog_sync.py` imports all 30 official categories (code = official ID, e.g. `C003`) and 20 departments. Practice codes are unchanged.
- `evaluate_policy()` is a pure function with reason codes: UNMAPPED_CATEGORY, SENSITIVE_CATEGORY, IDENTITY_HIDING, MODEL_FLAGGED_SENSITIVE, PERSONAL_DATA_IN_TEXT, LOW_CONFIDENCE, NOT_AUTO_RESOLUTION_ELIGIBLE, ELIGIBLE_ROUTINE. Queues: ROUTINE / HUMAN_REVIEW / RESTRICTED_REVIEW. Model hints and confidence can only make a decision stricter.
- Every registration stores a decision in `complaint_policy_decisions` and writes an audit line `Policy: <QUEUE> (<REASON>)` by `SYSTEM:policy` (test_access_and_lifecycle now expects 6 audit lines instead of 5).
- `users.restricted_clearance` (default false): officers without it cannot see RESTRICTED_REVIEW complaints (404). Admins can.
- Optional `intake_confidence` and `intake_sensitive_hint` on `POST /complaints`.
- `duplicate_category_policy` view now uses the external-ID link, so duplicate detection covers all mapped official categories; the 4 practice mappings behave exactly as before.

**AI-8 — SLA intelligence (`app/ai/sla_scoring.py`, `app/ai/sla_service.py`, `sql/009_sla_intelligence.sql`)**
- Formula exactly as section 11 (R = 0.4T + 0.3D + 0.2H + 0.1B, Laplace smoothing, incident-aware work units, neutral 0.5 with warnings). The section 11.1 worked example (R ≈ 0.668) is a unit test.
- History cut-off at the evaluation date (IST) to avoid future leakage; only human-resolved, non-restricted history.
- `find_recurrences()` (same category, taluka, locality, resolved within 180 days, similarity ≥ 0.70); `run_sla_scan()` upserts/deactivates advisory alerts and never changes complaint status, deadline or escalation.
- Routes (admin): `GET /sla/risks`, `GET /sla/risks/{id}` (+ recurrence), `POST /sla/scan`, `GET /sla/alerts`. Worker: `python -m app.ai.sla_worker [--interval 60]`.

**AI-9 — orchestration + Phase D actions (`app/orchestration/`, `sql/010_orchestration.sql`)**
- `agent_runs` durable jobs, enqueued in the same transaction as registration; idempotency key per complaint version; `FOR UPDATE SKIP LOCKED` claim with lease (crash recovery); retries with backoff (30 s, 2 min, 10 min; max 3) for transient errors; stale text → `failed: STALE_SOURCE`.
- Flow: policy gate → (restricted / no-external-AI review: no embedding, no LLM) → embedding reuse-or-create → Case Memory | Duplicates | SLA | Recurrence (concurrent with `asyncio.to_thread`, one session per task; sequential mode for tests) → single write stage.
- Write stage (allowlisted): `case_recommendations`, pending `duplicate_proposals` (admin still approves), SLA alert, `notification_outbox`, `webhook_outbox`, `ai_audit_events` (actor AI_SYSTEM, model, confidence, timestamp, reasoning) plus a line in `audit_logs`.
- Holistic priority (`app/priority.py`): severity (category default_priority) + urgency + affected population (log scale), sent in the work-order payload. Affected population defaults to 1 until intake captures it.
- Restricted cases: only complaint ID + reason code leave the backend (restricted-queue notification, `restricted_case.assigned` webhook).
- Delivery (`app/orchestration/delivery.py`): notifications marked `simulated`; webhooks POSTed only to a `MOCK_WEBHOOK_URL` on localhost, otherwise `simulated`. Placeholder contacts are never called.
- Worker: `python -m app.orchestration.worker [--interval 5]`. Routes: `GET /agent-runs`, `POST /agent-runs/process` (admin, demo), `GET /complaints/{id}/analysis` (staff, scoped), `GET /review-queue`, `GET /outbox/notifications`, `GET /outbox/webhooks` (admin).

**Dispute loop**
- New status `Closed` (008 widens docker/schema.sql's complaints_status_check to allow it). `POST /complaints/{id}/confirm-resolution` (citizen, from Resolved) → Closed. `POST /complaints/{id}/reopen` (existing) now also queues a `work_order.reopened` webhook. Overdue escalation skips Closed.
- Closure always needs the citizen: the official `policy_note` requires human/customer confirmation. "Auto-resolved" in the demo means AI-routed and AI-prepared, then officer-approved and citizen-confirmed.

**Known limitations / next steps**
- Langfuse tracing not yet instrumented (planned next; `run_id` is ready as the correlation ID).
- Intake prompt still lists the 6 practice codes; update it to the official catalog (Phase C) together with voice.
- PERSONAL_DATA_IN_TEXT is conservative: complaints that include a phone number skip external AI until an officer reviews them.
- No frontend yet.

**End of development context.**
