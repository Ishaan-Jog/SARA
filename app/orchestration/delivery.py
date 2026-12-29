"""Deliver the outboxes. Nothing is ever sent to the dataset's placeholder contacts.

Notifications are marked 'simulated' (the officer/citizen UI reads them from the table).
Webhooks are POSTed only when MOCK_WEBHOOK_URL points at THIS machine (localhost),
e.g. your own FastAPI route or a local n8n; otherwise they are marked 'simulated'.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def local_webhook_url() -> str | None:
    url = os.getenv("MOCK_WEBHOOK_URL", "").strip()
    if not url:
        return None
    if urlparse(url).hostname not in LOCAL_HOSTS:
        raise ValueError("MOCK_WEBHOOK_URL must point to localhost; placeholder contacts are never called")
    return url


def deliver_pending(db: Session, limit: int = 50, post=None) -> dict:
    """Process pending outbox rows. Caller commits. `post` is injectable for tests."""
    notified = db.execute(
        text(
            """
            UPDATE notification_outbox SET status = 'simulated', attempts = attempts + 1,
                   delivered_at = CURRENT_TIMESTAMP
            WHERE id IN (SELECT id FROM notification_outbox WHERE status = 'pending'
                         ORDER BY id LIMIT :limit FOR UPDATE SKIP LOCKED)
            RETURNING id
            """
        ),
        {"limit": limit},
    ).fetchall()

    url = local_webhook_url()
    post = post or (lambda target, body: httpx.post(target, json=body, timeout=5.0).raise_for_status())
    rows = db.execute(
        text(
            """
            SELECT id, complaint_id, mock_webhook_id, event, payload, dedupe_key
            FROM webhook_outbox WHERE status = 'pending'
            ORDER BY id LIMIT :limit FOR UPDATE SKIP LOCKED
            """
        ),
        {"limit": limit},
    ).mappings().all()

    counts = {"notifications_simulated": len(notified), "webhooks_delivered": 0,
              "webhooks_simulated": 0, "webhooks_failed": 0}
    for row in rows:
        status, error = "simulated", None
        if url:
            try:
                post(url, {"webhook_id": row["mock_webhook_id"], "event": row["event"],
                           "complaint_id": row["complaint_id"], "idempotency_key": row["dedupe_key"],
                           "payload": row["payload"]})
                status = "delivered"
            except Exception as exc:  # noqa: BLE001 - recorded, retried on the next pass
                status, error = ("failed", type(exc).__name__)
        db.execute(
            text(
                """
                UPDATE webhook_outbox
                SET status = CASE WHEN :status = 'failed' AND attempts + 1 < 3 THEN 'pending' ELSE :status END,
                    attempts = attempts + 1, last_error = :error,
                    delivered_at = CASE WHEN :status IN ('delivered', 'simulated') THEN CURRENT_TIMESTAMP END
                WHERE id = :id
                """
            ),
            {"id": row["id"], "status": status, "error": error},
        )
        counts[f"webhooks_{status}"] += 1
    return counts
