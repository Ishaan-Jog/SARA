from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
from app import crud
from app.database import write_transaction
from app.models import User, Complaint
from app.mappers import to_complaint_response
from app.schemas import (
    ComplaintCreate,
    ComplaintStatus,
    StatusUpdate,
    AuditLogResponse
)

class ServiceError(Exception):

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


OFFICER_TRANSITIONS = {
    "Pending": {"Assigned"},
    "Assigned": {"In Progress"},
    "In Progress": {"Resolved"},
    "Resolved": set(),
    "Reopened": {"In Progress"}
}


def actor_name(user: User) -> str:
    return f"{user.role.upper()}:{user.id}"


def require_role(user: User, *roles: str):
    if user.role not in roles:
        raise ServiceError(
            403,
            "You are not permitted to perform this action"
        )


def list_complaints(
    db: Session,
    user: User,
    status: ComplaintStatus | None,
    skip: int,
    limit: int
):
    complaints = crud.get_complaints(
        db=db,
        user=user,
        status=status.value if status else None,
        skip=skip,
        limit=limit
    )

    return [
        to_complaint_response(c)
        for c in complaints
    ]


def find_complaint(
    db: Session,
    complaint_id: int,
    user: User,
    lock: bool = False
):
    complaint = crud.get_complaint(
        db, complaint_id, user, lock
    )

    if complaint is None:
        raise ServiceError(
            404,
            "Complaint not found"
        )

    return complaint


def get_complaint(
    db: Session,
    complaint_id: int,
    user: User
):
    complaint = find_complaint(
        db, complaint_id, user
    )

    return to_complaint_response(complaint)


def register_complaint(
    db: Session,
    data: ComplaintCreate,
    user: User
):
    require_role(user, "citizen")

    with write_transaction(db):

        category = crud.get_category_by_code(
            db, data.category_code
        )

        if category is None:
            raise ServiceError(
                422,
                "Invalid complaint category"
            )

        now = datetime.now(timezone.utc)

        complaint = Complaint(
            title=data.title,
            description=data.description,

            citizen_id=user.id,

            category=category,
            department=category.department,

            locality=data.location.locality,
            taluka=data.location.taluka,
            pincode=data.location.pincode,

            urgency=data.urgency,
            status="Assigned",
            created_at=now,

            sla_deadline=now + timedelta(
                hours=category.sla_hours
            )
        )

        crud.add_complaint(db, complaint)

        crud.add_audit(
            db,
            complaint.id,
            "Complaint registered",
            actor_name(user)
        )

        crud.add_audit(
            db,
            complaint.id,
            f"Automatically assigned to {category.department.name}",
            "SYSTEM"
        )

        response = to_complaint_response(complaint)

    return response


def change_status(
    db: Session,
    complaint_id: int,
    data: StatusUpdate,
    user: User
):
    require_role(user, "officer", "admin")

    with write_transaction(db):

        complaint = find_complaint(
            db, complaint_id, user, lock=True
        )

        previous = complaint.status
        target = data.status.value

        allowed = OFFICER_TRANSITIONS.get(
            previous, set()
        )

        if target not in allowed:
            raise ServiceError(
                409,
                f"Invalid transition: {previous} -> {target}"
            )

        complaint.status = target

        if target == "Resolved":
            complaint.resolved_at = datetime.now(timezone.utc)
            complaint.resolution_note = data.resolution_note

        crud.add_audit(
            db,
            complaint.id,
            f"Status: {previous} -> {target}",
            actor_name(user)
        )

        db.flush()
        response = to_complaint_response(complaint)

    return response


def reopen_complaint(
    db: Session,
    complaint_id: int,
    user: User
):
    require_role(user, "citizen")

    with write_transaction(db):

        complaint = find_complaint(
            db, complaint_id, user, lock=True
        )

        if complaint.status != "Resolved":
            raise ServiceError(
                409,
                "Only resolved complaints can be reopened"
            )

        complaint.status = "Reopened"
        complaint.resolved_at = None
        complaint.escalated_at = None

        crud.add_audit(
            db,
            complaint.id,
            "Resolution disputed; complaint reopened",
            actor_name(user)
        )

        db.flush()
        response = to_complaint_response(complaint)

    return response


def escalate_overdue(
    db: Session,
    user: User
):
    require_role(user, "admin")

    with write_transaction(db):

        now = datetime.now(timezone.utc)

        overdue = crud.get_overdue_complaints(
            db, now
        )

        escalated_ids = []

        for complaint in overdue:
            complaint.escalated_at = now
            escalated_ids.append(complaint.id)

            crud.add_audit(
                db,
                complaint.id,
                "Escalated: SLA deadline exceeded",
                f"SYSTEM:{user.id}"
            )

    return {
        "escalated_count": len(escalated_ids),
        "complaint_ids": escalated_ids
    }


def get_audit_history(
    db: Session,
    complaint_id: int,
    user: User
):
    require_role(user, "officer", "admin")

    find_complaint(db, complaint_id, user)

    logs = crud.get_audit_logs(
        db, complaint_id
    )

    return [
        AuditLogResponse.model_validate(log)
        for log in logs
    ]
