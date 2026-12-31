from datetime import datetime
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Path
from sqlalchemy import text

from app import services
from app.authorization import authorize
from app.database import DatabaseSession
from app.escalations import get_timeline, sweep_overdue_escalations
from app.security import CurrentUser

router = APIRouter(prefix="/escalations", tags=["Escalations"])


class SweepRequest(BaseModel):
    as_of: datetime | None = None
    complaint_id: int | None = None


@router.post("/sweep")
def run_escalation_sweep(
    body: SweepRequest,
    db: DatabaseSession,
    user: CurrentUser,
):
    """Run SLA miss escalation check (supports simulated clock via `as_of`)."""
    authorize(db, user, "escalate")
    events = sweep_overdue_escalations(
        db,
        actor=f"SYSTEM:{user.id}",
        as_of=body.as_of,
        complaint_id=body.complaint_id,
    )
    db.commit()
    return {
        "escalated_count": len(events),
        "escalations": events,
    }


@router.get("/{complaint_id}/timeline")
def read_escalation_timeline(
    db: DatabaseSession,
    user: CurrentUser,
    complaint_id: int = Path(gt=0),
):
    authorize(db, user, "status")
    services.find_complaint(db, complaint_id, user)  # officers only see their own department's cases
    data = get_timeline(db, complaint_id)
    if not data:
        raise HTTPException(status_code=404, detail="Complaint not found")
    for event in data["escalations"]:
        event["triggered_by"] = services.public_actor(event["triggered_by"])
    return data