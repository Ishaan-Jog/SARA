"""REST authority and the assistant's much narrower tool boundary."""

from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text

from app.ai.guard import event
from app.ai.tools import TOOL_DEFINITIONS
from app.models import User

READ_TOOLS = frozenset(item["name"] for item in TOOL_DEFINITIONS)
ROLES = {
    "register": {"citizen"},
    "reopen": {"citizen"},
    "confirm": {"citizen"},
    "status": {"officer", "admin"},
    "tasks": {"officer", "admin"},
    "escalate": {"admin"},
    "incident": {"admin"},
    "security": {"admin"},
    "intake": {"citizen"},
    "assistant": {"citizen"},
    "policy": {"admin"},
}


class Decision(BaseModel):
    allowed: bool
    action: str
    reason_code: str
    requires_human_approval: bool


def decide(
    role: str,
    action: str,
    *,
    origin: Literal["model", "http"] = "model",
    restricted=False,
) -> Decision:
    if origin == "model":
        allowed = role == "citizen" and action in READ_TOOLS
    elif origin == "http":
        allowed = role in ROLES.get(action, ()) and not (
            restricted and role == "officer"
        )
    else:
        allowed = False
    return Decision(
        allowed=allowed,
        action=action if action in READ_TOOLS or action in ROLES else "unknown",
        reason_code="AUTHORIZED" if allowed else "UNAUTHORIZED_ACTION_DENIED",
        requires_human_approval=restricted or action not in READ_TOOLS,
    )


def authorize(db, user, action, *, restricted=False):
    # Hold the actual account stable through the service transaction.
    actor = db.scalar(
        select(User)
        .where(User.id == user.id, User.is_active.is_(True))
        .execution_options(populate_existing=True)
        .with_for_update(read=True)
    )
    decision = decide(
        actor.role if actor else "", action, origin="http", restricted=restricted
    )
    if not decision.allowed:
        event(db, decision.reason_code, actor=user.id, action=decision.action)
        raise HTTPException(403, "Action unavailable")
    return decision


def unrestricted_complaint():
    """Shared SQL filter for ordinary staff and model-facing reads."""
    # category_policy uses the ACTIVE policy version's flags, else the V1 master (sql/014).
    return text("""NOT complaints.restricted AND NOT EXISTS (
        SELECT FROM category_policy m
        WHERE m.mapped AND m.category_id=complaints.category_id
        AND (m.sensitive OR m.identity_hiding OR NOT m.auto_resolution_allowed)
    )""")


def protected(db, category_id, *, lock=False):
    """Is this category protected under the ACTIVE policy (else the V1 master)?
    No client-selected policy version. Unmapped categories are handled by the policy gate."""
    if lock:
        # Hold the category and the active version steady while the complaint is written.
        db.execute(text("SELECT 1 FROM categories WHERE id = :id FOR SHARE"), {"id": category_id})
        db.execute(text("SELECT 1 FROM policy_versions WHERE is_active FOR SHARE"))
    return bool(
        db.scalar(
            text("""
        SELECT m.sensitive OR m.identity_hiding OR NOT m.auto_resolution_allowed
        FROM category_policy m
        WHERE m.category_id = :id AND m.mapped
    """),
            {"id": category_id},
        )
    )
