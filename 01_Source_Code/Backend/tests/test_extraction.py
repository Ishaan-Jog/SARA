from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pydantic import ValidationError

from app.ai.schemas import ComplaintDraft
from app.ai.extraction import extract_complaint
from app.ai.intake import (
    get_missing_fields,
    build_preview
)
from app.ai.llm import LLMError


@pytest.fixture
def complete_data():

    return {
        "language": "marathi",
        "title": "Water pipeline leakage",
        "description": (
            "A water pipeline has burst near the road "
            "in Pimpri, causing water wastage."
        ),
        "category_code": "water_leakage",
        "location": {
            "locality": "Pimpri",
            "taluka": "Haveli",
            "pincode": "411018"
        },
        "urgency": 4
    }


def test_valid_draft(complete_data):

    draft = ComplaintDraft.model_validate(
        complete_data
    )

    assert draft.category_code == "water_leakage"
    assert draft.location.locality == "Pimpri"
    assert draft.urgency == 4


def test_invalid_category(complete_data):

    complete_data["category_code"] = "invalid_category"

    with pytest.raises(ValidationError):

        ComplaintDraft.model_validate(
            complete_data
        )


def test_invalid_urgency(complete_data):

    complete_data["urgency"] = 10

    with pytest.raises(ValidationError):

        ComplaintDraft.model_validate(
            complete_data
        )


def test_missing_fields(complete_data):

    complete_data["location"]["taluka"] = None

    complete_data["location"]["pincode"] = None

    complete_data["urgency"] = None

    draft = ComplaintDraft.model_validate(
        complete_data
    )

    missing = get_missing_fields(draft)

    assert missing == [
        "location.taluka",
        "location.pincode",
        "urgency"
    ]

    preview = build_preview(draft)

    assert preview.ready_for_confirmation is False
    assert preview.payload is None


def test_complete_preview(complete_data):

    draft = ComplaintDraft.model_validate(
        complete_data
    )

    preview = build_preview(draft)

    assert preview.ready_for_confirmation is True

    assert preview.missing_fields == []

    assert preview.validation_errors == []

    assert preview.payload is not None

    assert preview.payload.urgency == 4

    assert (
        preview.payload.category_code
        == "water_leakage"
    )


def test_invalid_pincode(complete_data):

    complete_data["location"]["pincode"] = "ABC123"

    draft = ComplaintDraft.model_validate(
        complete_data
    )

    preview = build_preview(draft)

    assert preview.ready_for_confirmation is False

    assert len(preview.validation_errors) > 0

    assert preview.payload is None


def test_extract_complaint(complete_data):

    expected_draft = ComplaintDraft.model_validate(
        complete_data
    )

    mock_client = Mock()

    mock_client.responses.parse.return_value = (
        SimpleNamespace(
            status="completed",
            output=[],
            output_parsed=expected_draft
        )
    )

    draft = extract_complaint(
        text="पिंपरीमध्ये पाण्याची पाइपलाइन फुटली आहे.",
        client=mock_client,
        model="gpt-6-luna"
    )

    assert draft == expected_draft

    mock_client.responses.parse.assert_called_once()

    arguments = (
        mock_client.responses.parse.call_args.kwargs
    )

    assert arguments["text_format"] is ComplaintDraft

    assert arguments["store"] is False


def test_incomplete_extraction():

    mock_client = Mock()

    mock_client.responses.parse.return_value = (
        SimpleNamespace(
            status="incomplete",
            output=[],
            output_parsed=None
        )
    )

    with pytest.raises(LLMError):

        extract_complaint(
            text="Broken streetlight.",
            client=mock_client,
            model="gpt-6-luna"
        )


def test_model_refusal():

    mock_client = Mock()

    refusal = SimpleNamespace(
        type="refusal"
    )

    message = SimpleNamespace(
        type="message",
        content=[refusal]
    )

    mock_client.responses.parse.return_value = (
        SimpleNamespace(
            status="completed",
            output=[message],
            output_parsed=None
        )
    )

    with pytest.raises(LLMError, match="refused"):

        extract_complaint(
            text="Example fictional complaint.",
            client=mock_client,
            model="gpt-6-luna"
        )