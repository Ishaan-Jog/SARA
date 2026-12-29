"""FastAPI endpoints for Extension 05 — resumable drafts, offline retry, and silent citizens."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.authorization import authorize
from app.database import DatabaseSession, write_transaction
from app import crud, services
from app.followups import (
    citizen_followups,
    create_followup,
    discard_draft,
    list_followups,
    get_draft,
    list_drafts,
    mark_followups_answered,
    save_draft,
    scan_silent_followups,
    submit_draft,
    update_draft,
)
from app.mappers import to_complaint_response
from app.schemas import ComplaintResponse
from app.security import CurrentUser

router = APIRouter(tags=["Drafts & Silent Citizens (Extension 05)"])


class DraftCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: uuid.UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class DraftPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payload: dict[str, Any] = Field(default_factory=dict)


class FollowupCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    complaint_id: int = Field(gt=0)
    reason: str = Field(pattern=r"^(missing_info|confirm_resolution)$")
    urgent: bool = False
    wait_hours: int = Field(default=24, ge=0, le=720)
    max_reminders: int = Field(default=2, ge=1, le=5)


class FollowupScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime | None = None
    reminder_interval_hours: int = Field(default=24, ge=1, le=720)


@router.post("/drafts", status_code=201)
def create_draft_endpoint(data: DraftCreateRequest, db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "register")
    try:
        with write_transaction(db):
            return save_draft(db, user, data.payload, draft_id=data.draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/drafts")
def list_drafts_endpoint(db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "register")
    return {"drafts": list_drafts(db, user)}


@router.get("/drafts/{draft_id}")
def get_draft_endpoint(draft_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "register")
    draft = get_draft(db, user, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


@router.patch("/drafts/{draft_id}")
def patch_draft_endpoint(draft_id: uuid.UUID, data: DraftPatchRequest, db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "register")
    with write_transaction(db):
        draft = update_draft(db, user, draft_id, data.payload)
    if draft is None:
        raise HTTPException(status_code=404, detail="Editable draft not found")
    return draft


@router.post("/drafts/{draft_id}/discard")
def discard_draft_endpoint(draft_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "register")
    with write_transaction(db):
        if not discard_draft(db, user, draft_id):
            raise HTTPException(status_code=404, detail="Editable draft not found")
    return {"id": str(draft_id), "status": "discarded"}


@router.post("/drafts/{draft_id}/submit", response_model=ComplaintResponse)
def submit_draft_endpoint(
    draft_id: uuid.UUID,
    db: DatabaseSession,
    user: CurrentUser,
    idempotency_key: uuid.UUID | None = Header(default=None, alias="Idempotency-Key"),
):
    authorize(db, user, "register")
    try:
        with write_transaction(db):
            complaint, created = submit_draft(
                db, user, draft_id, client_submission_id=idempotency_key
            )
            body = to_complaint_response(complaint).model_dump(mode="json")
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return JSONResponse(status_code=201 if created else 200, content=body)


@router.post("/followups", status_code=201)
def create_followup_endpoint(data: FollowupCreateRequest, db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "status")
    with write_transaction(db):
        services.find_complaint(db, data.complaint_id, user)  # officers only for their own department
        crud.add_audit(db, data.complaint_id, f"Waiting for the citizen ({data.reason.replace('_', ' ')}); "
                       f"reminder after {data.wait_hours} h" + (", urgent" if data.urgent else ""),
                       services.actor_name(user))
        return create_followup(
            db,
            complaint_id=data.complaint_id,
            reason=data.reason,
            urgent=data.urgent,
            wait_hours=data.wait_hours,
            max_reminders=data.max_reminders,
        )


@router.get("/followups")
def list_followups_endpoint(db: DatabaseSession, user: CurrentUser, complaint_id: int | None = None):
    authorize(db, user, "status")
    return {"followups": list_followups(db, user, complaint_id)}


@router.get("/followups/mine")
def my_followups_endpoint(db: DatabaseSession, user: CurrentUser):
    """Citizen: what SARA is waiting for you to answer."""
    authorize(db, user, "register")
    return {"followups": citizen_followups(db, user)}


class FollowupReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str | None = Field(default=None, max_length=1000)


@router.post("/followups/{complaint_id}/answered")
def mark_answered_endpoint(
    db: DatabaseSession,
    user: CurrentUser,
    complaint_id: int = Path(gt=0),
    data: FollowupReply | None = None,
):
    authorize(db, user, "register")
    with write_transaction(db):
        services.find_complaint(db, complaint_id, user)  # only the citizen who filed it
        updated = mark_followups_answered(db, complaint_id)
        message = (data.message or "").strip() if data else ""
        crud.add_audit(db, complaint_id, ("Citizen replied: " + message if message else "Citizen replied")[:500],
                       services.actor_name(user))
    return {"complaint_id": complaint_id, "closed_followups": updated}


@router.post("/followups/scan")
def scan_followups_endpoint(
    db: DatabaseSession,
    user: CurrentUser,
    data: FollowupScanRequest | None = None,
):
    authorize(db, user, "escalate")
    req = data or FollowupScanRequest()
    with write_transaction(db):
        return scan_silent_followups(
            db,
            as_of=req.as_of,
            reminder_interval_hours=req.reminder_interval_hours,
        )
