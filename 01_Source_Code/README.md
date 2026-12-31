# 01 Source Code

This folder holds **copies** of the project's source files, arranged in the layout the HackFusion 4.0 submission asks for.

The **working originals stay where they are** in the repository root. Docker Compose, the database setup, the tests and the import paths all depend on that layout, as agreed with the evaluators. Run, build and test the project from the root, as described in `06_Setup_Instructions/Installation_Guide.md`.

| Folder | Copy of (from repository root) |
|---|---|
| `Frontend/` | `frontend/` (React 19 + TypeScript + Vite web app) |
| `Backend/` | `app/`, `main.py`, `tests/`, `scripts/`, `requirements.txt`, `pytest.ini`, `Dockerfile`, `.dockerignore` |
| `Database/` | `docker/` (init.sql, migrate.sh, security.sql, setup.py) and `sql/` (migrations) |
| `Other_Files/` | `data/` (synthetic datasets and policy packs), `qa/`, the Compose files, `.env.example`, the extension and context notes, `README.md`, `LICENSE` |

The copies were made from `main` on 31 Dec 2026 and are byte-for-byte identical to the originals at that commit. If they ever differ, the root files are the ones that run.
