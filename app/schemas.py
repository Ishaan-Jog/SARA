from datetime import datetime
from enum import Enum
import re
import unicodedata
from app.transcription import transcribe, english_title
from typing import Annotated, Literal, Self
from pydantic import (
    AfterValidator, BaseModel, ConfigDict, EmailStr, Field, field_validator,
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


Username = Annotated[str, Field(min_length=3, max_length=100, pattern=r"^[a-z0-9_.-]+$")]


def clean_name(value: str) -> str:
    if not any(c.isalpha() for c in value) or any(
        unicodedata.category(c) == "Cc" or c in "<>" for c in value
    ):
        raise ValueError("Enter a valid name")
    return " ".join(value.split())


def clean_phone(value: str) -> str:
    digits = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
    number = re.sub(r"[ ()-]", "", digits)
    if not re.fullmatch(r"(?:[0-9]{10}|\+[1-9][0-9]{7,14})", number):
        raise ValueError("Use ten digits or an international number with +")
    return number


Name = Annotated[str, Field(max_length=120), AfterValidator(clean_name)]
Phone = Annotated[str, Field(max_length=32), AfterValidator(clean_phone)]
Email = Annotated[EmailStr, Field(max_length=254)]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Username

    password: str = Field(
        min_length=1,
        max_length=128
    )


Language = Literal["en", "mr", "hi"]


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Username | None = None
    name: Name | None = None
    phone: Phone | None = None
    email: Email | None = None
    preferred_language: Language | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set - {"email"}
        ):
            raise ValueError("Only email may be cleared")
        return self


class AccountCredentials(LoginRequest):
    preferred_language: Language = "en"  # Older API clients omit the field.
    password: str = Field(
        min_length=12,
        max_length=128
    )


class RegisterRequest(AccountCredentials):
    name: Name
    phone: Phone
    email: Email | None = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    name: str | None
    phone: str | None
    email: str | None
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


class CitizenContact(BaseModel):
    id: int
    name: str | None
    phone: str | None


class ComplaintResponse(ComplaintBase):
    citizen: CitizenContact | None = Field(default=None, exclude_if=lambda v: v is None)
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

    # Any non-empty note (decided 30 Dec: "Fixed" is a valid note).
    resolution_note: str | None = Field(
        default=None,
        min_length=1,
        max_length=1000
    )

    @field_validator("resolution_note")
    @classmethod
    def english_resolution_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        result = transcribe(value)
        # Any non-empty note (decided 30 Dec: "Fixed" is a valid note).
        if not 1 <= len(result.strip()) <= 1000:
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
