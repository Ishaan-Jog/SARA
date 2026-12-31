# Installation guide

These steps start the full system on one computer: database, API, background worker and web app. Commands run from the **repository root**: PowerShell on Windows, a terminal on macOS/Linux (use `python3` there).

## 1. Prerequisites
- Git
- Python 3.10+ (only for the setup script)
- [Docker Desktop](https://docs.docker.com/desktop/) with Linux containers, running
- Optional: Node.js 22+ to run the web app outside Docker

## 2. Get the code and create private settings
```powershell
git clone https://github.com/Ishaan-Jog/SARA.git
cd SARA
python docker/setup.py          # creates .env.docker with random secrets (run once)
```
Optional: put your own `OPENAI_API_KEY` and Langfuse keys in `.env.docker`. All variables are explained in [Environment_Configuration.md](Environment_Configuration.md).

## 3. Start database, API and worker
```powershell
docker compose --env-file .env.docker up -d --build --wait
docker compose --env-file .env.docker ps
```
- Check that **http://127.0.0.1:8000/health** shows `running` and `connected`.
- API documentation (Swagger) is at **http://127.0.0.1:8000/docs**.
- On first start, `docker/init.sql` creates the `sara` and `sara_test` databases, the pgvector extension and every table (migrations `sql/008…018 plus the base schema in docker/`).

## 4. Load the official catalog and demo history (once)
```powershell
docker compose --env-file .env.docker exec api python -m app.ai.history_ingest   # 800 synthetic past grievances
docker compose --env-file .env.docker exec api python -m app.catalog_sync        # 30 categories, 20 departments
```
If the database already has the history, `history_ingest` stops with "already contains data". Skip it and run only `catalog_sync`.

Optional demo data:
```powershell
docker compose --env-file .env.docker exec api python scripts/hotspot_demo.py
docker compose --env-file .env.docker exec api python scripts/make_evidence_samples.py
```

## 5. Create staff accounts
You choose the passwords at the prompt.
```powershell
docker compose --env-file .env.docker exec api python -m app.create_staff team_admin admin
docker compose --env-file .env.docker exec api python -m app.create_staff water_officer officer --department "Water Supply Department"
```
Citizens register themselves in the web app (name, phone, preferred language EN/HI/MR).

## 6. Start the web app
With Docker:
```powershell
docker compose --env-file .env.docker --profile web up -d web
```
Or with Node.js:
```powershell
cd frontend
npm ci
npm run dev
```
Open **http://127.0.0.1:5173**.

## 7. Run the tests
```powershell
docker compose --env-file .env.docker run --rm tests       # backend: pytest on sara_test
cd frontend
npm test                    # frontend logic tests
npm run test:browser        # browser tests (needs Chrome)
```

## Upgrading an existing database
Rebuilding an image does not migrate an old volume. Run:
```powershell
docker compose --env-file .env.docker exec -T db sh /bootstrap/migrate.sh
```
Or recreate the volume with `docker compose down -v`. That deletes local data.

## Troubleshooting
| Problem | Fix |
|---|---|
| Port 8000 or 55432 already in use | Change `API_PORT` / `LOCAL_DB_PORT` in `.env.docker` and start again. |
| "Internal database error" after pulling new code | The database is older than the code. Run `migrate.sh` (above). |
| `migrate.sh: set: Illegal option -` on Windows | Line endings were changed. Run `git checkout -- docker sql`. `.gitattributes` keeps them LF. |
| AI features answer 503 | `OPENAI_API_KEY` is not set. The offline intake and every rule-based feature still work. |
