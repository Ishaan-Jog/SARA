from typing import Any
from pydantic import ValidationError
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
                Complaint.citizen_id == self.citizen_id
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


def execute_tool(
    name: str,
    arguments: str,
    executor: ReadOnlyTools
) -> dict[str, Any]:

    if len(arguments) > 2000:
        return {
            "ok": False,
            "error": "Tool arguments are too large."
        }

    try:
        if name == "get_complaint_status":
            args = (
                ComplaintStatusArguments.model_validate_json(
                    arguments
                )
            )

            return executor.get_complaint_status(
                complaint_id=args.complaint_id
            )

        elif name == "list_my_complaints":
            args = (
                ListComplaintsArguments.model_validate_json(
                    arguments
                )
            )

            return executor.list_my_complaints(
                limit=args.limit
            )

        elif name == "list_categories":
            EmptyArguments.model_validate_json(
                arguments
            )

            return executor.list_categories()

        elif name == "get_department_info":
            args = DepartmentInfoArguments.model_validate_json(arguments)
            return executor.get_department_info(department_name=args.department_name)

        else:
            return {
                "ok": False,
                "error": "Unknown or unavailable tool."
            }

    except ValidationError:
        return {
            "ok": False,
            "error": "Invalid tool arguments."
        }