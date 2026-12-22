from app.database import SessionLocal
from app.models import Department, Complaint, AuditLog
from sqlalchemy import select

def insert_():
    with SessionLocal.begin() as session:
        department = session.scalars(
            select(Department).where(Department.name == "Sanitation")
        ).one()

        complaint = Complaint(
            title="Blocked drainage",
            description="Drainage system blocked near the main road.",
            department_id=department.id,
            locality="Nigdi",
            taluka="Haveli",
            urgency=4
        )
        session.add(complaint)
        session.flush()

        log = AuditLog(
            complaint_id=complaint.id,
            action="Complaint registered",
            actor="AI_SYSTEM"
        )
        session.add(log)
        print("Complaint added; transaction successful")

def update():
    with SessionLocal() as session:
        complaint = session.get(Complaint, 2)
        if complaint is None:
            print("No complaint")
        else:
            complaint.status = "In Progress"
            session.commit()
            session.refresh(complaint)
            print(complaint.id, complaint.status)

def delete():
    with SessionLocal() as session:
        complaint = session.get(Complaint, 5)
        if complaint is not None:
            session.delete(complaint)
            session.commit()

def all_dept_complaints():
    with SessionLocal() as session:
        department = session.get(Department, 1)
        if department is not None:
            print("Department:", department.name)
            for c in department.complaints:
                print(c.id, c.title, c.status)

def exc_handling():
    # try:
    #     with SessionLocal() as session:
    #         complaint = session.get(Complaint, 1)
    #         if complaint is None:
    #             raise ValueError("No complaint")
    #
    #         complaint.status = "Assigned"
    #         log = AuditLog(
    #             complaint_id = complaint.id,
    #             action = "Complaint assigned",
    #             actor = "AI_SYSTEM"
    #         )
    #         session.add(log)
    #         session.commit()
    #         print("Transaction successful")
    # except (SQLAlchemyError, ValueError) as e:
    #     session.rollback()
    #     print("Transaction failed:", e)

    with SessionLocal.begin() as session:
        complaint = session.get(Complaint, 1)
        if complaint is None:
            raise ValueError("No complaint")

        complaint.status = "Assigned"
        log = AuditLog(
            complaint_id=complaint.id,
            action="Complaint assigned",
            actor="AI_SYSTEM"
        )
        session.add(log)
        session.commit()
        print("Transaction successful")

with SessionLocal.begin() as session:
    complaint = session.get(Complaint, 3)
    if complaint is not None:
        complaint.status = "Resolved"
        session.flush()

        log = AuditLog(
            complaint_id = complaint.id,
            action = "Complaint resolved",
            actor = "OFFICER_01"
        )
        session.add(log)
        print("Transaction successful")