import json
from typing import Any
from openai import OpenAI, APIError
from pydantic import BaseModel, ConfigDict, Field
from app.ai.llm import LLMError
from app.ai.prompts import CITIZEN_ASSISTANT_PROMPT
from app.ai.tools import TOOL_DEFINITIONS
from app.ai.tool_executor import (
    ReadOnlyTools,
    execute_tool
)

MAX_TOOL_CALLS = 4

class AssistantRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    message: str = Field(
        min_length=1,
        max_length=3000
    )


class ToolResult(BaseModel):
    name: str
    result: dict[str, Any]


class AssistantResponse(BaseModel):
    answer: str
    tool_results: list[ToolResult]


def run_assistant(
    message: str,
    client: OpenAI,
    model: str,
    executor: ReadOnlyTools
) -> AssistantResponse:
    message = message.strip()
    if not message:
        raise ValueError("Message cannot be empty.")
    if len(message) > 3000:
        raise ValueError("Message is too long.")

    history: list[Any] = [
        {
            "role": "user",
            "content": message
        }
    ]

    tool_results = []
    executed_calls = 0

    while True:
        try:
            response = client.responses.create(
                model=model,
                instructions=CITIZEN_ASSISTANT_PROMPT,
                input=history.copy(),
                tools=TOOL_DEFINITIONS,
                tool_choice="auto",
                parallel_tool_calls=False,
                reasoning={"effort": "none"},
                max_output_tokens=500,
                store=False
            )

        except APIError as exc:
            raise LLMError(
                "OpenAI assistant request failed."
            ) from exc

        if response.status != "completed":
            raise LLMError(
                f"Assistant response incomplete: {response.status}"
            )

        for item in response.output:
            if item.type == "message":
                for content in item.content:
                    if content.type == "refusal":
                        raise LLMError(
                            "The model refused the request."
                        )

        function_calls = [
            item
            for item in response.output
            if item.type == "function_call"
        ]

        if not function_calls:
            answer = response.output_text.strip()

            if not answer:
                raise LLMError(
                    "The assistant returned an empty response."
                )

            return AssistantResponse(
                answer=answer,
                tool_results=tool_results
            )


        if (
            executed_calls + len(function_calls)
            > MAX_TOOL_CALLS
        ):
            raise LLMError(
                "Maximum tool-call limit exceeded."
            )

        history.extend(response.output)

        for call in function_calls:
            result = execute_tool(
                name=call.name,
                arguments=call.arguments,
                executor=executor
            )

            tool_results.append(
                ToolResult(
                    name=call.name,
                    result=result
                )
            )

            history.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(
                        result,
                        ensure_ascii=False
                    )
                }
            )

            executed_calls += 1