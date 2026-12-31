from datetime import date
from typing import Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator
)

Priority = Literal[
    "LOW",
    "MEDIUM",
    "HIGH",
    "CRITICAL"
]

HistoricalStatus = Literal[
    "Submitted",
    "In Progress",
    "Resolved",
    "Closed"
]

ResolutionActor = Literal[
    "HUMAN_OFFICER",
    "AI_SYSTEM_DEMO",
    "NOT_RESOLVED"
]


class CSVRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )


class DepartmentRecord(CSVRecord):
    department_id: str = Field(min_length=1)
    department_name: str
    service_scope: str
    jurisdiction_type: str
    jurisdiction_mapping: str
    contact_email_demo: str
    contact_channel: str
    mock_webhook_id: str
    is_real_contact: Literal[False]
    notes: str

    @field_validator(
        "is_real_contact",
        mode="before"
    )
    @classmethod
    def parse_not_real(cls, value):

        if value is False or value == "False":
            return False

        raise ValueError(
            "Only mock contacts are allowed"
        )


class CategoryRecord(CSVRecord):
    category_id: str = Field(min_length=1)
    category: str
    subcategory: str

    responsible_department_id: str
    responsible_department: str
    default_assignee: str

    sla_days: int = Field(gt=0)

    sensitive: bool
    identity_hiding: bool

    default_priority: Priority
    auto_resolution_allowed: bool
    policy_note: str

    @model_validator(mode="after")
    def validate_policy(self):

        if (
            self.sensitive or self.identity_hiding
        ) and self.auto_resolution_allowed:

            raise ValueError(
                "Restricted categories cannot allow "
                "automatic resolution"
            )

        return self


class GrievanceRecord(CSVRecord):

    grievance_id: str = Field(min_length=1)

    complaint_text: str = Field(
        min_length=1,
        max_length=3000
    )

    category_id: str
    category: str
    subcategory: str
    department_id: str

    broad_location_taluka: str
    broad_location_locality: str

    submission_date: date
    resolution_date: date | None

    status: HistoricalStatus

    resolution_text: str
    citizen_feedback: str

    priority: Priority
    sla_days: int = Field(gt=0)

    sensitive: bool
    identity_hiding: bool

    resolution_actor: ResolutionActor
    ai_auto_closed: bool

    data_origin: Literal["SYNTHETIC_DEMO"]

    @field_validator(
        "resolution_date",
        mode="before"
    )
    @classmethod
    def parse_empty_date(cls, value):

        if value == "":
            return None

        return value

    @model_validator(mode="after")
    def validate_resolution(self):

        resolved = self.status in {
            "Resolved",
            "Closed"
        }

        if resolved:

            if (
                self.resolution_date is None
                or not self.resolution_text
            ):
                raise ValueError(
                    "Resolved cases require "
                    "resolution information"
                )

            if self.resolution_actor == "NOT_RESOLVED":
                raise ValueError(
                    "Invalid resolution actor"
                )

        elif self.resolution_date is not None:

            raise ValueError(
                "Unresolved case has a resolution date"
            )

        if (
            self.resolution_date is not None
            and self.resolution_date < self.submission_date
        ):
            raise ValueError(
                "Resolution precedes submission"
            )

        return self