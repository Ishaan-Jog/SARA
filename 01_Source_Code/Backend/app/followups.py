"""Extension 05 — Resumable drafts, idempotent offline retries, and silent-citizen follow-ups."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import crud, services
from app.models import Complaint, User
from app.orchestration import actions
from app.schemas import ComplaintCreate

BASELINE_REQUIRED_FIELDS = ("title", "description", "category_code", "locality", "taluka", "pincode")
DEFAULT_REMINDER_INTERVAL_HOURS = 24
MAX_REMINDERS = 2


LOCATION_FIELDS = ("locality", "taluka", "pincode")


def flatten_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Drafts may hold place fields flat (locality, taluka, pincode) or nested under
    "location" like ComplaintCreate. Read both; nested values win when present."""
    flat = dict(payload or {})
    location = flat.pop("location", None)
    if isinstance(location, dict):
        for key in LOCATION_FIELDS:
            if location.get(key) not in (None, ""):
                flat[key] = location[key]
    return flat


def to_complaint_create(payload: dict[str, Any]) -> ComplaintCreate:
    """Build the submission model, nesting the place fields under "location"."""
    flat = flatten_payload(payload)
    data = {k: v for k, v in flat.items() if k in ComplaintCreate.model_fields and k != "location"}
    data["location"] = {k: flat.get(k) for k in LOCATION_FIELDS if flat.get(k) not in (None, "")}
    return ComplaintCreate(**data)


def compute_missing_fields(payload: dict[str, Any]) -> list[str]:
    """Return missing baseline fields for a partial complaint draft."""
    payload = flatten_payload(payload)
    missing: list[str] = []
    # PIN is optional on Location. Keep asking until explicitly skipped.
    skipped = payload.get("skipped")
    for key in BASELINE_REQUIRED_FIELDS:
        if key == "pincode" and isinstance(skipped, list) and "pincode" in skipped:
            continue
        val = payload.get(key)
        if val is None or (isinstance(val, str) and not val.strip()):
            missing.append(key)
    return missing


