from pydantic import BaseModel, Field, field_validator, ValidationError, model_validator
from pydantic import ConfigDict
from enum import Enum
from datetime import datetime

class Citizen(BaseModel):
    name: str
    phone: str

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value):
        if len(value) != 10 or not value.isascii() or not value.isdigit():
            raise ValidationError("Invalid phone number as per Indian format")
        if value[0] not in "6789":
            raise ValidationError("Invalid phone number as per Indian format")
        return value

class ComplaintStatus(str, Enum):
    PENDING = "Pending"
    ASSIGNED = "Assigned"
    IN_PROGRESS = "In Progress"
    RESOLVED = "Resolved"
    REJECTED = "Rejected"
    REOPENED = "Re-opened"

class Location(BaseModel):
    coord_x: float = 0.0
    coord_y: float = 0.0
    locality: str
    taluka: str
    pincode: str | None = Field(default=None, pattern=r"^[1-9][0-9]{5}$")

class ComplaintCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    title: str = Field(min_length=5, max_length=100)
    description: str | None = Field(max_length=500, default=None)
    department: str = Field(min_length=1, max_length=100)
    location: Location
    urgency: int = Field(strict=True, default=3, ge=1, le=5)

class ComplaintResponse(ComplaintCreate):
    complaint_id: int
    status: ComplaintStatus = ComplaintStatus.PENDING
    created_at: datetime

class ComplaintUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urgency: int | None = Field(strict=True, default=None, ge=1, le=5)
    status: ComplaintStatus | None = None

    @field_validator("status", "urgency")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValidationError("Field cannot be null")
        return value

class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sla_hours: int

class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    actor: str
    created_at: datetime
