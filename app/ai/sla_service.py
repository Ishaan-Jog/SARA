"""SLA intelligence over the database (AI-8): assessments, recurrence, persistent alerts.

Nothing here changes a complaint's status, deadline or escalation timestamps.
Alerts are advisory snapshots for supervisors.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.sla_scoring import calculate_sla_risk
from app.ai.vector_store import EMBEDDING_MODEL

IST = timezone(timedelta(hours=5, minutes=30))


def _history_counts(db: Session, cutoff) -> tuple[dict, dict]:
    """Breach counts per official department and category, using only history
    resolved on or before the evaluation date (no future-data leakage)."""
    rows = db.execute(
        text(
            """
            SELECT department_id, category_id,
                   COUNT(*) AS total, COUNT(*) FILTER (WHERE breached) AS breaches
            FROM sla_history_outcomes
            WHERE resolution_date <= :cutoff
            GROUP BY department_id, category_id
            """
        ),
        {"cutoff": cutoff},
    ).mappings().all()
    departments, categories = {}, {}
    for r in rows:
        for bucket, key in ((departments, r["department_id"]), (categories, r["category_id"])):
            b, t = bucket.get(key, (0, 0))
            bucket[key] = (b + r["breaches"], t + r["total"])
    return departments, categories


def assess_risks(db: Session, complaint_id: int | None = None, now: datetime | None = None) -> list[dict]:
    """Score every eligible live complaint (or one), ranked for supervisory attention."""
    now = now or datetime.now(timezone.utc)
    dept_counts, cat_counts = _history_counts(db, now.astimezone(IST).date())
    rows = db.execute(
        text(
            """
            SELECT e.*, w.active_reports, w.active_work_units, cap.max_active_work_units
            FROM sla_risk_eligible e
            JOIN sla_department_workload w ON w.department_id = e.department_id
            LEFT JOIN sla_department_capacity cap ON cap.department_id = e.department_id
            WHERE (CAST(:cid AS INTEGER) IS NULL OR e.complaint_id = :cid)
            """
        ),
        {"cid": complaint_id},
    ).mappings().all()

    assessments = []
    for r in rows:
        d_breaches, d_total = dept_counts.get(r["external_department_id"], (0, 0))
        c_breaches, c_total = cat_counts.get(r["external_category_id"], (0, 0))
        metrics = calculate_sla_risk(
            created_at=r["created_at"], sla_deadline=r["sla_deadline"], now=now,
            urgency=r["urgency"], department_breaches=d_breaches, department_total=d_total,
            category_breaches=c_breaches, category_total=c_total,
            work_units=int(r["active_work_units"]), capacity=r["max_active_work_units"],
        )
        assessments.append({
            "complaint_id": r["complaint_id"], "department_id": r["department_id"],
            "external_category_id": r["external_category_id"], "status": r["status"],
            "urgency": r["urgency"], "created_at": r["created_at"], "sla_deadline": r["sla_deadline"],
            "active_reports": int(r["active_reports"]), "active_work_units": int(r["active_work_units"]),
            "capacity": r["max_active_work_units"], "risk": metrics.as_dict(),
        })
    assessments.sort(key=lambda a: a["risk"]["score"], reverse=True)
    return assessments


def find_recurrences(db: Session, complaint_id: int, window_days: int = 180,
                     min_similarity: float = 0.70, top_k: int = 5) -> dict:
    """Similar resolved complaints in the same category, taluka and locality in the
    preceding window. A hint of recurrence, not proof of the same fault."""
    incoming = db.execute(
        text(
            """
            SELECT c.id, c.category_id, c.created_at,
                   LOWER(BTRIM(c.taluka)) AS taluka, LOWER(BTRIM(c.locality)) AS locality
            FROM complaints c
            JOIN complaint_embeddings e ON e.complaint_id = c.id AND e.embedding_model = :model
            WHERE c.id = :id
            """
        ),
        {"id": complaint_id, "model": EMBEDDING_MODEL},
    ).mappings().one_or_none()
    if incoming is None:
        return {"status": "unavailable", "reason": "Complaint has no current embedding", "matches": []}

    matches = db.execute(
        text(
            """
            WITH q AS (
                SELECT embedding FROM complaint_embeddings
                WHERE complaint_id = :id AND embedding_model = :model
            )
            SELECT c.id, c.resolved_at, 1 - (e.embedding <=> q.embedding) AS similarity
            FROM q, complaints c
            JOIN complaint_embeddings e ON e.complaint_id = c.id AND e.embedding_model = :model
            WHERE c.id <> :id
              AND c.category_id = :category_id
              AND c.status IN ('Resolved', 'Closed')
              AND c.resolved_at IS NOT NULL
              AND c.resolved_at <= :created_at
              AND c.resolved_at >= :window_start
              AND LOWER(BTRIM(c.taluka)) = :taluka
              AND LOWER(BTRIM(c.locality)) = :locality
              AND 1 - (e.embedding <=> q.embedding) >= :min_similarity
            ORDER BY e.embedding <=> q.embedding
            LIMIT :top_k
            """
        ),
        {"id": complaint_id, "model": EMBEDDING_MODEL,
         "category_id": incoming["category_id"], "created_at": incoming["created_at"],
         "window_start": incoming["created_at"] - timedelta(days=window_days),
         "taluka": incoming["taluka"], "locality": incoming["locality"],
         "min_similarity": min_similarity, "top_k": top_k},
    ).mappings().all()
    return {
        "status": "recurring" if matches else "none",
        "window_days": window_days,
        "matches": [{"complaint_id": m["id"], "resolved_at": m["resolved_at"],
                     "similarity": round(float(m["similarity"]), 4)} for m in matches],
    }


def upsert_alert(db: Session, assessment: dict, now: datetime) -> None:
    db.execute(
        text(
            """
            INSERT INTO sla_risk_alerts
                (complaint_id, sla_deadline, risk_score, risk_level, alert_details, active,
                 first_seen_at, last_evaluated_at)
            VALUES (:cid, :deadline, :score, :level, CAST(:details AS JSONB), TRUE, :now, :now)
            ON CONFLICT (complaint_id, sla_deadline) DO UPDATE SET
                risk_score = EXCLUDED.risk_score, risk_level = EXCLUDED.risk_level,
                alert_details = EXCLUDED.alert_details, active = TRUE,
                last_evaluated_at = EXCLUDED.last_evaluated_at
            """
        ),
        {"cid": assessment["complaint_id"], "deadline": assessment["sla_deadline"],
         "score": assessment["risk"]["score"], "level": assessment["risk"]["level"],
         "details": json.dumps(assessment["risk"], default=str), "now": now},
    )


def run_sla_scan(db: Session, now: datetime | None = None) -> dict:
    """Refresh advisory alerts for all eligible complaints. Caller commits."""
    now = now or datetime.now(timezone.utc)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('sara_sla_scan'))"))
    assessments = assess_risks(db, now=now)
    flagged = [a for a in assessments if a["risk"]["requires_review"]]
    for a in flagged:
        upsert_alert(db, a, now)
    keep = [(a["complaint_id"], a["sla_deadline"]) for a in flagged]
    active = db.execute(
        text("SELECT complaint_id, sla_deadline FROM sla_risk_alerts WHERE active")
    ).all()
    stale = [row for row in active if (row.complaint_id, row.sla_deadline) not in keep]
    for row in stale:
        db.execute(
            text(
                "UPDATE sla_risk_alerts SET active = FALSE, last_evaluated_at = :now "
                "WHERE complaint_id = :cid AND sla_deadline = :deadline"
            ),
            {"now": now, "cid": row.complaint_id, "deadline": row.sla_deadline},
        )
    return {"evaluated": len(assessments), "alerted": len(flagged), "deactivated": len(stale)}


def list_alerts(db: Session, active_only: bool = True) -> list[dict]:
    rows = db.execute(
        text(
            """
            SELECT complaint_id, sla_deadline, risk_score, risk_level, alert_details, active,
                   first_seen_at, last_evaluated_at
            FROM sla_risk_alerts
            WHERE (NOT :active_only OR active)
            ORDER BY risk_score DESC
            """
        ),
        {"active_only": active_only},
    ).mappings().all()
    return [dict(r) for r in rows]
