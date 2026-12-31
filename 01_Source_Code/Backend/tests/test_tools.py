import json

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.ai.assistant import (
    run_assistant,
    MAX_TOOL_CALLS
)

from app.ai.llm import LLMError

from app.ai.tool_executor import (
    execute_tool,
    ReadOnlyTools
)


def test_valid_tool_call():

    executor = Mock(spec=ReadOnlyTools)

    executor.get_complaint_status.return_value = {
        "ok": True,
        "complaint": {
            "complaint_id": 25,
            "status": "In Progress"
        }
    }

    result = execute_tool(
        name="get_complaint_status",
        arguments='{"complaint_id": 25}',
        executor=executor
    )

    assert result["ok"] is True

    executor.get_complaint_status.assert_called_once_with(
        complaint_id=25
    )


@pytest.mark.parametrize(
    "name, arguments",
    [
        (
            "get_complaint_status",
            '{"complaint_id": "25"}'
        ),
        (
            "get_complaint_status",
            '{"complaint_id": -1}'
        ),
        (
            "get_complaint_status",
            '{"complaint_id": 25, "citizen_id": 10}'
        ),
        (
            "list_my_complaints",
            '{"limit": 1000}'
        ),
        (
            "list_categories",
            "invalid json"
        )
    ]
)
def test_invalid_tool_arguments(
    name,
    arguments
):

    executor = Mock(spec=ReadOnlyTools)

    result = execute_tool(
        name=name,
        arguments=arguments,
        executor=executor
    )

    assert result["ok"] is False

    assert result["error"] == "Invalid tool arguments."

    executor.get_complaint_status.assert_not_called()
    executor.list_my_complaints.assert_not_called()
    executor.list_categories.assert_not_called()


def test_unknown_tool():

    executor = Mock(spec=ReadOnlyTools)

    result = execute_tool(
        name="delete_complaint",
        arguments='{"complaint_id": 25}',
        executor=executor
    )

    assert result["ok"] is False

    assert result["error"] == "Unknown or unavailable tool."

    assert executor.mock_calls == []


def test_assistant_tool_call_loop():

    client = Mock()

    executor = Mock(spec=ReadOnlyTools)

    executor.get_complaint_status.return_value = {
        "ok": True,
        "complaint": {
            "complaint_id": 25,
            "status": "In Progress"
        }
    }


    tool_call = SimpleNamespace(
        type="function_call",
        name="get_complaint_status",
        arguments='{"complaint_id": 25}',
        call_id="call_001"
    )


    first_response = SimpleNamespace(
        status="completed",
        output=[tool_call],
        output_text=""
    )


    second_response = SimpleNamespace(
        status="completed",
        output=[],
        output_text=(
            "Your complaint is currently in progress."
        )
    )


    client.responses.create.side_effect = [
        first_response,
        second_response
    ]


    response = run_assistant(
        message="What is the status of complaint 25?",
        client=client,
        model="gpt-6-luna",
        executor=executor
    )


    assert response.answer == (
        "Your complaint is currently in progress."
    )

    assert len(response.tool_results) == 1

    assert response.tool_results[0].name == (
        "get_complaint_status"
    )

    assert client.responses.create.call_count == 2

    executor.get_complaint_status.assert_called_once_with(
        complaint_id=25
    )


    second_request = (
        client.responses.create.call_args_list[1].kwargs
    )

    history = second_request["input"]

    assert history[-2] == tool_call

    tool_output = history[-1]

    assert tool_output["type"] == "function_call_output"

    assert tool_output["call_id"] == "call_001"

    assert json.loads(tool_output["output"]) == {
        "ok": True,
        "complaint": {
            "complaint_id": 25,
            "status": "In Progress"
        }
    }


def test_assistant_without_tools():

    client = Mock()

    executor = Mock(spec=ReadOnlyTools)

    client.responses.create.return_value = SimpleNamespace(
        status="completed",
        output=[],
        output_text="SLA means Service Level Agreement."
    )

    response = run_assistant(
        message="What is SLA?",
        client=client,
        model="gpt-6-luna",
        executor=executor
    )

    assert response.answer == (
        "SLA means Service Level Agreement."
    )

    assert response.tool_results == []

    client.responses.create.assert_called_once()

    assert executor.mock_calls == []


def test_assistant_tool_limit():

    client = Mock()

    executor = Mock(spec=ReadOnlyTools)

    executor.list_categories.return_value = {
        "ok": True,
        "categories": []
    }

    client.responses.create.return_value = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name="list_categories",
                arguments="{}",
                call_id="call_001"
            )
        ],
        output_text=""
    )

    with pytest.raises(
        LLMError,
        match="Maximum tool-call limit"
    ):

        run_assistant(
            message="List all categories.",
            client=client,
            model="gpt-6-luna",
            executor=executor
        )

    assert (
        executor.list_categories.call_count
        == MAX_TOOL_CALLS
    )

    assert (
        client.responses.create.call_count
        == MAX_TOOL_CALLS + 1
    )


def test_assistant_incomplete_response():

    client = Mock()

    executor = Mock(spec=ReadOnlyTools)

    client.responses.create.return_value = SimpleNamespace(
        status="incomplete",
        output=[],
        output_text=""
    )

    with pytest.raises(LLMError):

        run_assistant(
            message="Show my complaint status.",
            client=client,
            model="gpt-6-luna",
            executor=executor
        )

    assert executor.mock_calls == []