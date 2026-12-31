from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import crud, policy
from app.orchestration import actions

LEVEL_ORDER = [
    "duty_officer",
    "supervisor",
    "senior_officer",
    "human_intervention",
]

DEFAULT_LEVEL_HOURS = {
    "supervisor": 24,
    "senior_officer": 12,
}


def next_level(current: str) -> str | None:
    try:
        idx = LEVEL_ORDER.index(current)
    except ValueError:
        return "supervisor"
    if idx >= len(LEVEL_ORDER) - 1:
        return None
    return LEVEL_ORDER[idx + 1]


def _hours_for_level(db: Session, category_id: int | None, target_level: str) -> int | None:
    if target_level == "human_intervention":
        return None
    if category_id:
        # Hours per level come from the ACTIVE policy version (escalation_hours
        # "supervisor|senior" in the category master); defaults otherwise.
        row = db.execute(
            text(
                """
                SELECT pc.supervisor_hours, pc.senior_hours
                FROM categories c
                JOIN policy_categories pc ON pc.category_id = c.external_category_id
                JOIN policy_versions pv ON pv.version = pc.version AND pv.is_active
                WHERE c.id = :cid
                """
            ),
            {"cid": category_id},
        ).mappings().first()
        if row:
            if target_level == "supervisor" and row.get("supervisor_hours"):
                return int(row["supervisor_hours"])
            if target_level == "senior_officer" and row.get("senior_hours"):
                return int(row["senior_hours"])
    return DEFAULT_LEVEL_HOURS.get(target_level, 24)


def apply_escalation(
    db: Session,
    complaint,
    *,
    trigger_type: str,
    trigger_key: str,
    reason: str,
    actor: str,
    as_of: datetime | None = None,
) -> dict | None:
    """
    Moves a complaint up exactly one escalation level.
    Idempotent on `trigger_key`: if already processed, returns None without side effects.
    Preserves original created_at (age), evidence, and prior deadlines/reasons.
    """
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    # Idempotency check
    exists = db.execute(
        text("SELECT 1 FROM complaint_escalations WHERE trigger_key = :tk"),
        {"tk": trigger_key},
    ).first()
    if exists:
        return None

    row = db.execute(
        text(
            """
            SELECT escalation_level, sla_deadline, reopen_count, human_intervention_required
            FROM complaints
            WHERE id = :cid
            FOR UPDATE
            """
        ),
        {"cid": complaint.id},
    ).mappings().first()
    if not row:
        return None

    from_level = row["escalation_level"] or "duty_officer"
    to_level = next_level(from_level)
    if to_level is None:
        return None

    prev_deadline = row["sla_deadline"]
    add_hours = _hours_for_level(db, complaint.category_id, to_level)
    new_deadline = (now + timedelta(hours=add_hours)) if add_hours else None
    needs_human = to_level == "human_intervention"

    # Insert escalation record (unique trigger_key prevents race duplicates)
    inserted = db.execute(
        text(
            """
            INSERT INTO complaint_escalations (
                complaint_id, trigger_type, trigger_key,
                from_level, to_level, new_owner_role,
                previous_deadline, new_deadline, reason,
                triggered_by, simulated_clock, created_at
            ) VALUES (
                :cid, :ttype, :tkey,
                :from_lvl, :to_lvl, :owner,
                :prev_dl, :new_dl, :reason,
                :actor, :sim_clock, :created_at
            )
            ON CONFLICT (trigger_key) DO NOTHING
            RETURNING id, created_at
            """
        ),
        {
            "cid": complaint.id,
            "ttype": trigger_type,
            "tkey": trigger_key,
            "from_lvl": from_level,
            "to_lvl": to_level,
            "owner": to_level,
            "prev_dl": prev_deadline,
            "new_dl": new_deadline,
            "reason": reason,
            "actor": actor,
            "sim_clock": as_of,
            "created_at": now,
        },
    ).mappings().first()

    if not inserted:
        return None

    # Update complaint without touching created_at (preserves original age)
    db.execute(
        text(
            """
            UPDATE complaints
            SET escalation_level = :to_lvl,
                current_owner_role = :to_lvl,
                sla_deadline = COALESCE(:new_dl, sla_deadline),
                escalated_at = :now,
                human_intervention_required = (human_intervention_required OR :needs_human)
            WHERE id = :cid
            """
        ),
        {
            "cid": complaint.id,
            "to_lvl": to_level,
            "new_dl": new_deadline,
            "now": now,
            "needs_human": needs_human,
        },
    )

    # Sync ORM instance in memory
    complaint.escalated_at = now
    if new_deadline is not None:
        complaint.sla_deadline = new_deadline

    msg = (
        f"Escalated {from_level} -> {to_level}: {reason}"
        if not needs_human
        else f"Human intervention required ({from_level} missed deadline): {reason}"
    )
    crud.add_audit(db, complaint.id, msg, actor)

    # Notify new owner deterministically (one notification per trigger_key)
    actions.enqueue_notification(
        db,
        complaint.id,
        audience=to_level,
        template=f"escalation.{to_level}",
        payload={
            "complaint_id": complaint.id,
            "from_level": from_level,
            "to_level": to_level,
            "previous_deadline": prev_deadline.isoformat() if prev_deadline else None,
            "new_deadline": new_deadline.isoformat() if new_deadline else None,
            "reason": reason,
            "human_intervention_required": needs_human,
        },
        dedupe_key=f"notify:escalation:{trigger_key}",
    )

    return {
        "id": inserted["id"],
        "complaint_id": complaint.id,
        "trigger_type": trigger_type,
        "trigger_key": trigger_key,
        "from_level": from_level,
        "to_level": to_level,
        "new_owner_role": to_level,
        "previous_deadline": prev_deadline.isoformat() if prev_deadline else None,
        "new_deadline": new_deadline.isoformat() if new_deadline else None,
        "reason": reason,
        "human_intervention_required": needs_human,
        "at": inserted["created_at"].isoformat(),
    }


