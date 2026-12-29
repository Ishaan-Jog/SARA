# SARA team setup

**Extension 02** — Existing databases need the [additive migration](EXTENSION_02.md#local-setup) before running the new API. Fresh Docker volumes initialize it automatically. See the [water complaint and indirect injection demo](EXTENSION_02.md) and open [the local demo](http://127.0.0.1:8000/demo).

Each developer runs the API and PostgreSQL 19 with pgvector 1.0.0 in Docker. Start with an independent local database. For a live team database, complete section 2 once and section 3 on each laptop. The API stays on your own machine in both modes.

## 1. Everyone — first local run

Install Git, Python 3.10+ for the setup script and [Docker Desktop](https://docs.docker.com/desktop/) with Linux containers. Start Docker Desktop. Run commands from the repository root in PowerShell. On macOS/Linux use python3 if needed.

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

Open [health](http://127.0.0.1:8000/health) and [Swagger UI](http://127.0.0.1:8000/docs). Expect running and connected. For a port conflict, change API_PORT or LOCAL_DB_PORT in .env.docker and repeat the start command. Leave the internal database port at 5432.

5. Optional — load the bundled mock history once per empty development database. This imports 800 example grievances into the demo tables. It does not generate paid embeddings. Skip if already loaded.

~~~powershell
docker compose --env-file .env.docker exec api python -m app.ai.history_ingest
~~~

   Then copy the 30 official categories and 20 departments into the live catalog (safe to re-run):

~~~powershell
docker compose --env-file .env.docker exec api python -m app.catalog_sync
~~~

6. Optional — create staff interactively. Choose your own usernames and enter passwords at the prompts.

~~~powershell
docker compose --env-file .env.docker exec api python -m app.create_staff team_admin admin
docker compose --env-file .env.docker exec api python -m app.create_staff water_officer officer --department "Water Supply"
~~~

For pgAdmin or PyCharm, connect to 127.0.0.1 on port 55432 with database sara, user sara_app and LOCAL_PASSWORD from .env.docker. Your existing native PostgreSQL server on port 5432 is separate. Docker ports bind to loopback. Do not forward them on your router.

## 2. Team lead — provision one live development database

1. Choose a managed PostgreSQL 19 provider such as [Neon](https://neon.com/docs/postgresql/postgres-version-support). Create a development project and an **empty** database named sara. Choose a direct endpoint with a publicly trusted TLS certificate. Restrict access to team IPs where supported. Keep the owner password private.
2. In the provider SQL editor, check extension availability with the query below. Use a provider with vector support, ideally version 1.0.0 for parity. The setup script installs it. Confirm the setup account can create roles and extensions.

~~~sql
SELECT version();
SELECT default_version FROM pg_available_extensions WHERE name = 'vector';
~~~

3. Install the PostgreSQL 19 client tools if needed. From the repo root use psql with the provider's direct host, owner and port. Replace the uppercase placeholders. Enter the password when prompted. For providers using a private CA, use their trusted CA file in place of system.

~~~powershell
psql "host=YOUR_HOST port=5432 dbname=sara user=YOUR_OWNER sslmode=verify-full sslrootcert=system" -W -f docker/shared.sql
~~~

The script runs once in a transaction, creates the tables, views, four categories and a developer group. It does not copy local accounts, complaints, backups or vectors. Use a dedicated project since the group is cluster-wide. Do not apply the older incremental SQL scripts on top of this baseline.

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
6. After connecting via section 3, the lead can run the history import and staff commands from section 1 once against the shared API. Confirm the active target first. All teammates will see the records.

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

Check the printed host and [health](http://127.0.0.1:8000/health). Register a synthetic citizen through Swagger UI and ask a teammate to confirm the same username appears in the shared database. Their API should use the same host and database. Changes are live. Local and hosted databases never sync automatically.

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

The database setup applies sql/008_policy_catalog.sql, sql/009_sla_intelligence.sql and sql/010_orchestration.sql automatically on a **new** volume. If your volume was created before these files existed, recreate the db container (data is kept) and apply them once. The script is safe to re-run.

~~~powershell
docker compose --env-file .env.docker up -d --wait
docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh
~~~

For the shared database, the lead applies the same three files once after docker/shared.sql, in order, with the owner account. They grant the new tables to sara_developer.

~~~powershell
psql "host=YOUR_HOST port=5432 dbname=sara user=YOUR_OWNER sslmode=verify-full sslrootcert=system" -W -f sql/008_policy_catalog.sql
~~~

Run the orchestration worker next to the API. It analyses each confirmed complaint (policy gate, case memory, duplicates, SLA risk) and queues simulated notifications and mock work orders. Live AI analysis needs OPENAI_API_KEY in .env.docker.

~~~powershell
docker compose --env-file .env.docker exec api python -m app.orchestration.worker --interval 5
docker compose --env-file .env.docker exec api python -m app.ai.sla_worker --interval 300
~~~

Useful routes in Swagger UI: GET /complaints/{id}/analysis (staff), GET /review-queue, GET /sla/risks, POST /sla/scan, GET /agent-runs and the outbox routes (admin), POST /complaints/{id}/confirm-resolution (citizen). Officers see restricted cases only with restricted_clearance set in the users table. Webhooks are POSTed only to a MOCK_WEBHOOK_URL on localhost; placeholder contacts in the dataset are never called.

## 6. Langfuse traces (optional)

Each agent run becomes one trace, `complaint-workflow`, with one step per stage: policy-gate (guardrail) → embedding → case-memory (retriever) with its case-memory-recommendation model call (generation) → duplicate-detection, sla-intelligence (evaluator, with the T/D/H/B factors), recurrence → decision → actions. Each intake preview becomes an `intake-preview` trace with the model name and token usage. Traces carry IDs, codes, scores and counts only. They never contain complaint text, names or contact details, and anything that slips through is masked before it is sent. With no keys, tracing is off and nothing changes.

1. In Langfuse (EU region, https://cloud.langfuse.com), create a project, then go to Settings → API Keys → Create.
2. Add these lines to .env.docker. The project ID is the part after /project/ in the browser address.

~~~
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_PROJECT_ID=your-project-id
LANGFUSE_PUBLIC_TRACES=true
~~~

3. Restart the API with `docker compose --env-file .env.docker up -d --build api`, submit a complaint and run `POST /agent-runs/process`.
4. Langfuse → Tracing shows the run. Every demo run shares the session `sara-demo` (Sessions tab). With LANGFUSE_PUBLIC_TRACES=true, the trace link is saved in the run's `result.trace.url` (`GET /agent-runs`), and anyone with the link can open it. Check the link in a signed-out browser window before you give it to judges.

The background worker sends traces after each pass, so traces from a short one-pass run still arrive.

## 7. Frontend

The frontend spec is [FRONTEND_BRIEF.md](FRONTEND_BRIEF.md). It lists the real endpoints, roles, response shapes and what not to build. The API accepts browser calls from the Vite dev server (`http://localhost:5173`). Set FRONTEND_ORIGINS in .env.docker for any other address. Voice input uses `POST /intake/transcribe` and needs OPENAI_API_KEY.