def save_draft(
    db: Session,
    user: User,
    payload: dict[str, Any],
    *,
    draft_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Create a new resumable draft (safe for partial or offline-captured inputs)."""
    new_id = draft_id or uuid.uuid4()
    missing = compute_missing_fields(payload)
    row = db.execute(
        text(
            """
            INSERT INTO complaint_drafts (id, citizen_id, status, payload, missing_fields)
            VALUES (:id, :citizen_id, 'draft', CAST(:payload AS JSONB), :missing)
            ON CONFLICT (id) DO NOTHING
            RETURNING id, citizen_id, status, payload, missing_fields, complaint_id, created_at, updated_at
            """
        ),
        {
            "id": str(new_id),
            "citizen_id": user.id,
            "payload": json.dumps(payload),
            "missing": missing,
        },
    ).mappings().one_or_none()
    if row is None:
        # Idempotent retry of draft creation: only return if owned by the same citizen
        existing = db.execute(
            text(
                """
                SELECT id, citizen_id, status, payload, missing_fields, complaint_id, created_at, updated_at
                FROM complaint_drafts
                WHERE id = :id AND citizen_id = :citizen_id
                """
            ),
            {"id": str(new_id), "citizen_id": user.id},
        ).mappings().one_or_none()
        if existing is None:
            raise ValueError("Draft ID already exists for another user.")
        return dict(existing)
    return dict(row)


def get_draft(db: Session, user: User, draft_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any] | None:
    clause = "FOR UPDATE" if lock else ""
    row = db.execute(
        text(
            f"""
            SELECT id, citizen_id, status, payload, missing_fields, complaint_id, created_at, updated_at
            FROM complaint_drafts
            WHERE id = :id AND citizen_id = :citizen_id
            {clause}
            """
        ),
        {"id": str(draft_id), "citizen_id": user.id},
    ).mappings().one_or_none()
    return dict(row) if row else None


def list_drafts(db: Session, user: User) -> list[dict[str, Any]]:
    rows = db.execute(
        text(
            """
            SELECT id, citizen_id, status, payload, missing_fields, complaint_id, created_at, updated_at
            FROM complaint_drafts
            WHERE citizen_id = :citizen_id AND status != 'discarded'
            ORDER BY updated_at DESC
            """
        ),
        {"citizen_id": user.id},
    ).mappings().all()
    return [dict(r) for r in rows]


def update_draft(
    db: Session,
    user: User,
    draft_id: uuid.UUID,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    """Merge partial updates into an existing draft and recompute missing fields."""
    draft = get_draft(db, user, draft_id, lock=True)
    if draft is None or draft["status"] != "draft":
        return None
    merged = {**(draft["payload"] or {}), **updates}
    missing = compute_missing_fields(merged)
    row = db.execute(
        text(
            """
            UPDATE complaint_drafts
            SET payload = CAST(:payload AS JSONB),
                missing_fields = :missing,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = :id AND citizen_id = :citizen_id
            RETURNING id, citizen_id, status, payload, missing_fields, complaint_id, created_at, updated_at
            """
        ),
        {
            "id": str(draft_id),
            "citizen_id": user.id,
            "payload": json.dumps(merged),
            "missing": missing,
        },
    ).mappings().one()
    return dict(row)


def find_by_submission_id(
    db: Session,
    citizen_id: int,
    client_submission_id: uuid.UUID,
) -> Complaint | None:
    row = db.execute(
        text(
            """
            SELECT id FROM complaints
            WHERE citizen_id = :citizen_id AND client_submission_id = :key
            """
        ),
        {"citizen_id": citizen_id, "key": str(client_submission_id)},
    ).first()
    if row is None:
        return None
    return db.get(Complaint, row.id)


def link_submission_id(db: Session, complaint_id: int, client_submission_id: uuid.UUID) -> None:
    db.execute(
        text("UPDATE complaints SET client_submission_id = :key WHERE id = :cid"),
        {"cid": complaint_id, "key": str(client_submission_id)},
    )


def submit_draft(
    db: Session,
    user: User,
    draft_id: uuid.UUID,
    *,
    client_submission_id: uuid.UUID | None = None,
) -> tuple[Complaint, bool]:
    """Convert a complete draft into one complaint idempotently.

    Returns (complaint, created). Repeated retries return (existing_complaint, False).
    """
    key = client_submission_id or draft_id
    draft = get_draft(db, user, draft_id, lock=True)
    if draft is None:
        raise LookupError("Draft not found")

    if draft["status"] == "submitted" and draft["complaint_id"] is not None:
        existing = db.get(Complaint, draft["complaint_id"])
        if existing is not None:
            return existing, False

    if draft["status"] == "discarded":
        raise ValueError("Cannot submit a discarded draft")

    # Two devices can retry one submission key under different draft IDs.
    # Serialize that citizen/key pair for the remainder of this transaction.
    db.execute(text("SELECT pg_advisory_xact_lock(:actor, hashtext(:key))"),
               {"actor": user.id, "key": str(key)})
    existing = find_by_submission_id(db, user.id, key)
    if existing is not None:
        # A complaint has one canonical draft. A retry from a second tab must
        # not link it twice, discard edits or acknowledge different content.
        original = db.scalar(text("""
            SELECT payload FROM complaint_drafts
            WHERE complaint_id=:cid AND citizen_id=:actor
        """), {"cid": existing.id, "actor": user.id})
        if original != draft["payload"]:
            raise services.ServiceError(409, "This submission key was used for another report.")
        return existing, False

    payload = draft["payload"] or {}
    missing = compute_missing_fields(payload)
    if missing:
        raise ValueError(f"Draft is incomplete. Missing fields: {', '.join(missing)}")

    data = to_complaint_create(payload)
    # A draft built from the chat carries the intake preview it came from, so the
    # Extension 02 checks (owner-bound preview, 24 h expiry, review flag) still apply.
    report_id = None
    if payload.get("report_id"):
        try:
            report_id = uuid.UUID(str(payload["report_id"]))
        except ValueError:
            raise ValueError("Draft has an invalid report_id")
    created = services.register_in_transaction(db, data, user, report_id=report_id)
    complaint = db.get(Complaint, created.id)               # callers need the database record
    link_submission_id(db, complaint.id, key)
    db.execute(
        text(
            """
            UPDATE complaint_drafts
            SET status = 'submitted', complaint_id = :cid, missing_fields = '{}', updated_at = CURRENT_TIMESTAMP
            WHERE id = :id
            """
        ),
        {"id": str(draft_id), "cid": complaint.id},
    )
    return complaint, True


def create_followup(
    db: Session,
    *,
    complaint_id: int,
    reason: str,
    urgent: bool = False,
    wait_hours: int = DEFAULT_REMINDER_INTERVAL_HOURS,
    max_reminders: int = MAX_REMINDERS,
) -> dict[str, Any]:
    """Open a missing-reply tracker for a complaint."""
    next_at = datetime.now(timezone.utc) + timedelta(hours=wait_hours)
    row = db.execute(
        text(
            """
            INSERT INTO citizen_followups
                (complaint_id, reason, status, reminder_count, max_reminders, urgent, next_action_at)
            VALUES (:cid, :reason, 'waiting', 0, :max_rem, :urgent, :next_at)
            RETURNING id, complaint_id, reason, status, reminder_count, max_reminders,
                      urgent, next_action_at, last_notified_at, created_at, updated_at
            """
        ),
        {
            "cid": complaint_id,
            "reason": reason,
            "max_rem": max_reminders,
            "urgent": urgent,
            "next_at": next_at,
        },
    ).mappings().one()
    return dict(row)


def mark_followups_answered(db: Session, complaint_id: int, reason: str | None = None) -> int:
    """Close open follow-ups once a citizen actually replies (never on silence)."""
    if reason:
        res = db.execute(
            text(
                """
                UPDATE citizen_followups
                SET status = 'answered', updated_at = CURRENT_TIMESTAMP
                WHERE complaint_id = :cid AND reason = :reason AND status IN ('waiting', 'reminded', 'escalated_human')
                """
            ),
            {"cid": complaint_id, "reason": reason},
        )
    else:
        res = db.execute(
            text(
                """
                UPDATE citizen_followups
                SET status = 'answered', updated_at = CURRENT_TIMESTAMP
                WHERE complaint_id = :cid AND status IN ('waiting', 'reminded', 'escalated_human')
                """
            ),
            {"cid": complaint_id},
        )
    return res.rowcount or 0


def scan_silent_followups(
    db: Session,
    *,
    as_of: datetime | None = None,
    reminder_interval_hours: int = DEFAULT_REMINDER_INTERVAL_HOURS,
) -> dict[str, Any]:
    """Process due missing-reply follow-ups. Silence NEVER closes a complaint."""
    now = as_of or datetime.now(timezone.utc)
    due = db.execute(
        text(
            """
            SELECT f.id, f.complaint_id, f.reason, f.status, f.reminder_count,
                   f.max_reminders, f.urgent, c.urgency, c.status AS complaint_status
            FROM citizen_followups f
            JOIN complaints c ON c.id = f.complaint_id
            WHERE f.status IN ('waiting', 'reminded')
              AND f.next_action_at <= :now
            ORDER BY f.id
            FOR UPDATE OF f
            """
        ),
        {"now": now},
    ).mappings().all()

    reminded = 0
    flagged_human = 0
    details: list[dict[str, Any]] = []

    for row in due:
        cid = row["complaint_id"]
        is_urgent = bool(row["urgent"] or (row["urgency"] or 0) >= 4)

        # Urgent cases go to a person after ONE unanswered reminder; others after max_reminders.
        limit = 1 if is_urgent else row["max_reminders"]
        if row["reminder_count"] < limit:
            next_count = row["reminder_count"] + 1
            actions.enqueue_notification(
                db,
                cid,
                audience="citizen",
                template=f"followup_reminder_{row['reason']}",
                payload={
                    "complaint_id": cid,
                    "reason": row["reason"],
                    "reminder_number": next_count,
                    "note": "No reply received yet. Your complaint remains open.",
                },
                dedupe_key=f"followup:{row['id']}:reminder:{next_count}",
            )
            next_at = now + timedelta(hours=reminder_interval_hours)
            db.execute(
                text(
                    """
                    UPDATE citizen_followups
                    SET status = 'reminded',
                        reminder_count = :count,
                        last_notified_at = :now,
                        next_action_at = :next_at,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = :id
                    """
                ),
                {"id": row["id"], "count": next_count, "now": now, "next_at": next_at},
            )
            crud.add_audit(
                db, cid,
                f"Citizen reminder #{next_count} queued ({row['reason']}); complaint remains {row['complaint_status']}.",
                "SYSTEM:followup",
            )
            reminded += 1
            details.append({"followup_id": row["id"], "complaint_id": cid, "action": "reminded", "reminder_number": next_count})
        else:
            # Exhausted reminders: flag for human attention, NEVER auto-close
            db.execute(
                text(
                    """
                    UPDATE citizen_followups
                    SET status = 'escalated_human',
                        urgent = :urgent,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = :id
                    """
                ),
                {"id": row["id"], "urgent": is_urgent},
            )
            actions.enqueue_notification(
                db,
                cid,
                audience="supervisor" if is_urgent else "review_queue",
                template="followup_no_reply_human_attention",
                payload={
                    "complaint_id": cid,
                    "reason": row["reason"],
                    "urgent": is_urgent,
                    "complaint_status": row["complaint_status"],
                    "note": "Citizen has not replied after reminders. Silence does not close this case.",
                },
                dedupe_key=f"followup:{row['id']}:escalated_human",
            )
            crud.add_audit(
                db, cid,
                f"Flagged for human attention after {row['reminder_count']} unanswered reminders (urgent={is_urgent}). Silence does not close the case.",
                "SYSTEM:followup",
            )
            flagged_human += 1
            details.append({"followup_id": row["id"], "complaint_id": cid, "action": "escalated_human", "urgent": is_urgent})

    return {
        "as_of": now.isoformat(),
        "processed": len(due),
        "reminded": reminded,
        "flagged_human": flagged_human,
        "details": details,
    }


def discard_draft(db: Session, user: User, draft_id: uuid.UUID) -> bool:
    """The citizen no longer wants this draft. Submitted drafts stay as they are."""
    res = db.execute(text("""
        UPDATE complaint_drafts SET status = 'discarded', updated_at = CURRENT_TIMESTAMP
        WHERE id = :id AND citizen_id = :u AND status = 'draft'"""), {"id": str(draft_id), "u": user.id})
    return bool(res.rowcount)


FOLLOWUP_COLUMNS = """f.id, f.complaint_id, f.reason, f.status, f.reminder_count, f.max_reminders, f.urgent,
    f.next_action_at, f.last_notified_at, f.created_at, f.updated_at"""


def list_followups(db: Session, user: User, complaint_id: int | None = None) -> list[dict[str, Any]]:
    """Staff view. Officers see follow-ups on their own department's complaints; admins see all."""
    rows = db.execute(text(f"""
        SELECT {FOLLOWUP_COLUMNS}, c.status AS complaint_status, c.department_id, c.urgency
        FROM citizen_followups f JOIN complaints c ON c.id = f.complaint_id
        WHERE (CAST(:cid AS INTEGER) IS NULL OR f.complaint_id = :cid)
          AND (:admin OR c.department_id = :dept)
        ORDER BY CASE f.status WHEN 'escalated_human' THEN 0 WHEN 'reminded' THEN 1 WHEN 'waiting' THEN 2 ELSE 3 END,
                 f.next_action_at ASC
        LIMIT 200"""), {"cid": complaint_id, "admin": user.role == "admin", "dept": user.department_id}).mappings().all()
    return [dict(r) for r in rows]


def citizen_followups(db: Session, user: User) -> list[dict[str, Any]]:
    """Questions SARA is still waiting for this citizen to answer."""
    rows = db.execute(text(f"""
        SELECT {FOLLOWUP_COLUMNS}, c.title, c.status AS complaint_status
        FROM citizen_followups f JOIN complaints c ON c.id = f.complaint_id
        WHERE c.citizen_id = :u AND f.status IN ('waiting', 'reminded', 'escalated_human')
        ORDER BY f.created_at"""), {"u": user.id}).mappings().all()
    return [dict(r) for r in rows]
