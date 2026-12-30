from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import tasks as task_service
from app.database import DatabaseSession, write_transaction
from app.security import CurrentUser

router = APIRouter(tags=["Department Tasks"])


class TaskCreateRequest(BaseModel):
    department_id: int
    title: str = Field(min_length=3, max_length=200)
    owner_user_id: int | None = None
    deadline_at: datetime | None = None
    required: bool = True
    depends_on_task_ids: list[int] = Field(default_factory=list)


class TaskStatusRequest(BaseModel):
    status: str


class TaskTransferRequest(BaseModel):
    to_department_id: int
    reason: str = Field(min_length=3, max_length=500)


def _require_staff(user: CurrentUser):
    if user.role not in ("officer", "admin"):
        raise HTTPException(status_code=403, detail="Only officers or admins can manage tasks.")


@router.get("/complaints/{complaint_id}/tasks")
def get_complaint_tasks(complaint_id: int, user: CurrentUser, db: DatabaseSession):
    return task_service.list_tasks(db, complaint_id)


@router.post("/complaints/{complaint_id}/tasks", status_code=201)
def create_complaint_task(
    complaint_id: int,
    data: TaskCreateRequest,
    user: CurrentUser,
    db: DatabaseSession,
):
    _require_staff(user)
    try:
        with write_transaction(db):
            return task_service.create_task(
                db,
                complaint_id,
                department_id=data.department_id,
                title=data.title,
                owner_user_id=data.owner_user_id,
                deadline_at=data.deadline_at,
                required=data.required,
                depends_on_task_ids=data.depends_on_task_ids,
            )
    except task_service.TaskError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch("/tasks/{task_id}/status")
def set_task_status(
    task_id: int,
    data: TaskStatusRequest,
    user: CurrentUser,
    db: DatabaseSession,
):
    _require_staff(user)
    try:
        with write_transaction(db):
            return task_service.update_task_status(db, task_id, data.status)
    except task_service.TaskError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/tasks/{task_id}/transfer")
def transfer_complaint_task(
    task_id: int,
    data: TaskTransferRequest,
    user: CurrentUser,
    db: DatabaseSession,
):
    _require_staff(user)
    try:
        with write_transaction(db):
            return task_service.transfer_task(
                db,
                task_id,
                to_department_id=data.to_department_id,
                reason=data.reason,
                transferred_by=user.id,
            )
    except task_service.TaskError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
