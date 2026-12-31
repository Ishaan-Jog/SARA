from typing import Annotated
from fastapi import APIRouter, Query, Path
from app import services
from app.database import DatabaseSession
from app.security import CurrentUser
from app.schemas import (
    ComplaintCreate,
    ComplaintResponse,
    ComplaintStatus,
    StatusUpdate,
    AuditLogResponse
)

router = APIRouter(
    prefix="/complaints",
    tags=["Complaints"]
)

ComplaintID = Annotated[int, Path(gt=0)]


@router.post(
    "",
    response_model=ComplaintResponse,
    status_code=201
)
def create_complaint(
    data: ComplaintCreate,
    db: DatabaseSession,
    user: CurrentUser
):
    return services.register_complaint(
        db, data, user
    )


@router.get(
    "",
    response_model=list[ComplaintResponse]
)
def get_complaints(
    db: DatabaseSession,
    user: CurrentUser,
    status: ComplaintStatus | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100)
):
    results = services.list_complaints(db, user, status, skip, limit)
    services.attach_admin_contacts(db, user, results)
    return results


@router.post("/escalate-overdue")
def escalate_overdue(
    db: DatabaseSession,
    user: CurrentUser
):
    return services.escalate_overdue(
        db, user
    )


@router.get(
    "/{complaint_id}",
    response_model=ComplaintResponse
)
def get_complaint(
    complaint_id: ComplaintID,
    db: DatabaseSession,
    user: CurrentUser
):
    result = services.get_complaint(db, complaint_id, user)
    services.attach_admin_contacts(db, user, [result])
    return result


@router.patch(
    "/{complaint_id}/status",
    response_model=ComplaintResponse
)
def change_status(
    complaint_id: ComplaintID,
    data: StatusUpdate,
    db: DatabaseSession,
    user: CurrentUser
):
    return services.change_status(
        db, complaint_id, data, user
    )


@router.post(
    "/{complaint_id}/reopen",
    response_model=ComplaintResponse
)
def reopen_complaint(
    complaint_id: ComplaintID,
    db: DatabaseSession,
    user: CurrentUser
):
    return services.reopen_complaint(
        db, complaint_id, user
    )


@router.post(
    "/{complaint_id}/confirm-resolution",
    response_model=ComplaintResponse
)
def confirm_resolution(
    complaint_id: ComplaintID,
    db: DatabaseSession,
    user: CurrentUser
):
    """Citizen confirms the fix; the complaint becomes Closed.
    To dispute instead, use POST /complaints/{id}/reopen."""
    return services.confirm_resolution(
        db, complaint_id, user
    )


@router.get(
    "/{complaint_id}/audit-logs",
    response_model=list[AuditLogResponse]
)
def get_audit_logs(
    complaint_id: ComplaintID,
    db: DatabaseSession,
    user: CurrentUser
):
    return services.get_audit_history(
        db, complaint_id, user
    )


@router.get("/{complaint_id}/receipt")
def decision_receipt(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    """AI Decision Receipt, built only from stored agent outputs and audit records."""
    from app.receipt import build_receipt
    return build_receipt(db, complaint_id, user)
