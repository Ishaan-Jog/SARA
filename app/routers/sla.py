from fastapi import APIRouter, HTTPException, Path, Query

from app.ai.sla_service import assess_risks, find_recurrences, list_alerts, run_sla_scan
from app.database import DatabaseSession, write_transaction
from app.security import CurrentUser

router = APIRouter(prefix="/sla", tags=["SLA Intelligence"])


def require_admin(user):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")


@router.get("/risks")
def ranked_risks(db: DatabaseSession, user: CurrentUser, limit: int = Query(default=50, ge=1, le=500)):
    """Eligible active complaints ranked by heuristic SLA risk, with the T/D/H/B breakdown."""
    require_admin(user)
    return assess_risks(db)[:limit]


@router.get("/risks/{complaint_id}")
def complaint_risk(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    require_admin(user)
    found = assess_risks(db, complaint_id=complaint_id)
    if not found:
        raise HTTPException(
            status_code=404,
            detail="Complaint not found, not active, restricted, or not mapped to the official catalog",
        )
    return {**found[0], "recurrence": find_recurrences(db, complaint_id)}


@router.post("/scan")
def scan(db: DatabaseSession, user: CurrentUser):
    """Re-evaluate every eligible complaint and refresh advisory alerts. Changes no complaint."""
    require_admin(user)
    with write_transaction(db):
        result = run_sla_scan(db)
    return result


@router.get("/alerts")
def alerts(db: DatabaseSession, user: CurrentUser, active_only: bool = True):
    require_admin(user)
    return list_alerts(db, active_only=active_only)
