from __future__ import annotations

import os
import threading
import time
from collections import deque
from datetime import datetime

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.database import DatabaseSession
from app.models import AuditLog, Complaint

router = APIRouter(prefix="/api/public", tags=["public-status"])

RECAPTCHA_VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"
# Google's official reCAPTCHA v2 test secret key (local dev fallback only).
RECAPTCHA_TEST_SECRET = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"
RECAPTCHA_TIMEOUT_SECONDS = 5.0

# Thread-safe in-memory sliding-window IP rate limiter.
_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = {}
RATE_LIMIT_WINDOW_SECONDS = 60
STATUS_RATE_LIMIT = 20


class PublicStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    registration_number: str = Field(min_length=4, max_length=40)
    recaptcha_token: str = Field(default="", max_length=4096)


class PublicTimelineEntry(BaseModel):
    status: str
    timestamp: datetime
    remark: str | None = None


class PublicStatusResponse(BaseModel):
    registration_number: str
    status: str
    category: str | None
    department: str | None
    created_at: datetime
    updated_at: datetime
    timeline: list[PublicTimelineEntry]


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(key: str, limit: int, window: int = RATE_LIMIT_WINDOW_SECONDS) -> None:
    now = time.monotonic()
    cutoff = now - window
    with _rate_lock:
        dq = _rate_buckets.setdefault(key, deque())
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a minute and try again.",
            )
        dq.append(now)


def _recaptcha_secret() -> str:
    return os.getenv("RECAPTCHA_SECRET_KEY", "").strip() or RECAPTCHA_TEST_SECRET


def verify_recaptcha(token: str, remote_ip: str | None = None) -> bool:
    """Verify a Google reCAPTCHA v2 token server-side via siteverify."""
    cleaned = token.strip()
    if not cleaned:
        return False

    form_data: dict[str, str] = {
        "secret": _recaptcha_secret(),
        "response": cleaned,
    }
    if remote_ip and remote_ip != "unknown":
        form_data["remoteip"] = remote_ip

    try:
        response = httpx.post(
            RECAPTCHA_VERIFY_URL,
            data=form_data,
            timeout=RECAPTCHA_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError):
        return False

    return bool(isinstance(body, dict) and body.get("success") is True)


def _public_timeline_entry(log: AuditLog, *, restricted: bool) -> PublicTimelineEntry | None:
    """Map internal audit rows to safe public milestones without PII or staff notes."""
    action = (log.action or "").strip()
    lower = action.lower()

    if lower.startswith("complaint registered"):
        return PublicTimelineEntry(status="Registered", timestamp=log.created_at, remark="Grievance registered.")
    if lower.startswith("restricted review"):
        return PublicTimelineEntry(status="Pending", timestamp=log.created_at, remark="Queued for review.")
    if lower.startswith("automatically assigned to"):
        remark = "Assigned for review." if restricted else action.replace("Automatically assigned to", "Assigned to")
        return PublicTimelineEntry(status="Assigned", timestamp=log.created_at, remark=remark)
    if action.startswith("Status:"):
        target = action.split("->", 1)[-1].strip() if "->" in action else "Updated"
        remark = f"Status updated to {target}."
        return PublicTimelineEntry(status=target, timestamp=log.created_at, remark=remark)
    if "complaint reopened" in lower:
        return PublicTimelineEntry(status="Reopened", timestamp=log.created_at, remark="Grievance reopened for further action.")
    if "complaint closed" in lower:
        return PublicTimelineEntry(status="Closed", timestamp=log.created_at, remark="Resolution confirmed and grievance closed.")
    if lower.startswith("escalated:"):
        return PublicTimelineEntry(status="Escalated", timestamp=log.created_at, remark="Escalated for deadline follow-up.")
    return None


@router.post("/status", response_model=PublicStatusResponse)
def lookup_public_status(
    payload: PublicStatusRequest,
    request: Request,
    db: DatabaseSession,
) -> PublicStatusResponse:
    ip = _client_ip(request)
    _enforce_rate_limit(f"status:{ip}", STATUS_RATE_LIMIT)

    if not verify_recaptcha(payload.recaptcha_token, remote_ip=ip):
        raise HTTPException(
            status_code=400,
            detail="Please complete the security check and try again.",
        )

    reg_no = payload.registration_number.strip().upper()
    stmt = (
        select(Complaint)
        .options(
            selectinload(Complaint.category),
            selectinload(Complaint.department),
            selectinload(Complaint.audit_logs),
        )
        .where(func.upper(Complaint.registration_number) == reg_no)
    )
    complaint = db.scalars(stmt).one_or_none()
    if complaint is None:
        raise HTTPException(
            status_code=404,
            detail="No grievance found with that registration number.",
        )

    sorted_logs = sorted(complaint.audit_logs, key=lambda l: (l.created_at, l.id))
    timeline: list[PublicTimelineEntry] = []
    for log in sorted_logs:
        entry = _public_timeline_entry(log, restricted=bool(complaint.restricted))
        if entry is not None:
            timeline.append(entry)

    if not timeline:
        timeline.append(
            PublicTimelineEntry(
                status=complaint.status,
                timestamp=complaint.created_at,
                remark="Grievance registered.",
            )
        )

    updated_at = max((e.timestamp for e in timeline), default=complaint.created_at)

    return PublicStatusResponse(
        registration_number=complaint.registration_number,
        status=complaint.status,
        category=complaint.category.name if complaint.category is not None else None,
        department=complaint.department.name if complaint.department is not None else None,
        created_at=complaint.created_at,
        updated_at=updated_at,
        timeline=timeline,
    )
