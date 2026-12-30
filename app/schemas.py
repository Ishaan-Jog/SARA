from datetime import datetime
from enum import Enum
from typing import Self
from pydantic import (
    BaseModel, ConfigDict, Field,
    model_validator
)


# Longest complaint a citizen can send (about two pages); the chat shows the limit.
DESCRIPTION_MAX = 4000

class Role(str, Enum):
    CITIZEN = "citizen"
    OFFICER = "officer"
    ADMIN = "admin"


class ComplaintStatus(str, Enum):
    PENDING = "Pending"
    ASSIGNED = "Assigned"
    IN_PROGRESS = "In Progress"
    RESOLVED = "Resolved"
    REOPENED = "Reopened"
    CLOSED = "Closed"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=100,
        pattern=r"^[a-z0-9_.-]+$"
    )

    password: str = Field(
        min_length=1,
        max_length=128
    )


class RegisterRequest(LoginRequest):
    password: str = Field(
        min_length=12,
        max_length=128
    )


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: Role
    department_id: int | None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Location(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    locality: str = Field(min_length=2, max_length=100)
    taluka: str = Field(min_length=2, max_length=100)

    pincode: str | None = Field(
        default=None,
        pattern=r"^[1-9][0-9]{5}$"
    )


class ComplaintBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    title: str = Field(min_length=5, max_length=100)

    # The citizen's own words: any genuine length ("पाणी नाही" is a complaint).
    description: str = Field(
        min_length=1,
        max_length=DESCRIPTION_MAX
    )

    location: Location

    urgency: int = Field(
        default=3, ge=1, le=5, strict=True
    )


class ComplaintCreate(ComplaintBase):
    category_code: str = Field(
        min_length=1,
        max_length=50
    )
    ai_formatted_description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)

    # Optional intake signals. They can only make the policy decision MORE
    # conservative (human review), never grant extra permissions.
    intake_confidence: float | None = Field(
        default=None, ge=0, le=1
    )

    intake_sensitive_hint: bool = False


class ComplaintResponse(ComplaintBase):
    id: int
    category_code: str | None
    department: str
    status: ComplaintStatus
    created_at: datetime
    sla_deadline: datetime | None
    resolved_at: datetime | None
    escalated_at: datetime | None
    resolution_note: str | None
    # Extension 01: the policy version applied and the questions still unanswered.
    policy_version: str | None = None
    missing_fields: list[str] = []
    answers: dict = {}
    ai_formatted_description: str | None = None


class StatusUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    status: ComplaintStatus

    resolution_note: str | None = Field(
        default=None,
        min_length=10,
        max_length=1000
    )

    @model_validator(mode="after")
    def validate_resolution(self) -> Self:

        if self.status == ComplaintStatus.RESOLVED:
            if self.resolution_note is None:
                raise ValueError(
                    "Resolution note is required"
                )

        elif self.resolution_note is not None:
            raise ValueError(
                "Resolution note is allowed only when resolving"
            )

        return self


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sla_hours: int


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    department_id: int
    sla_hours: int


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    actor: str
    created_at: datetime
