"""Orchestration worker: runs queued agent jobs, then delivers the outboxes.

    python -m app.orchestration.worker              # one pass
    python -m app.orchestration.worker --interval 5 # keep polling

Run it as its own process next to uvicorn. Jobs survive restarts (PostgreSQL),
and an expired lease is picked up again after a crash.
"""
import argparse
import time

from app.database import SessionLocal
from app.orchestration.delivery import deliver_pending
from app.orchestration.orchestrator import default_dependencies, process_batch


def run_pass(deps, limit: int = 10) -> dict:
    jobs_done = process_batch(deps, limit=limit)
    with SessionLocal() as db:
        delivered = deliver_pending(db)
        db.commit()
    return {"jobs": jobs_done, "delivery": delivered}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval", type=int, default=0, help="seconds between passes; 0 = one pass")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    deps = default_dependencies()
    while True:
        print(run_pass(deps, args.limit), flush=True)
        if args.interval <= 0:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
