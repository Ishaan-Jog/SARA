from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.ai.llm import summarize_complaint, LLMError
from app.ai.prompts import COMPLAINT_SUMMARY_PROMPT


def test_complaint_summary():

    mock_client = Mock()

    mock_client.responses.create.return_value = SimpleNamespace(
        status="completed",
        output_text="A water pipeline has burst in Pimpri."
    )

    result = summarize_complaint(
        complaint="पिंपरीमध्ये पाण्याची पाइपलाइन फुटली आहे.",
        client=mock_client,
        model="gpt-6-luna"
    )

    assert result == "A water pipeline has burst in Pimpri."

    mock_client.responses.create.assert_called_once_with(
        model="gpt-6-luna",
        instructions=COMPLAINT_SUMMARY_PROMPT,
        input="पिंपरीमध्ये पाण्याची पाइपलाइन फुटली आहे.",
        reasoning={"effort": "none"},
        max_output_tokens=200,
        store=False
    )


def test_empty_complaint():

    mock_client = Mock()

    with pytest.raises(ValueError):
        summarize_complaint(
            complaint="",
            client=mock_client,
            model="gpt-6-luna"
        )

    mock_client.responses.create.assert_not_called()


def test_incomplete_response():

    mock_client = Mock()

    mock_client.responses.create.return_value = SimpleNamespace(
        status="incomplete",
        output_text="A water pipeline..."
    )

    with pytest.raises(LLMError):
        summarize_complaint(
            complaint="Water leakage in Pimpri.",
            client=mock_client,
            model="gpt-6-luna"
        )


def test_empty_model_response():

    mock_client = Mock()

    mock_client.responses.create.return_value = SimpleNamespace(
        status="completed",
        output_text=""
    )

    with pytest.raises(LLMError):
        summarize_complaint(
            complaint="Water leakage in Pimpri.",
            client=mock_client,
            model="gpt-6-luna"
        )