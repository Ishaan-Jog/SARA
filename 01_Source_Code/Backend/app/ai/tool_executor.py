import json
from typing import Any
from app.authorization import decide, unrestricted_complaint
from app.ai.guard import event, safe_output
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Complaint, Department, Category, User
from app.ai.tools import (
    ComplaintStatusArguments,
    ListComplaintsArguments,
    EmptyArguments, DepartmentInfoArguments
)

class ReadOnlyTools:
    def __init__(
        self,
        db: Session,
        user: User
    ):
        if user.role != "citizen":
            raise PermissionError(
                "Only citizens can use these tools."
            )

        self.db = db
        self.citizen_id = user.id


    def complaint_query(self):
        return (
            select(
                Complaint.id.label("complaint_id"),
                Complaint.status,
                Complaint.urgency,
                Complaint.sla_deadline,
                Department.name.label("department")
            )
            .select_from(Complaint)
            .join(
                Department,
                Complaint.department_id == Department.id
            )
            .where(
                Complaint.citizen_id == self.citizen_id,
                unrestricted_complaint()
            )
        )


    @staticmethod
    def serialize_complaint(row) -> dict:
        return {
            "complaint_id": row["complaint_id"],
            "status": row["status"],
            "urgency": row["urgency"],
            "department": row["department"],
            "sla_deadline": (
                row["sla_deadline"].isoformat()
                if row["sla_deadline"] is not None
                else None
            )
        }


    def get_complaint_status(
        self,
        complaint_id: int
    ) -> dict:
        statement = self.complaint_query().where(
            Complaint.id == complaint_id
        )

        row = (
            self.db.execute(statement)
            .mappings()
            .one_or_none()
        )

        if row is None:
            return {
                "ok": False,
                "error": "Complaint not found or unavailable."
            }

        return {
            "ok": True,
            "complaint": self.serialize_complaint(row)
        }


    def list_my_complaints(
        self,
        limit: int
    ) -> dict:

        statement = (
            self.complaint_query()
            .order_by(
                Complaint.created_at.desc(),
                Complaint.id.desc()
            )
            .limit(limit)
        )

        rows = (
            self.db.execute(statement)
            .mappings()
            .all()
        )

        return {
            "ok": True,
            "complaints": [
                self.serialize_complaint(row)
                for row in rows
            ]
        }


    def list_categories(self) -> dict:
        statement = (
            select(
                Category.code,
                Category.name,
                Department.name.label("department"),
                Category.sla_hours
            )
            .select_from(Category)
            .join(
                Department,
                Category.department_id == Department.id
            )
            .order_by(Category.code)
            .limit(50)
        )

        rows = (
            self.db.execute(statement)
            .mappings()
            .all()
        )

        return {
            "ok": True,
            "categories": [
                dict(row)
                for row in rows
            ]
        }


    def get_department_info(self, department_name: str) -> dict:
        statement = (
            select(
                Department.name.label("department"),
                Category.code.label("category_code"),
                Category.name.label("category_name")
            )
            .select_from(Department)
            .join(
                Category,
                Department.id == Category.department_id
            )
            .where(
                Department.name == department_name
            )
        )

        rows = (
            self.db.execute(statement)
            .mappings()
            .all()
        )

        if not rows:
            return {"ok": False, "error": "Department unavailable."}
        return {
            "ok": True,
            "department": {
                "name": rows[0]["department"],
                "categories": list({
                    row["category_code"]
                    for row in rows
                })
            }
        }



ARGUMENTS = {
    "get_complaint_status": ComplaintStatusArguments,
    "list_my_complaints": ListComplaintsArguments,
    "list_categories": EmptyArguments,
    "get_department_info": DepartmentInfoArguments,
}


def record_denial(executor, code, action="unknown", source="TOOL_CALL"):
    db = getattr(executor, "db", None)
    if isinstance(db, Session):
        event(db, code, actor=executor.citizen_id, source=source, action=action)


def unique_keys(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate key")
    return dict(pairs)


def execute_tool(name: str, arguments: str, executor: ReadOnlyTools) -> dict[str, Any]:
    db = getattr(executor, "db", None)
    role = "citizen"  # ReadOnlyTools constructor admits only citizens.
    if isinstance(db, Session):
        role = db.scalar(select(User.role).where(
            User.id == executor.citizen_id, User.is_active.is_(True)
        ).with_for_update(read=True))
    decision = decide(role or "", name if isinstance(name, str) else "")
    if not decision.allowed or name not in ARGUMENTS:
        record_denial(executor, decision.reason_code, decision.action)
        return {"ok": False, "error": "Unknown or unavailable tool."}
    try:
        if not isinstance(arguments, str) or len(arguments) > 2000:
            raise ValueError
        raw = json.loads(arguments, object_pairs_hook=unique_keys)
        args = ARGUMENTS[name].model_validate(raw)
        if isinstance(args, DepartmentInfoArguments) and not safe_output(args.department_name):
            raise ValueError
    except (ValueError, RecursionError):
        record_denial(executor, "INVALID_TOOL_ARGUMENT", name)
        return {"ok": False, "error": "Invalid tool arguments."}
    # The dispatch name must exist in both the published registry and schema map.
    result = getattr(executor, name)(**args.model_dump())
    if not result["ok"]:
        record_denial(executor, "RESOURCE_UNAVAILABLE", name)
    return result
