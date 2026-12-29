"""Run the SLA scan once or periodically, in its own process.

    python -m app.ai.sla_worker              # once
    python -m app.ai.sla_worker --interval 60

Only refreshes advisory alerts. No LLM calls, no status or deadline changes.
"""
import argparse
import time

from app.ai.sla_service import run_sla_scan
from app.database import SessionLocal


def scan_once() -> dict:
    with SessionLocal() as db:
        result = run_sla_scan(db)
        db.commit()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval", type=int, default=0, help="seconds between scans; 0 = run once")
    args = parser.parse_args()
    while True:
        print(scan_once(), flush=True)
        if args.interval <= 0:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
