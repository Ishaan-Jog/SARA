from app.authorization import unrestricted_complaint
from datetime import datetime
from sqlalchemy import select, and_, true, false, exists, table, column
from sqlalchemy.orm import Session, selectinload
from app.models import (
    User, Department, Category,
    Complaint, AuditLog
)


def get_user_by_username(db: Session, username: str):
    stmt = select(User).where(
        User.username == username
    )
    return db.scalars(stmt).one_or_none()


def get_departments(db: Session):
    stmt = select(Department).order_by(
        Department.name
    )
    return db.scalars(stmt).all()


def get_categories(db: Session):
    stmt = select(Category).order_by(Category.name)
    return db.scalars(stmt).all()


def get_category_by_code(db: Session, code: str):
    stmt = select(Category).where(Category.code == code).with_for_update(read=True).execution_options(populate_existing=True)
    return db.scalars(stmt).one_or_none()


_policy_decisions = table(
    "complaint_policy_decisions",
    column("complaint_id"),
    column("queue")
)


def restricted_complaint():
    """True when the complaint's policy decision is RESTRICTED_REVIEW."""
    return exists().where(
        _policy_decisions.c.complaint_id == Complaint.id,
        _policy_decisions.c.queue == "RESTRICTED_REVIEW"
    )


def visibility_filter(user: User):
    if user.role == "admin":
        return true()

    if user.role == "citizen":
        return Complaint.citizen_id == user.id

    if user.role == "officer":
        conditions = [
            Complaint.department_id == user.department_id,
            Complaint.citizen_id.is_not(None)
        ]

        # Restricted cases are for cleared officers only. Two independent signals:
        # the policy decision (RESTRICTED_REVIEW) and Extension 02's
        # complaints.restricted flag / protected category mapping.
        if not user.restricted_clearance:
            conditions.append(~restricted_complaint())
            conditions.append(unrestricted_complaint())

        return and_(*conditions)

    return false()


def complaint_query():
    return select(Complaint).options(
        selectinload(Complaint.department),
        selectinload(Complaint.category)
    )


def get_complaints(
    db: Session,
    user: User,
    status: str | None = None,
    skip: int = 0,
    limit: int = 100
):
    stmt = complaint_query().where(
        visibility_filter(user)
    )

    if status is not None:
        stmt = stmt.where(
            Complaint.status == status
        )

    stmt = (
        stmt.order_by(Complaint.id.desc())
        .offset(skip)
        .limit(limit)
    )

    return db.scalars(stmt).all()


def get_complaint(
    db: Session,
    complaint_id: int,
    user: User,
    lock: bool = False
):
    stmt = complaint_query().where(
        Complaint.id == complaint_id,
        visibility_filter(user)
    )

    if lock:
        stmt = stmt.with_for_update()

    return db.scalars(stmt).one_or_none()


def add_complaint(db: Session, complaint: Complaint):
    db.add(complaint)
    db.flush()
    return complaint


def add_audit(
    db: Session,
    complaint_id: int,
    action: str,
    actor: str
):
    db.add(
        AuditLog(
            complaint_id=complaint_id,
            action=action,
            actor=actor
        )
    )


def get_audit_logs(db: Session, complaint_id: int):
    stmt = (
        select(AuditLog)
        .where(AuditLog.complaint_id == complaint_id)
        .order_by(AuditLog.created_at, AuditLog.id)
    )

    return db.scalars(stmt).all()


def get_overdue_complaints(
    db: Session,
    now: datetime,
    limit: int = 100
):
    stmt = (
        select(Complaint)
        .where(
            Complaint.status.not_in(("Resolved", "Closed")),
            Complaint.sla_deadline <= now,
            Complaint.escalated_at.is_(None)
        )
        .order_by(Complaint.sla_deadline, Complaint.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )

    return db.scalars(stmt).all()
