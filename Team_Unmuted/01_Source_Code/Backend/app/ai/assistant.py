import json
import re
from app.ai.guard import safe_output, scan, public_terms
from app.ai.tool_executor import record_denial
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

    fallback = AssistantResponse(answer="I can help with your own complaints. Use the intake form to file a report.", tool_results=[])
    if scan(message).suspicious:
        return fallback
    history: list[Any] = [
        {
            "role": "user",
            "content": public_terms(message, allow_reference=True) or "Help"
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
            if not isinstance(response.output_text, str):
                record_denial(executor, "UNSAFE_OUTPUT", source="MODEL_OUTPUT")
                return fallback
            answer = response.output_text.strip()

            if not answer:
                raise LLMError(
                    "The assistant returned an empty response."
                )

            ids = {str(c["complaint_id"]) for tool in tool_results
                   for c in tool.result.get("complaints", [tool.result.get("complaint", {})])
                   if "complaint_id" in c}
            references = re.findall(r"(?:complaint|case|grievance|तक्रार|शिकायत)\s*(?:id|no\.?)?\s*#?\s*(\d+)", answer, re.I)
            if not safe_output(answer) or not set(references).issubset(ids):
                record_denial(executor, "UNSAFE_OUTPUT", source="MODEL_OUTPUT")
                return fallback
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

        # Never replay arbitrary model text or denied calls.

        for call in function_calls:
            if not isinstance(call.call_id, str) or not re.fullmatch(r"[\w-]{1,128}", call.call_id):
                record_denial(executor, "INVALID_TOOL_ARGUMENT")
                return fallback
            result = execute_tool(
                name=call.name,
                arguments=call.arguments,
                executor=executor
            )

            if not result.get("ok"):
                return fallback
            if not safe_output(json.dumps(result, ensure_ascii=False), 3000):
                record_denial(executor, "UNSAFE_TOOL_RESULT")
                return fallback
            history.append(call)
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