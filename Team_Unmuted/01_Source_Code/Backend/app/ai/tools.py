from typing import Any
from pydantic import BaseModel, ConfigDict, Field
from openai.types.responses import FunctionToolParam

class ToolArguments(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

class ComplaintStatusArguments(ToolArguments):
    complaint_id: int = Field(
        ge=1,
        le=2147483647,
        description="Unique complaint ID"
    )

class ListComplaintsArguments(ToolArguments):
    limit: int = Field(
        ge=1,
        le=10,
        description="Maximum number of complaints to retrieve"
    )

class DepartmentInfoArguments(ToolArguments):
    department_name: str = Field(min_length=1, max_length=100)

class EmptyArguments(ToolArguments):
    pass

def create_tool_definition(
    name: str,
    description: str,
    arguments: type[BaseModel]
) -> FunctionToolParam:
    schema: dict[str, Any] = arguments.model_json_schema()
    schema.setdefault("required", [])
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": schema,
        "strict": True
    }

TOOL_DEFINITIONS = [
    create_tool_definition(
        name="get_complaint_status",
        description=(
            "Retrieve the current status, urgency, department "
            "and SLA deadline of a specific complaint belonging "
            "to the authenticated citizen."
        ),
        arguments=ComplaintStatusArguments
    ),

    create_tool_definition(
        name="list_my_complaints",
        description=(
            "Retrieve recent complaints belonging to the "
            "authenticated citizen. Return at most 10 complaints."
        ),
        arguments=ListComplaintsArguments
    ),

    create_tool_definition(
        name="list_categories",
        description=(
            "List supported complaint categories, their assigned "
            "departments and configured SLA durations in hours."
        ),
        arguments=EmptyArguments
    ),

    create_tool_definition(
        name = "get_department_info",
        description = "Retrieve information about a specific department, such as department name and its corresponding categories.",
        arguments = DepartmentInfoArguments
    )
]