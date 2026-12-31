"""Durable orchestration jobs in PostgreSQL (agent_runs).

A job is enqueued in the SAME transaction that registers the complaint, so a
crash can never leave a saved complaint without its analysis job.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

WORKFLOW_VERSION = "workflow-v1"
LEASE_SECONDS = 300
BACKOFF_SECONDS = (30, 120, 600)


def idempotency_key(complaint_id: int, source_hash: str) -> str:
    return f"complaint:{complaint_id}:{source_hash}:{WORKFLOW_VERSION}"


def enqueue_run(db: Session, complaint_id: int, source_hash: str) -> bool:
    """Queue one run per complaint version. Returns False if it was already queued."""
    row = db.execute(
        text(
            """
            INSERT INTO agent_runs (complaint_id, source_hash, idempotency_key)
            VALUES (:complaint_id, :source_hash, :key)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id
            """
        ),
        {"complaint_id": complaint_id, "source_hash": source_hash,
         "key": idempotency_key(complaint_id, source_hash)},
    ).first()
    return row is not None


def claim_next(db: Session, now: datetime | None = None) -> dict | None:
    """Lock and lease the next due job. Expired leases are reclaimed (crash recovery)."""
    now = now or datetime.now(timezone.utc)
    row = db.execute(
        text(
            """
            SELECT id FROM agent_runs
            WHERE (status IN ('queued', 'retry_pending') AND next_attempt_at <= :now)
               OR (status = 'running' AND lease_until < :now)
            ORDER BY next_attempt_at, id
            LIMIT 1
            FOR UPDATE SKIP LOCKED
            """
        ),
        {"now": now},
    ).first()
    if row is None:
        return None
    job = db.execute(
        text(
            """
            UPDATE agent_runs
            SET status = 'running', attempts = attempts + 1,
                lease_until = :lease, updated_at = :now
            WHERE id = :id
            RETURNING id, run_id, complaint_id, source_hash, attempts, max_attempts
            """
        ),
        {"id": row.id, "lease": now + timedelta(seconds=LEASE_SECONDS), "now": now},
    ).mappings().one()
    return dict(job)


def finish(db: Session, job_id: int, status: str, result: dict | None = None,
           error_code: str | None = None) -> None:
    db.execute(
        text(
            """
            UPDATE agent_runs
            SET status = :status, result = CAST(:result AS JSONB), last_error_code = :error,
                lease_until = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE id = :id
            """
        ),
        {"id": job_id, "status": status, "error": error_code,
         "result": json.dumps(result, default=str) if result is not None else None},
    )


def schedule_retry(db: Session, job: dict, error_code: str, now: datetime | None = None) -> str:
    """Retry with backoff, or fail permanently once attempts are used up."""
    now = now or datetime.now(timezone.utc)
    if job["attempts"] >= job["max_attempts"]:
        finish(db, job["id"], "failed", error_code=error_code)
        return "failed"
    delay = BACKOFF_SECONDS[min(job["attempts"] - 1, len(BACKOFF_SECONDS) - 1)]
    db.execute(
        text(
            """
            UPDATE agent_runs
            SET status = 'retry_pending', last_error_code = :error, lease_until = NULL,
                next_attempt_at = :next, updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": job["id"], "error": error_code, "next": now + timedelta(seconds=delay), "now": now},
    )
    return "retry_pending"


def list_runs(db: Session, status: str | None = None, limit: int = 50) -> list[dict]:
    rows = db.execute(
        text(
            """
            SELECT id, run_id, complaint_id, status, attempts, max_attempts,
                   last_error_code, result, created_at, updated_at
            FROM agent_runs
            WHERE (CAST(:status AS TEXT) IS NULL OR status = :status)
            ORDER BY id DESC LIMIT :limit
            """
        ),
        {"status": status, "limit": limit},
    ).mappings().all()
    return [dict(r) for r in rows]
