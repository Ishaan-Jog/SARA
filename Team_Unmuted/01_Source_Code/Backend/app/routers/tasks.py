from datetime import datetime
from typing import Annotated
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from app import tasks as task_service
from app.database import DatabaseSession, write_transaction
from app.security import CurrentUser

router = APIRouter(tags=["Department Tasks"])
TaskReference = Annotated[StrictInt, Field(gt=0, le=2147483647)]


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TaskCreateRequest(TaskRequest):
    department_id: TaskReference
    title: str = Field(min_length=3, max_length=200)
    owner_user_id: TaskReference | None = None
    deadline_at: datetime | None = None
    required: StrictBool = True
    depends_on_task_ids: list[TaskReference] = Field(default_factory=list)


class TaskStatusRequest(TaskRequest):
    status: str


class TaskTransferRequest(TaskRequest):
    to_department_id: TaskReference
    reason: str = Field(min_length=3, max_length=500)


@router.get("/tasks/delegated")
def delegated_cases(user: CurrentUser, db: DatabaseSession):
    return task_service.delegated_cases(db, actor=user)


@router.get("/complaints/{complaint_id}/tasks")
def get_complaint_tasks(complaint_id: int, user: CurrentUser, db: DatabaseSession, with_permissions: bool = False):
    return task_service.list_tasks(db, complaint_id, actor=user, with_permissions=with_permissions)


@router.post("/complaints/{complaint_id}/tasks", status_code=201)
def create_complaint_task(
    complaint_id: int,
    data: TaskCreateRequest,
    user: CurrentUser,
    db: DatabaseSession,
):
    with write_transaction(db):
        return task_service.create_task(db, complaint_id, actor=user, **data.model_dump())


@router.patch("/tasks/{task_id}/status")
def set_task_status(task_id: int, data: TaskStatusRequest, user: CurrentUser, db: DatabaseSession):
    with write_transaction(db):
        return task_service.update_task_status(db, task_id, data.status, actor=user)


@router.post("/tasks/{task_id}/transfer")
def transfer_complaint_task(task_id: int, data: TaskTransferRequest, user: CurrentUser, db: DatabaseSession):
    with write_transaction(db):
        return task_service.transfer_task(db, task_id, actor=user, **data.model_dump())
