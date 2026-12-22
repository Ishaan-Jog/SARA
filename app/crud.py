from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from models import Complaint, Department, AuditLog
from schemas import (
    ComplaintCreate,
    ComplaintUpdate,
    ComplaintStatus
)

class DepartmentNotFound(Exception):
    pass

class ComplaintNotFound(Exception):
    pass

def get_departments(db: Session):
    stmt = select(Department).order_by(Department.id)
    return db.scalars(stmt).all()

def get_department_by_name(db: Session, name: str):
    stmt = select(Department).where(Department.name == name)
    return db.scalars(stmt).one_or_none()

def get_complaints(
        db: Session,
        status: ComplaintStatus | None = None,
        department: Department | None = None,
        skip: int = 0,
        limit: int = 100
):
    stmt = select(Complaint).options(selectinload(Complaint.department))

    if status is not None:
        stmt = stmt.where(Complaint.status == status)

    if department is not None:
        stmt = stmt.join(Complaint.department).where(Complaint.department == department)

    stmt = stmt.order_by(Complaint.id.desc()).offset(skip).limit(limit)
    return db.scalars(stmt).all()

def get_complaint_by_id(db: Session, complaint_id: int):
    stmt = select(Complaint).options(selectinload(Complaint.department)).where(Complaint.id == complaint_id)
    return db.scalars(stmt).one_or_none()

def create_complaint(db: Session, data: ComplaintCreate):
    department = get_department_by_name(db, data.department)
    if department is None:
        raise DepartmentNotFound("Department not found")

    complaint = Complaint(
        title = data.title,
        description = data.description,
        department = department,
        locality = data.location.locality,
        taluka = data.location.taluka,
        pincode = data.location.pincode,
        urgency = data.urgency
    )

    db.add(complaint)
    db.flush()
    db.add(AuditLog(
        complaint_id = complaint.id,
        action = "Complaint registered",
        actor = "DEMO_SYSTEM"
    ))

    return complaint

def update_complaint(db: Session, complaint_id: int, data: ComplaintUpdate):
    complaint = db.get(Complaint, complaint_id, with_for_update=True)
    if complaint is None:
        raise ComplaintNotFound("Complaint not found")

    updates = data.model_dump(exclude_unset=True, mode="json")
    changes = []

    for field, value in updates.items():
        old_value = getattr(complaint, field)

        if old_value != value:
            setattr(complaint, field, value)
            changes.append(f"{field}: {old_value} -> {value}")

    if changes:
        db.add(AuditLog(
            complaint_id = complaint.id,
            action = "; ".join(changes),
            actor = "DEMO_SYSTEM"
        ))
    db.flush()

    return complaint

def get_audit_logs(db: Session, complaint_id: int):
    stmt = select(AuditLog).where(AuditLog.complaint_id == complaint_id).order_by(AuditLog.created_at, AuditLog.id)
    return db.scalars(stmt).all()