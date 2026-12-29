from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas import ComplaintCreate

CategoryCode = Literal[
    "water_leakage",
    "low_water_pressure",
    "streetlight",
    "pothole",
    "garbage",
    "drainage"
]

Language = Literal[
    "english", "marathi", "hindi", "mixed", "unknown"
]

class AISchema(BaseModel):
    model_config = ConfigDict(
        extra = "forbid",
        strict = True,
        str_strip_whitespace = True
    )

class ExtractedLocation(AISchema):
    locality: str | None
    taluka: str | None
    pincode: str | None = Field(description="Pincode of the location")

class ComplaintDraft(AISchema):
    language: Language
    title: str | None
    description: str | None
    category_code: CategoryCode | None
    location: ExtractedLocation
    urgency: int | None = Field(ge=1, le=5)

class ComplaintPreview(BaseModel):
    draft: ComplaintDraft
    missing_fields: list[str]
    validation_errors: list[str]
    ready_for_confirmation: bool
    payload: ComplaintCreate | None

class IntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=3000)

    @field_validator("text")
    @classmethod
    def postgres_text(cls, value):
        return value.replace("\x00", "\ufffd")