def sweep_overdue_escalations(
    db: Session,
    *,
    actor: str,
    as_of: datetime | None = None,
    complaint_id: int | None = None,
) -> list[dict]:
    """
    Finds active complaints whose sla_deadline <= as_of and escalates each once.
    """
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    params: dict = {"now": now}
    extra_filter = ""
    if complaint_id is not None:
        extra_filter = "AND id = :cid"
        params["cid"] = complaint_id

    rows = db.execute(
        text(
            f"""
            SELECT id, escalation_level, sla_deadline, category_id
            FROM complaints
            WHERE status NOT IN ('Resolved', 'Closed')
              AND sla_deadline IS NOT NULL
              AND sla_deadline <= :now
              AND escalation_level <> 'human_intervention'
              {extra_filter}
            ORDER BY id ASC
            """
        ),
        params,
    ).mappings().all()

    results = []
    for r in rows:
        dl_iso = r["sla_deadline"].isoformat()
        tkey = f"sla_miss:{r['id']}:{r['escalation_level']}:{dl_iso}"

        class _Stub:
            id = r["id"]
            category_id = r["category_id"]
            escalated_at = None
            sla_deadline = r["sla_deadline"]

        res = apply_escalation(
            db,
            _Stub(),
            trigger_type="sla_miss",
            trigger_key=tkey,
            reason=f"SLA deadline ({dl_iso}) missed at {r['escalation_level']} level",
            actor=actor,
            as_of=now,
        )
        if res:
            results.append(res)
    return results


def get_timeline(db: Session, complaint_id: int) -> dict | None:
    case = db.execute(
        text(
            """
            SELECT id, status, created_at, sla_deadline, escalation_level,
                   current_owner_role, reopen_count, human_intervention_required,
                   escalated_at, resolved_at
            FROM complaints
            WHERE id = :cid
            """
        ),
        {"cid": complaint_id},
    ).mappings().first()
    if not case:
        return None

    events = db.execute(
        text(
            """
            SELECT id, trigger_type, trigger_key, from_level, to_level,
                   new_owner_role, previous_deadline, new_deadline,
                   reason, triggered_by, simulated_clock, created_at
            FROM complaint_escalations
            WHERE complaint_id = :cid
            ORDER BY created_at ASC, id ASC
            """
        ),
        {"cid": complaint_id},
    ).mappings().all()

    return {
        "complaint_id": case["id"],
        "status": case["status"],
        "original_created_at": case["created_at"].isoformat() if case["created_at"] else None,
        "current_deadline": case["sla_deadline"].isoformat() if case["sla_deadline"] else None,
        "escalation_level": case["escalation_level"],
        "current_owner_role": case["current_owner_role"],
        "reopen_count": case["reopen_count"],
        "human_intervention_required": case["human_intervention_required"],
        "escalations": [
            {
                "id": e["id"],
                "trigger_type": e["trigger_type"],
                "trigger_key": e["trigger_key"],
                "from_level": e["from_level"],
                "to_level": e["to_level"],
                "new_owner_role": e["new_owner_role"],
                "previous_deadline": e["previous_deadline"].isoformat() if e["previous_deadline"] else None,
                "new_deadline": e["new_deadline"].isoformat() if e["new_deadline"] else None,
                "reason": e["reason"],
                "triggered_by": e["triggered_by"],
                "simulated_clock": e["simulated_clock"].isoformat() if e["simulated_clock"] else None,
                "created_at": e["created_at"].isoformat(),
            }
            for e in events
        ],
    }