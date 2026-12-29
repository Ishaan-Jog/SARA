from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from sqlalchemy import text

from app.authorization import authorize
from app.database import DatabaseSession
from app.security import CurrentUser

router = APIRouter(tags=["Security"])
STATIC = Path(__file__).parent.parent / "demo"


@router.get("/security/events")
def events(
    db: DatabaseSession,
    user: CurrentUser,
    severity: Literal["medium", "high", "low"] | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    authorize(db, user, "security")
    return (
        db.execute(
            text("""
        SELECT id, created_at, source, severity, actor_id, complaint_id, action,
               decision, reason_code FROM security_events
        WHERE CAST(:severity AS text) IS NULL OR severity = :severity
        ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset
    """),
            dict(severity=severity, limit=limit, offset=offset),
        )
        .mappings()
        .all()
    )


@router.get("/security/review")
def review(
    db: DatabaseSession,
    user: CurrentUser,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    authorize(db, user, "security")
    return (
        db.execute(
            text("""
        SELECT c.id AS complaint_id, c.status, c.created_at, c.sla_deadline
        FROM complaints c WHERE c.restricted OR EXISTS (
            SELECT FROM duplicate_category_policy p
            JOIN demo_categories m ON m.category_id=p.demo_category_id
            WHERE p.category_id=c.category_id
            AND (m.sensitive OR m.identity_hiding OR NOT m.auto_resolution_allowed)
        ) ORDER BY c.id DESC LIMIT :limit OFFSET :offset
    """),
            dict(limit=limit, offset=offset),
        )
        .mappings()
        .all()
    )


@router.get("/demo", include_in_schema=False)
def demo():
    return FileResponse(
        STATIC / "index.html",
        headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/demo.js", include_in_schema=False)
def script():
    return FileResponse(STATIC / "demo.js", media_type="text/javascript")
