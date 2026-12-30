from functools import lru_cache
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator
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

class ComplaintDraftBase(AISchema):
    """Shared draft shape. Subclasses restrict category_code to a catalog."""
    language: Language
    title: str | None
    description: str | None
    category_code: str | None
    location: ExtractedLocation
    urgency: int | None = Field(ge=1, le=5)


class ComplaintDraft(ComplaintDraftBase):
    """Default draft limited to the six practice codes (tests, CLI demo)."""
    category_code: CategoryCode | None


@lru_cache(maxsize=16)
def draft_model_for(codes: tuple[str, ...]) -> type[ComplaintDraftBase]:
    """Draft model whose category_code may only be one of `codes`.

    Structured outputs then force the model to pick a code that the live
    catalog (and therefore POST /complaints) actually accepts.
    """
    if not codes:
        raise ValueError("The live category catalog is empty")
    return create_model(
        "ComplaintDraft",
        __base__=ComplaintDraftBase,
        intent=(Literal["REPORT", "NEEDS_DETAILS", "OFF_TOPIC"] | None, Field(default=None, exclude=True)),
        category_code=(Literal[codes] | None, ...),
    )


class ComplaintPreview(BaseModel):
    draft: ComplaintDraftBase
    missing_fields: list[str]
    validation_errors: list[str]
    ready_for_confirmation: bool
    payload: ComplaintCreate | None

class IntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=6000)
    # The newest chat message, checked on its own so an insult or an order sent
    # after a real complaint is refused instead of riding along with it.
    latest: str | None = Field(default=None, max_length=4000)

    @field_validator("text", "latest")
    @classmethod
    def postgres_text(cls, value):
        return value.replace("\x00", "\ufffd") if value is not None else value