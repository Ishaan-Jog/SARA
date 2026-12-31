import re
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.ai.schemas import ComplaintDraftBase, ComplaintPreview
from app.models import Category
from app.schemas import ComplaintCreate


def load_intake_categories(
    db: Session
) -> list[tuple[str, str]]:
    """(code, label) pairs the citizen may submit, from the live catalog.

    After `python -m app.catalog_sync` the official categories (code equal to
    the official ID, e.g. C003) are offered alone, so the model never has to
    choose between a practice code and its official twin. Before syncing,
    every live category is offered.
    """
    categories = db.scalars(
        select(Category).order_by(Category.code)
    ).all()

    official = [
        c for c in categories
        if c.external_category_id and c.code == c.external_category_id
    ]

    chosen = official or list(categories)

    return [(c.code, c.name) for c in chosen]


def get_missing_fields(
    draft: ComplaintDraftBase
) -> list[str]:
    fields = {
        "title": draft.title,
        "description": draft.description,
        "category_code": draft.category_code,
        "location.locality": draft.location.locality,
        "location.taluka": draft.location.taluka,
        "location.pincode": draft.location.pincode,
        "urgency": draft.urgency
    }

    missing_fields = []

    for field_name, value in fields.items():
        if value is None:
            missing_fields.append(field_name)
        elif isinstance(value, str) and not value.strip():
            missing_fields.append(field_name)
    return missing_fields


def build_preview(
    draft: ComplaintDraftBase
) -> ComplaintPreview:
    missing_fields = get_missing_fields(draft)
    validation_errors = []
    payload = None
    pincode = draft.location.pincode

    if (
        pincode
        and not re.fullmatch(r"[1-9][0-9]{5}", pincode)
    ):
        validation_errors.append(
            "location.pincode: Must be a valid six-digit PIN format."
        )

    if not missing_fields and not validation_errors:
        try:
            payload = ComplaintCreate.model_validate(
                draft.model_dump(
                    exclude={"language"}
                )
            )

        except ValidationError as exc:
            for error in exc.errors():
                field = ".".join(
                    str(part) for part in error["loc"]
                )
                validation_errors.append(
                    f"{field}: {error['msg']}"
                )

    ready = (
        not missing_fields
        and not validation_errors
        and payload is not None
    )

    return ComplaintPreview(
        draft=draft,
        missing_fields=missing_fields,
        validation_errors=validation_errors,
        ready_for_confirmation=ready,
        payload=payload
    )