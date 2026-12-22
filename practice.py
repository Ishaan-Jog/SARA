from typing import Literal, Self
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator, ValidationError
from enum import Enum

class Language(str, Enum):
    English = "English"
    Marathi = "Marathi"
    Hindi = "Hindi"

class Citizen(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=3, max_length=100)
    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value):
        if isinstance(value, str):
            value = value.strip().title()
        return value

    age: int = Field(ge=18, le=120)
    email: str | None = None

class Complaint(BaseModel):
    language: Language = Language.English

class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["Pending", "Resolved"]
    resolution_note: str | None = Field(min_length=3, max_length=500, default=None)

    @model_validator(mode="after")
    def validate_note(self) -> Self:
        if self.status == "Resolved" and self.resolution_note is None:
            raise ValidationError("Resolution note is required for Resolved complaints")
        return self

class SLAFactors(BaseModel):
    T: float = Field(ge=0, le=1)
    D: float = Field(ge=0, le=1)
    H: float = Field(ge=0, le=1)
    B: float = Field(ge=0, le=1)

class RiskResult(BaseModel):
    complaint_id: int = Field(gt=0)
    sla_factors: SLAFactors
    risk_score: int = Field(ge=0, le=1)

class PolicyResult(BaseModel):
    is_sensitive: bool = False
    hide_identity: bool = False
    requires_human_review: bool = False
    allowed_actions: Literal["assign", "notify", "escalate", "close", "reject"]

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if self.is_sensitive:
            if not self.requires_human_review:
                raise ValidationError("Human review is required for Sensitive complaints")
            if "close" not in self.allowed_actions or "reject" not in self.allowed_actions:
                raise ValidationError("Sensitive complaints cannot be closed or rejected")
        return self


citizen = Citizen(
    name = "Ishaan",
    age = 18,
    email = "abc@xyz.com"
)
print(citizen)

complaint = Complaint(language = Language.Marathi)
print(complaint)

resolution = Resolution(
    status = "Resolved",
    resolution_note = "Your complaint has been resolved"
)
print(resolution)