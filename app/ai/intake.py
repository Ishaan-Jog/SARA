import re
from pydantic import ValidationError
from app.ai.schemas import ComplaintDraft, ComplaintPreview
from app.schemas import ComplaintCreate


def get_missing_fields(
    draft: ComplaintDraft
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
    draft: ComplaintDraft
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