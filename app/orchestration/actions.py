"""Controlled, typed backend actions (SARA capability 06).

These are the ONLY writes the orchestrator performs. Each one is allowlisted,
deduplicated by a unique key, and audited. Nothing here changes a complaint's
status: assignment already happens deterministically at registration, and
resolution/closure stay with humans and the citizen.
"""
from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import crud

AI_ACTOR = "AI_SYSTEM"


def record_ai_event(db: Session, complaint_id: int, *, agent: str, action: str, model: str,
                    reasoning: str, confidence: float | None = None, reason_code: str | None = None,
                    run_id=None, details: dict | None = None) -> None:
    """Write the brief's AI audit format + a short line in the existing audit history."""
    db.execute(
        text(
            """
            INSERT INTO ai_audit_events
                (complaint_id, run_id, agent, action, model, confidence, reason_code, reasoning, details)
            VALUES
                (:complaint_id, :run_id, :agent, :action, :model, :confidence, :reason_code,
                 :reasoning, CAST(:details AS JSONB))
            """
        ),
        {"complaint_id": complaint_id, "run_id": str(run_id) if run_id else None, "agent": agent,
         "action": action, "model": model, "confidence": confidence, "reason_code": reason_code,
         "reasoning": reasoning[:1000], "details": json.dumps(details or {}, default=str)},
    )
    crud.add_audit(db, complaint_id, f"{agent}: {action}"[:500], AI_ACTOR)


def enqueue_notification(db: Session, complaint_id: int, *, audience: str, template: str,
                         payload: dict, dedupe_key: str, channel: str = "in_app") -> bool:
    """Simulated message. Payloads must not carry complaint text for restricted audiences."""
    row = db.execute(
        text(
            """
            INSERT INTO notification_outbox (complaint_id, channel, audience, template, payload, dedupe_key)
            VALUES (:complaint_id, :channel, :audience, :template, CAST(:payload AS JSONB), :key)
            ON CONFLICT (dedupe_key) DO NOTHING
            RETURNING id
            """
        ),
        {"complaint_id": complaint_id, "channel": channel, "audience": audience,
         "template": template, "payload": json.dumps(payload, default=str), "key": dedupe_key},
    ).first()
    return row is not None


def department_webhook_id(db: Session, department_id: int, external_department_id: str | None) -> str:
    """Mock webhook ID from the official directory; a labelled local fallback otherwise."""
    if external_department_id:
        found = db.scalar(
            text("SELECT mock_webhook_id FROM demo_departments WHERE department_id = :d"),
            {"d": external_department_id},
        )
        if found:
            return found
    return f"LOCAL-MOCK-DEPT-{department_id}"


def enqueue_webhook(db: Session, complaint_id: int, *, mock_webhook_id: str, event: str,
                    payload: dict, dedupe_key: str) -> bool:
    row = db.execute(
        text(
            """
            INSERT INTO webhook_outbox (complaint_id, mock_webhook_id, event, payload, dedupe_key)
            VALUES (:complaint_id, :webhook, :event, CAST(:payload AS JSONB), :key)
            ON CONFLICT (dedupe_key) DO NOTHING
            RETURNING id
            """
        ),
        {"complaint_id": complaint_id, "webhook": mock_webhook_id, "event": event,
         "payload": json.dumps(payload, default=str), "key": dedupe_key},
    ).first()
    return row is not None


def store_recommendation(db: Session, complaint_id: int, *, run_id, source_hash: str, status: str,
                         steps: list[dict], source_ids: list[str], model: str) -> None:
    db.execute(
        text(
            """
            INSERT INTO case_recommendations
                (complaint_id, run_id, source_hash, status, steps, source_ids, model)
            VALUES (:complaint_id, :run_id, :source_hash, :status, CAST(:steps AS JSONB), :source_ids, :model)
            ON CONFLICT (complaint_id, source_hash) DO UPDATE SET
                run_id = EXCLUDED.run_id, status = EXCLUDED.status, steps = EXCLUDED.steps,
                source_ids = EXCLUDED.source_ids, model = EXCLUDED.model, created_at = CURRENT_TIMESTAMP
            """
        ),
        {"complaint_id": complaint_id, "run_id": str(run_id) if run_id else None, "source_hash": source_hash,
         "status": status, "steps": json.dumps(steps), "source_ids": source_ids, "model": model},
    )
