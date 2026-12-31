# 01 Source Code

The working code stays in its original place in the repository root. Docker Compose, the tests and the import paths all depend on that layout, so moving it would break the build. Each subfolder here explains which real folders belong to that part.

| Part | Real location (from repository root) |
|---|---|
| [Frontend](Frontend/README.md) | `frontend/` |
| [Backend](Backend/README.md) | `app/`, `main.py`, `tests/`, `Dockerfile`, `requirements.txt` |
| [Database](Database/README.md) | `docker/init.sql`, `docker/migrate.sh`, `docker/security.sql`, `sql/` |
| [Other files](Other_Files/README.md) | `compose*.yaml`, `data/`, `scripts/`, `qa/`, `docker/setup.py`, `EXTENSION_0x.md`, `CONTEXT.md` |
