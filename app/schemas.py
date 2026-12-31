from datetime import datetime
from enum import Enum
import unicodedata
from app.transcription import transcribe, english_title
from typing import Literal, Self
from pydantic import (
    BaseModel, ConfigDict, Field, field_validator,
    model_validator
)


# Longest complaint a citizen can send (about two pages); the chat shows the limit.
DESCRIPTION_MAX = 4000


def _english_only(value: str) -> str:
    if not value.isascii():
        raise ValueError("must use English characters only")
    return value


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


Language = Literal["en", "mr", "hi"]


class LanguageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preferred_language: Language


class RegisterRequest(LoginRequest):
    preferred_language: Language = "en"  # Older API clients omit the field.
    password: str = Field(
        min_length=12,
        max_length=128
    )


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    preferred_language: Language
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

    @field_validator("locality", "taluka", mode="before")
    @classmethod
    def english_place_names(cls, value):
        return transcribe(value) if isinstance(value, str) and len(value) <= 100 else value

    @field_validator("pincode", mode="before")
    @classmethod
    def normalize_digits(cls, value):
        if isinstance(value, str):
            return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
        return value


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
    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value):
        return english_title(value) if isinstance(value, str) and len(value) <= 100 else value


    category_code: str = Field(
        min_length=1,
        max_length=50
    )
    ai_formatted_description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)

    @field_validator("category_code", "ai_formatted_description")
    @classmethod
    def english_complaint_fields(cls, value: str | None) -> str | None:
        return _english_only(value) if value is not None else None

    # Optional intake signals. They can only make the policy decision MORE
    # conservative (human review), never grant extra permissions.
    intake_confidence: float | None = Field(
        default=None, ge=0, le=1
    )

    intake_sensitive_hint: bool = False


class ComplaintResponse(ComplaintBase):
    id: int
    registration_number: str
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

    @field_validator("resolution_note")
    @classmethod
    def english_resolution_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        result = transcribe(value)
        if not 10 <= len(result) <= 1000:
            raise ValueError("Check resolution note length")
        return result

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
