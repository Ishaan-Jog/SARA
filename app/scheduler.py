"""SARA's background worker: runs every scheduled job on its own, without a button.

    python -m app.scheduler            # keep running (Docker service "worker")
    python -m app.scheduler --once     # one pass of every job, then exit

Every few seconds it runs queued agent jobs (analysis, recommendations) and
delivers the notification and webhook outboxes. Less often it checks SLA risk,
escalates overdue cases, reminds silent citizens and proposes hotspot
inspections. Each job runs in its own database session; one failing job is
logged and retried on its next turn, and never stops the others.
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from app.database import SessionLocal

log = logging.getLogger("sara.scheduler")

# Seconds between runs of each job.
EVERY = {"agents": 5, "sla": 300, "escalations": 300, "followups": 900, "hotspots": 3600}


def run_agents(state: dict) -> dict:
    from app.orchestration.orchestrator import default_dependencies
    from app.orchestration.worker import run_pass
    if "deps" not in state:
        state["deps"] = default_dependencies()
    return run_pass(state["deps"])


def run_sla(_state: dict) -> dict:
    from app.ai.sla_worker import scan_once
    return scan_once()


def run_escalations(_state: dict) -> dict:
    from app.escalations import sweep_overdue_escalations
    with SessionLocal() as db:
        events = sweep_overdue_escalations(db, actor="SYSTEM:scheduler")
        db.commit()
    return {"escalated": len(events)}


def run_followups(_state: dict) -> dict:
    from app.followups import scan_silent_followups
    with SessionLocal() as db:
        result = scan_silent_followups(db)
        db.commit()
    return result


def run_hotspots(_state: dict) -> dict:
    from app.routers.hotspots import ScanRequest, scan_hotspots
    with SessionLocal() as db:
        return scan_hotspots(ScanRequest(), db, SimpleNamespace(id=None, role="admin"))


JOBS = {"agents": run_agents, "sla": run_sla, "escalations": run_escalations,
        "followups": run_followups, "hotspots": run_hotspots}


def run_due(state: dict, last: dict, now: float, *, force: bool = False) -> dict:
    """Run each job whose interval has passed. Returns {job: result or error}."""
    results = {}
    for name, job in JOBS.items():
        if not force and now - last.get(name, 0) < EVERY[name]:
            continue
        last[name] = now
        try:
            results[name] = job(state)
        except Exception as exc:  # one job's failure must not stop the rest
            log.exception("scheduler job %s failed", name)
            results[name] = {"error": type(exc).__name__}
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="run every job once and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    state: dict = {}
    last: dict = {}
    if args.once:
        print(run_due(state, last, time.monotonic(), force=True), flush=True)
        return
    log.info("SARA worker started at %s", datetime.now(timezone.utc).isoformat())
    while True:
        done = run_due(state, last, time.monotonic())
        busy = {k: v for k, v in done.items() if k != "agents" or v.get("jobs")}
        if busy:
            log.info("%s", busy)
        time.sleep(1)


if __name__ == "__main__":
    main()
