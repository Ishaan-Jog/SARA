from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query
from sqlalchemy import text

from app import policy, services
from app.ai.llm import LLMError
from app.database import DatabaseSession
from app.orchestration import jobs
from app.orchestration.delivery import deliver_pending
from app.security import CurrentUser

router = APIRouter(tags=["Orchestration"])


def require_staff(user):
    if user.role not in ("officer", "admin"):
        raise HTTPException(status_code=403, detail="Staff access required")


def require_admin(user):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")


@router.get("/agent-runs")
def agent_runs(db: DatabaseSession, user: CurrentUser,
               status: Literal["queued", "running", "completed", "needs_review",
                               "retry_pending", "failed"] | None = None,
               limit: int = Query(default=50, ge=1, le=200)):
    require_admin(user)
    return jobs.list_runs(db, status=status, limit=limit)


@router.post("/agent-runs/process")
def process_now(user: CurrentUser, limit: int = Query(default=5, ge=1, le=50)):
    """Run due jobs now (demo convenience; production uses `python -m app.orchestration.worker`)."""
    require_admin(user)
    from app.orchestration.orchestrator import default_dependencies, process_batch
    try:
        deps = default_dependencies()
    except LLMError:
        raise HTTPException(status_code=503, detail="AI services are not configured")
    done = process_batch(deps, limit=limit)
    with deps.session_factory() as db:
        delivered = deliver_pending(db)
        db.commit()
    return {"jobs": done, "delivery": delivered}


@router.get("/complaints/{complaint_id}/analysis")
def complaint_analysis(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    """Everything the officer view needs: policy reason, agent run, evidence,
    duplicate proposals, SLA alert and the AI_SYSTEM audit trail."""
    require_staff(user)
    services.find_complaint(db, complaint_id, user)  # enforces department scope + clearance

    def rows(sql):
        return [dict(r) for r in db.execute(text(sql), {"id": complaint_id}).mappings().all()]

    return {
        "complaint_id": complaint_id,
        "policy": policy.get_decision(db, complaint_id),
        "agent_runs": rows("SELECT run_id, status, attempts, last_error_code, result, updated_at "
                           "FROM agent_runs WHERE complaint_id = :id ORDER BY id DESC"),
        "recommendations": rows("SELECT status, steps, source_ids, model, created_at "
                                "FROM case_recommendations WHERE complaint_id = :id ORDER BY id DESC"),
        "duplicate_proposals": rows("SELECT id, anchor_id, duplicate_score, semantic_similarity, status "
                                    "FROM duplicate_proposals WHERE incoming_id = :id ORDER BY duplicate_score DESC"),
        "sla_alerts": rows("SELECT risk_score, risk_level, alert_details, active, last_evaluated_at "
                           "FROM sla_risk_alerts WHERE complaint_id = :id ORDER BY last_evaluated_at DESC"),
        "ai_audit": rows("SELECT actor, agent, action, model, confidence, reason_code, reasoning, details, created_at "
                         "FROM ai_audit_events WHERE complaint_id = :id ORDER BY created_at, id"),
        "labels": "AI summaries, scores and recommendations are AI-generated and advisory, not verified facts.",
    }


@router.get("/review-queue")
def review_queue(db: DatabaseSession, user: CurrentUser,
                 queue: Literal["HUMAN_REVIEW", "RESTRICTED_REVIEW"] = "HUMAN_REVIEW",
                 limit: int = Query(default=100, ge=1, le=500)):
    """Complaints waiting for human review. Restricted cases: admins or cleared officers only."""
    require_staff(user)
    if queue == "RESTRICTED_REVIEW" and user.role != "admin" and not user.restricted_clearance:
        raise HTTPException(status_code=403, detail="Restricted-case clearance required")
    department_clause = "" if user.role == "admin" else "AND c.department_id = :dept"
    result = db.execute(
        text(
            f"""
            SELECT c.id, c.title, c.status, c.urgency, c.created_at, c.sla_deadline,
                   p.queue, p.reason_code, p.rule_text, p.mask_identity
            FROM complaints c JOIN complaint_policy_decisions p ON p.complaint_id = c.id
            WHERE p.queue = :queue AND c.status NOT IN ('Resolved', 'Closed') {department_clause}
            ORDER BY c.urgency DESC, c.created_at
            LIMIT :limit
            """
        ),
        {"queue": queue, "dept": user.department_id, "limit": limit},
    ).mappings().all()
    out = []
    for r in result:
        item = dict(r)
        if item["mask_identity"]:
            item["title"] = "[Identity-protected case]"
        out.append(item)
    return out


@router.get("/outbox/notifications")
def notifications(db: DatabaseSession, user: CurrentUser, limit: int = Query(default=100, ge=1, le=500)):
    require_admin(user)
    return [dict(r) for r in db.execute(text(
        "SELECT id, complaint_id, channel, audience, template, payload, status, created_at "
        "FROM notification_outbox ORDER BY id DESC LIMIT :limit"), {"limit": limit}).mappings().all()]


@router.get("/outbox/webhooks")
def webhooks(db: DatabaseSession, user: CurrentUser, limit: int = Query(default=100, ge=1, le=500)):
    require_admin(user)
    return [dict(r) for r in db.execute(text(
        "SELECT id, complaint_id, mock_webhook_id, event, payload, status, attempts, last_error, created_at "
        "FROM webhook_outbox ORDER BY id DESC LIMIT :limit"), {"limit": limit}).mappings().all()]
