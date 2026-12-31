# SARA · Smart Agentic Redressal Architecture

Team THE UNMUTED’s HackFusion 4 prototype handles civic grievances through a FastAPI backend, PostgreSQL with pgvector, a React [frontend](https://www.google.com/search?q=frontend%2FREADME.md) for citizens and staff, and a built-in [citizen and security demo](https://www.google.com/search?q=http%3A%2F%2F127.0.0.1%3A8000%2Fdemo). Citizens review a draft before filing. Staff can review policy decisions, related incidents and SLA alerts. Use synthetic data only.

[API docs](https://www.google.com/search?q=http%3A%2F%2F127.0.0.1%3A8000%2Fdocs) · [Frontend app](https://www.google.com/search?q=frontend%2FREADME.md) · [Live policy](https://www.google.com/search?q=EXTENSION_01.md) · [Adversarial input demo](https://www.google.com/search?q=EXTENSION_02.md) · [Field verification](https://www.google.com/search?q=EXTENSION_04.md) · [Silent citizens](https://www.google.com/search?q=EXTENSION_05.md) · [Recurring hotspots](https://www.google.com/search?q=EXTENSION_06.md) · [Frontend integration](https://www.google.com/search?q=FRONTEND_BRIEF.md) · [Agent handoff](CONTEXT.md)

**Returning developers:** If the database predates the current schema, read section 5 before starting the API. Rebuilding an image does not migrate an existing volume.

Each developer runs the API and PostgreSQL 19 with pgvector 1.0.0 in Docker. Start with an independent local database. For a live team database, complete section 2 once and section 3 on each laptop. The API stays on your own machine in both modes.

## 1. Everyone — first local run

Install Git, Python 3.10+ for the setup script and [Docker Desktop](https://www.google.com/search?q=https%3A%2F%2Fdocs.docker.com%2Fdesktop%2F) with Linux containers. Start Docker Desktop. Run commands from the repository root in PowerShell. On macOS/Linux use python3 if needed.

1. Once the setup files are pushed, clone the repository. Skip this if you already have the checkout.

~~~powershell
git clone https://github.com/Ishaan-Jog/SARA.git
cd SARA
~~~

2. Generate private credentials **once**. Skip if .env.docker exists. The script refuses to overwrite it. Keep your original .env for native Python. Docker uses a separate file.

~~~powershell
python docker/setup.py
~~~

3. Optional — enter your own OPENAI_API_KEY in .env.docker for live AI features. The API can start and the tests can run without it. Keep the embedding model and 1536 dimensions aligned with the schema. Keep .env, .env.docker and .env.shared private. Share the templates through Git. Avoid posting expanded Compose configuration or logs containing credentials.

4. Build, start and verify.

~~~powershell
docker compose --env-file .env.docker up -d --build --wait
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker run --rm tests
~~~

Open [health](https://www.google.com/search?q=http%3A%2F%2F127.0.0.1%3A8000%2Fhealth) and [Swagger UI](https://www.google.com/search?q=http%3A%2F%2F127.0.0.1%3A8000%2Fdocs). Expect running and connected. For a port conflict, change API_PORT or LOCAL_DB_PORT in .env.docker and repeat the start command. Leave the internal database port at 5432.

5. For the official catalog and policy demo, load the bundled mock history once per empty development database. This imports 800 example grievances into the demo tables and does not generate paid embeddings. It raises `ValueError: demo_departments already contains data` if run again—skip it when already loaded and go straight to `catalog_sync`.

~~~powershell
docker compose --env-file .env.docker exec api python -m app.ai.history_ingest
~~~

Then copy the 30 official categories and 20 departments into the live catalog (safe to re-run):

~~~powershell
docker compose --env-file .env.docker exec api python -m app.catalog_sync
~~~

Check `GET /categories` for C003 (pipeline leakage) and C017 (women’s safety). A fresh development catalog grows from four practice entries to 34 after sync. If you need historical similarity search, configure your own OpenAI key and run `docker compose --env-file .env.docker exec api python -m app.ai.history_index`. This separate step can incur embedding charges.

6. Optional — create staff interactively. Choose your own usernames and enter passwords at the prompts.

~~~powershell
docker compose --env-file .env.docker exec api python -m app.create_staff team_admin admin
docker compose --env-file .env.docker exec api python -m app.create_staff water_officer officer --department "Water Supply Department"
~~~

For pgAdmin or PyCharm, connect to 127.0.0.1 on port 55432 with database sara, user sara_app and LOCAL_PASSWORD from .env.docker. Your existing native PostgreSQL server on port 5432 is separate. Docker ports bind to loopback. Do not forward them on your router.

### Try the complaint workflow

1. Register a synthetic citizen at `POST /auth/register` in Swagger. Sign in at [the demo](https://www.google.com/search?q=http%3A%2F%2F127.0.0.1%3A8000%2Fdemo).
2. Enter “A water pipeline is leaking near the bus stand in Bhokar town.” Preview, complete missing fields, and confirm. The offline path works without a model key. See [Extension 02](https://www.google.com/search?q=EXTENSION_02.md) for the administrator-access challenge.
3. Confirmation queues work in PostgreSQL. Start the worker in section 5 or authenticate as an admin and call `POST /agent-runs/process` once. Check `GET /agent-runs` and `GET /complaints/{id}/analysis`. Live processing requires a configured OpenAI key.
4. Staff update the status through In Progress and Resolved. The owning citizen can accept the result via `POST /complaints/{id}/confirm-resolution` or dispute it via `POST /complaints/{id}/reopen`.

## 2. Team lead — provision one live development database

1. Choose a managed PostgreSQL 19 provider such as [Neon](https://www.google.com/search?q=https%3A%2F%2Fneon.com%2Fdocs%2Fpostgresql%2Fpostgres-version-support). Create a development project and an **empty** database named sara. Choose a direct endpoint with a publicly trusted TLS certificate. Restrict access to team IPs where supported. Keep the owner password private.
2. In the provider SQL editor, check extension availability with the query below. Use a provider with vector support, ideally version 1.0.0 for parity. The setup script installs it. Confirm the setup account can create roles and extensions.

~~~sql
SELECT version();
SELECT default_version FROM pg_available_extensions WHERE name = 'vector';
~~~

3. Install the PostgreSQL 19 client tools if needed. From the repo root use psql with the provider's direct host, owner and port. Replace the uppercase placeholders. Enter the password when prompted. For providers using a private CA, use their trusted CA file in place of system.

~~~powershell
psql "host=YOUR_HOST port=5432 dbname=sara user=YOUR_OWNER sslmode=verify-full sslrootcert=system" -W -f docker/shared.sql
~~~

The script runs once in a transaction, creates the tables, views, four categories and a developer group. It does not copy local accounts, complaints, backups or vectors. Use a dedicated project since the group is cluster-wide. Skip legacy incremental scripts. **Before granting teammate access**, apply the three backend migrations in order. Review their final GRANT blocks first. They grant broad writes on all public tables, including audit tables. For restricted installations, use reviewed copies with grants limited to the new objects and keep audit tables append-only.

~~~powershell
$target = "host=YOUR_HOST port=5432 dbname=sara user=YOUR_OWNER sslmode=verify-full sslrootcert=system"
psql $target -W -v ON_ERROR_STOP=1 -f sql/008_policy_catalog.sql -f sql/009_sla_intelligence.sql -f sql/010_orchestration.sql
~~~

4. Open an owner session and create an individual login for each developer, including yourself. Replace sara_alex consistently. Use the SQL command here to avoid provider dashboard roles with elevated privileges.

~~~powershell
psql "host=YOUR_HOST port=5432 dbname=sara user=YOUR_OWNER sslmode=verify-full sslrootcert=system" -W
~~~

~~~sql
CREATE ROLE sara_alex LOGIN;
GRANT sara_developer TO sara_alex;
GRANT CONNECT ON DATABASE sara TO sara_alex;
\password sara_alex
\q
~~~

5. Send each person their own credentials through a password manager. The group has read and write access to application data, including account hashes. Use synthetic development data only. To revoke a departing member's future logins, run ALTER ROLE sara_alex NOLOGIN and terminate any existing sessions through the provider. Review grants when adding new tables.
6. After connecting via section 3, the lead can run the history import, catalog sync and staff commands from section 1 once against the shared API. Confirm the active target first. All teammates will see the records.

## 3. Everyone — switch the API to the shared database

1. Complete section 1. Copy the template once.

~~~powershell
Copy-Item docker/shared.env.example .env.shared
~~~

2. Edit .env.shared with the direct hostname only, port, database, personal username and password. Use the raw password inside single quotes. Leave .env.docker in place. Each API signs its own tokens. Log in separately on each laptop.

3. Start the shared configuration. Only the API receives remote credentials. PostgreSQL verifies the server certificate and hostname. Keep verification enabled.

~~~powershell
docker compose --env-file .env.docker --env-file .env.shared -f compose.yaml -f compose.shared.yaml up -d --build --wait
docker compose --env-file .env.docker exec api python -c "from app.database import engine; print(engine.url.host, engine.url.database)"
~~~

Check the printed host and [health](https://www.google.com/search?q=http%3A%2F%2F127.0.0.1%3A8000%2Fhealth). Register a synthetic citizen through Swagger UI and ask a teammate to confirm the same username appears in the shared database. Their API should use the same host and database. Changes are live. Local and hosted databases never sync automatically.

4. Run tests with the local command below, even while the API uses the shared database. To switch back, rerun the local start command from section 1. Use the full shared start command each time you rebuild in shared mode.

## 4. Everyday commands

~~~powershell
# Rebuild tests after source edits. The test service uses only local sara_test.
docker compose --env-file .env.docker run --build --rm tests

# Inspect startup errors locally
docker compose --env-file .env.docker logs --tail 50 api db

# Stop the stack and keep database files
docker compose --env-file .env.docker down
~~~

Source code is copied at build time. Rebuild after pulling changes. Docker initializes the named volume only on first start. Changing passwords in .env.docker does not rotate existing database passwords. Keep the file safe. Avoid deleting the volume to fix an error. Back up data first and apply explicit migrations to existing databases.

The baseline mirrors the original SARA development schema and its four-category catalog. The separate test database has six categories and different constraints to match the original integration fixtures. Test credentials cannot connect to Docker's sara database. Native pytest still expects a local PostgreSQL server.

## 5. Backend core — policy engine, SLA intelligence, orchestration

### Existing Docker databases

For databases migrated through 015, apply any missing migrations in order as the database owner before restarting the updated backend. [016](sql/016_language.sql) adds language preferences, [017](sql/017_profiles.sql) adds profile fields and [018](sql/018_complaint_metadata.sql) supplies the complaint metadata column missing from some older native schemas. These three migrations leave grants unchanged. The profile migration allows missing values on older accounts. For local Docker, run these commands from the repository root.

~~~powershell
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara -v ON_ERROR_STOP=1 -f /migrations/016_language.sql
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara_test -v ON_ERROR_STOP=1 -f /migrations/016_language.sql
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara -v ON_ERROR_STOP=1 -f /migrations/017_profiles.sql
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara_test -v ON_ERROR_STOP=1 -f /migrations/017_profiles.sql
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara -v ON_ERROR_STOP=1 -f /migrations/018_complaint_metadata.sql
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara_test -v ON_ERROR_STOP=1 -f /migrations/018_complaint_metadata.sql
docker compose --env-file .env.docker up -d --no-deps --build --wait api worker
~~~

Fresh Docker volumes include these migrations automatically. If running Python directly, refresh the virtual environment with `python -m pip install -r requirements.txt` for offline transcription.

Fresh volumes run [init.sql](https://www.google.com/search?q=docker%2Finit.sql) for both databases. Existing installations need [008 policy catalog](https://www.google.com/search?q=sql%2F008_policy_catalog.sql), [009 SLA intelligence](https://www.google.com/search?q=sql%2F009_sla_intelligence.sql), [010 orchestration](https://www.google.com/search?q=sql%2F010_orchestration.sql), [Extension 02 security](https://www.google.com/search?q=docker%2Fsecurity.sql), [011 live policy](https://www.google.com/search?q=sql%2F011_live_policy_schema.sql), [012 field evidence](https://www.google.com/search?q=sql%2F012_field_evidence.sql), [012 drafts and follow-ups](https://www.google.com/search?q=sql%2F012_drafts_and_followups.sql), [012 department tasks](https://www.google.com/search?q=sql%2F012_department_tasks.sql), [013 hotspot inspections](https://www.google.com/search?q=sql%2F013_hotspot_inspections.sql), [013 reopen escalation](https://www.google.com/search?q=sql%2F013_reopen_escalation.sql) and [014 active policy flags](https://www.google.com/search?q=sql%2F014_active_policy_flags.sql) (all applied in order by `docker/migrate.sh`). Check applied objects first. A missing `departments.external_department_id` indicates an older catalog schema.

Back up existing data. For a local development volume using the default grants, run the following from the repository root. **Skip the migration script on a hardened installation** until you review its permissions as described in section 2. It can restore broad privileges. The security migration alone does not revoke those grants.

~~~powershell
docker compose --env-file .env.docker up -d --wait db
docker compose --env-file .env.docker exec -T db sh /bootstrap/migrate.sh
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara -1 -v ON_ERROR_STOP=1 -f /bootstrap/security.sql
docker compose --env-file .env.docker exec -T db psql -U postgres -d sara_test -1 -v ON_ERROR_STOP=1 -f /bootstrap/security.sql
docker compose --env-file .env.docker up -d --build --wait api
~~~

### Workers

Compose starts the API and database. Start each worker in a separate terminal. Omit `--interval` for one pass. The SLA worker refreshes advisory alerts without model calls or status changes.

Run the orchestration worker next to the API. It analyses each confirmed complaint (policy gate, case memory, duplicates, SLA risk) and queues simulated notifications and mock work orders. Live AI analysis needs OPENAI_API_KEY in .env.docker.

~~~powershell
docker compose --env-file .env.docker exec api python -m app.orchestration.worker --interval 5
docker compose --env-file .env.docker exec api python -m app.ai.sla_worker --interval 300
~~~

Useful routes in Swagger UI: GET /complaints/{id}/analysis (staff), GET /review-queue, GET /sla/risks, POST /sla/scan, GET /agent-runs and the outbox routes (admin), POST /complaints/{id}/confirm-resolution (citizen). Officers see restricted cases only with restricted_clearance set in the users table. Webhooks are POSTed only to a MOCK_WEBHOOK_URL on localhost; placeholder contacts in the dataset are never called.

## 6. Langfuse traces (optional)

Each agent run becomes one trace, `complaint-workflow`, with one step per stage: policy-gate (guardrail) → embedding → case-memory (retriever) with its case-memory-recommendation model call (generation) → duplicate-detection, sla-intelligence (evaluator, with the T/D/H/B factors), recurrence → decision → actions. Each model-backed extraction produces an `intake-preview` trace with the model name and token usage. Voice transcription creates `voice-intake`. Local fallback previews can skip model tracing. Inspect trace contents before sharing, including nested observations and errors. With no keys, tracing is off and nothing changes.

1. In Langfuse (EU region, https://cloud.langfuse.com), create a project, then go to Settings → API Keys → Create.
2. Add these lines to .env.docker. The project ID is the part after /project/ in the browser address.

~~~
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_PROJECT_ID=your-project-id
LANGFUSE_PUBLIC_TRACES=false
LANGFUSE_SESSION_ID=sara-demo
LANGFUSE_ENVIRONMENT=development
~~~

3. Restart the API with `docker compose --env-file .env.docker up -d --build api`, submit a complaint and run `POST /agent-runs/process`.
4. Langfuse → Tracing shows the run. The default session is `sara-demo` (Sessions tab). With LANGFUSE_PUBLIC_TRACES=true, the trace link is saved in the run's `result.trace.url` (`GET /agent-runs`), and anyone with the link can open it. Check the link in a signed-out browser window before you give it to judges.

The background worker sends traces after each pass, so traces from a short one-pass run still arrive.

## 7. Frontend

New citizen registration requires a unique username, password, full name and phone number. Email is optional. Enter ten digits or an international number starting with +. The API accepts `name`, `phone` and optional `email` at `POST /auth/register`. Contact details are self-reported.

Select the user icon at the top right and choose **Edit profile** to change your name, username, phone or email. The same menu shows your username and role and lets you sign out. Use **Save changes** and sign in with the new username next time. Existing users can fill in missing details here. Choose a still JPEG, PNG or WebP up to 3 MB and 16 megapixels to set or replace a private photo, or select **Remove photo**. Photo changes save immediately.

Admins see the citizen ID, current name and phone on eligible grievance rows and details. Restricted cases and identity-masking policies hide this information. Officers do not receive the profile contact block. Avoid including personal data in free-text complaints because assigned staff can read the original description.

Choose English, मराठी or हिंदी when creating an account. To change it, sign in and open **Edit profile → Preferred language** from the user icon. The selection saves immediately. Staff can also set a starting language with `python -m app.create_staff` using `--language en`, `--language mr` or `--language hi`.

Try entering `पाण्याची पाईपलाईन फुटली आहे, चिंचवड, पुणे, ४११०३३`. The preview should show Chinchwad, Pune and 411033. The original description stays in Marathi. Check the spelling, correct it if needed, select urgency and confirm. Place names are transcribed locally. Unfamiliar names may need correction.

The browser app lives in [frontend/](https://www.google.com/search?q=frontend%2FREADME.md): a citizen portal (chat intake with voice, review and confirm, My complaints, resolve or dispute, in English, हिंदी and मराठी) and an officer workspace (grievances, case analysis, human review, SLA intelligence, duplicate incidents, agent runs with Langfuse links, notifications and security events). Start the API first, then:

~~~powershell
cd frontend
npm install
npm run dev
~~~

Or, without Node: `docker compose --env-file .env.docker --profile web up -d web`. Open http://localhost:5173. Staff accounts come from `python -m app.create_staff`; citizens register in the app. Voice works both ways: the mic sends the chosen language as a hint, and a Listen button reads SARA's messages aloud (device voice first, then `POST /intake/speak`, which needs OPENAI_API_KEY).

The built-in `/demo` page still supports citizen preview and confirmation plus admin security events. The frontend follows [FRONTEND\_BRIEF.md](https://www.google.com/search?q=FRONTEND_BRIEF.md). It lists the real endpoints, roles, response shapes and what not to build. The API accepts browser calls from the Vite dev server (`http://localhost:5173`). Set FRONTEND_ORIGINS in .env.docker for any other address. Voice input uses `POST /intake/transcribe` with multipart field `audio` (up to 10 MiB). It requires `OPENAI_API_KEY` and uses `OPENAI_TRANSCRIBE_MODEL`. Let the citizen edit the returned text before `POST /intake/extract`. Submit `report_id`, `confirmed: true` and the completed `payload` to `POST /intake/confirm`. Reuse the report ID for retries.

## 8. Field verification (Extension 04)

Officers add before and after photos in the case view (step 6, **Repair evidence**) and press **Check the evidence**. SARA lists what matched, what looks suspicious and what is uncertain; doubtful evidence goes to an admin in **Evidence review**, and the case cannot be marked resolved until a person decides. Details, checks and a demo script: [EXTENSION\_04.md](https://www.google.com/search?q=EXTENSION_04.md). Existing databases need `docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh` once (applies 011–014 to both `sara` and `sara_test`).

## 8a. Live policy, drafts and silent citizens (Extensions 01 and 05)

Admins apply policy updates from **Live policy** (four CSV files, checked before anything changes); open cases keep their ID, get the new department and deadline counted from submission, and citizens are asked only the new questions. Sample V2–V4 bundles: `python scripts/make_policy_samples.py policy_samples`. Citizens' chats are saved as drafts they can resume; a report confirmed offline waits on the device and is sent once when the connection returns. Staff ask citizens questions from the case view; **Silent citizens** sends reminders on a simulated clock and flags people who never reply, without ever closing their case. Details and demo scripts: [EXTENSION\_01.md](https://www.google.com/search?q=EXTENSION_01.md), [EXTENSION\_05.md](https://www.google.com/search?q=EXTENSION_05.md).

## 8b. Recurring hotspots (Extension 06)

Staff open **Recurring hotspots** to see places where a problem came back after it was repaired, kept apart from several reports of one incident. Each pattern cites its cases and dates, suggests a possible cause and lists what could make it wrong. An admin turns patterns into inspection proposals (**Propose inspections**), and the responsible department approves or rejects them. Existing databases need `migrate.sh` once (applies 013). Demo data: `docker compose --env-file .env.docker exec api python scripts/hotspot_demo.py`. Details and the demo script: [EXTENSION\_06.md](https://www.google.com/search?q=EXTENSION_06.md).

## 8c. Department tasks, hand-off loops and escalations (Extensions 03 and 07)

The complaint department coordinates the task list. Officers can create tasks for other departments on open, unrestricted cases. Only the current task department or an administrator can change or transfer a task. A handoff removes the former owner. In **Staff → Grievances → Tasks from other departments**, receiving officers see their assigned work without access to the full case, sibling tasks or hand-off notes. Protected cases require clearance to read and an administrator to change. Only administrators may complete escalated tasks. Reopen a resolved or closed complaint before changing its tasks.

The task list API still returns an array by default. Add `?with_permissions=true` for the panel's `tasks`, `can_create` and `editable` task IDs. `GET /tasks/delegated` returns complaint references for outstanding cross-department work. Every mutation checks permissions again.

Officers and admins split multi-department complaints into linked tasks with dependencies (`blocked_by_task_ids`, `can_start_now`) in the case view (**Tasks** panel). Sending an unchanged task back in an `A → B → A` loop stops further transfers, marks it `escalated` and alerts an escalation owner; required tasks block marking a grievance Resolved or Closed. Citizen disputes and missed SLA deadlines escalate one tier at a time (**duty officer → supervisor → senior officer → human intervention**), keeping original age, evidence and prior deadlines under one complaint ID. The case-view escalation panel includes a simulated clock for demos.

## 9. Seeing your changes

The API image contains a copy of the code. After `git pull` or any backend edit, rebuild it, or the old code keeps running:

~~~powershell
docker compose --env-file .env.docker up -d --build --wait
docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh
~~~

To skip rebuilding while you develop, run the API from your folder with automatic reload: `docker compose --env-file .env.docker -f compose.yaml -f compose.dev.yaml up -d --wait`. The frontend dev server (`npm run dev`) reloads by itself but skips TypeScript checking; after pulling, run `npm install` and `npm run build` (or `npx tsc --noEmit`) in `frontend/`. If a page still looks old, sign out and back in (Ctrl + Shift + R refreshes without cache).

After `catalog_sync`, the practice categories (water_leakage, pothole, …) belong to the official departments, so create officers for the official names shown by `select id, name from departments`, e.g. "Water Supply Department".

