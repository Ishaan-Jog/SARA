# Other files

| Path | What it holds |
|---|---|
| `compose.yaml` | Services: `db`, `api`, `worker`, `tests` (profile test), `web` (profile web) |
| `compose.dev.yaml`, `compose.shared.yaml`, `compose.qa.yaml` | Development reload, shared team database, QA runs |
| `docker/setup.py` | Writes `.env.docker` with random secrets |
| `data/` | Official synthetic Nanded data: category master, department directory, 800 past grievances, policy packs V2–V4, invalid V3 files |
| `scripts/` | Demo generators: hotspots, evidence photos, policy samples, persona browser check |
| `qa/` | Test design (`CASES.md`, `EXTENDED.md`, `ROUTES.md`), execution report and QA log |
| `EXTENSION_01.md` … `EXTENSION_06.md` | Per-extension design notes |
| `CONTEXT.md`, `AGENTS.md`, `SARA_Development_Context.md` | Architecture and handoff notes for developers |
