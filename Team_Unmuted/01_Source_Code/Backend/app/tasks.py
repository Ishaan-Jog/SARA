"""Extension 03: Linked department tasks, dependency gating, and hand-off loop detection."""

from dataclasses import dataclass
from datetime import datetime, timezone
from sqlalchemy import RowMapping, select, text
from sqlalchemy.orm import Session

from app import crud
from app.ai.guard import event
from app.authorization import authorize, decide, protected
from app.models import Complaint, Department, User
from app.services import ServiceError


class TaskError(ServiceError):
    pass


@dataclass(frozen=True)
class _TaskScope:
    actor: User
    coordinator: bool
    task: RowMapping | None
    restricted: bool
    closed: bool


def _unavailable(db, actor):
    event(db, "RESOURCE_UNAVAILABLE", actor=actor.id, action="tasks")
    raise TaskError(404, "Task or complaint not found")


def _scope(db: Session, actor: User, *, complaint_id=None, task_id=None, write=False) -> _TaskScope:
    """Lock the parent before tasks, matching complaint resolution's lock order.

    The case department coordinates all tasks. Delegation only grants access
    to that department's own rows, never to the complaint or its sibling tasks.
    """
    authorize(db, actor, "tasks")
    actor = db.get(User, actor.id)
    if task_id is not None:
        complaint_id = db.scalar(text("SELECT complaint_id FROM complaint_tasks WHERE id=:id"),
                                 {"id": task_id})
    if complaint_id is None or (actor.role == "officer" and actor.department_id is None):
        _unavailable(db, actor)
    query = select(Complaint, crud.restricted_complaint()).where(Complaint.id == complaint_id)
    if actor.role == "officer":
        query = query.where(crud.officer_case_filter(actor))
    row = db.execute(query.with_for_update(read=not write).execution_options(populate_existing=True)).first()
    if row is None:
        _unavailable(db, actor)
    case, restricted_queue = row

    coordinator = actor.role == "admin" or actor.department_id == case.department_id
    task = None
    if task_id is not None:
        task = db.execute(text("""
            SELECT id, complaint_id, department_id, status, loop_flagged, last_progress_at
            FROM complaint_tasks WHERE id=:tid AND complaint_id=:cid FOR UPDATE
        """), {"tid": task_id, "cid": case.id}).mappings().one_or_none()
        if not task or (actor.role != "admin" and actor.department_id != task["department_id"]):
            _unavailable(db, actor)
    elif not coordinator:
        if write or not db.scalar(text("""
            SELECT 1 FROM complaint_tasks WHERE complaint_id=:cid AND department_id=:dept LIMIT 1
        """), {"cid": case.id, "dept": actor.department_id}):
            _unavailable(db, actor)

    current = protected(db, case.category_id, lock=write)
    restricted = current or case.restricted or restricted_queue
    if restricted and actor.role == "officer" and not actor.restricted_clearance:
        _unavailable(db, actor)
    closed = case.status in ("Closed", "Resolved")
    if write:
        authorize(db, actor, "tasks", restricted=restricted or bool(task and task["loop_flagged"]))
        if closed:
            raise TaskError(409, "Reopen the complaint before changing tasks.")
    return _TaskScope(actor, coordinator, task, restricted, closed)


def _validate_department(db, department_id):
    if db.scalar(select(Department.id).where(Department.id == department_id).with_for_update(read=True)) is None:
        raise TaskError(422, "Invalid department")


def _find_senior_officer(db: Session) -> int | None:
    row = db.execute(
        text("""
            SELECT id FROM users
            WHERE role = 'admin' AND is_active
            ORDER BY id ASC
            LIMIT 1
        """)
    ).first()
    return row[0] if row else None


def _incomplete_dependencies(db: Session, task_id: int) -> list[int]:
    rows = db.execute(
        text("""
            SELECT d.depends_on_task_id
            FROM task_dependencies d
            JOIN complaint_tasks t ON t.id = d.depends_on_task_id
            WHERE d.task_id = :tid AND t.status <> 'done'
            ORDER BY d.depends_on_task_id ASC
        """),
        {"tid": task_id},
    ).all()
    return [r[0] for r in rows]


def has_incomplete_required_tasks(db: Session, complaint_id: int) -> bool:
    count = db.execute(
        text("""
            SELECT COUNT(*) FROM complaint_tasks
            WHERE complaint_id = :cid AND required = TRUE AND status <> 'done'
        """),
        {"cid": complaint_id},
    ).scalar_one()
    return count > 0


def delegated_cases(db: Session, *, actor: User) -> list[int]:
    """Only references for pending work delegated by another department."""
    authorize(db, actor, "tasks")
    actor = db.get(User, actor.id)
    if actor.role != "officer" or actor.department_id is None:
        return []
    return list(db.scalars(select(Complaint.id).where(
        crud.officer_case_filter(actor),
        Complaint.department_id != actor.department_id,
        Complaint.status.not_in(("Closed", "Resolved")),
        text("""EXISTS (SELECT FROM complaint_tasks t WHERE t.complaint_id = complaints.id
                    AND t.department_id = :dept AND t.status NOT IN ('done', 'escalated'))""")
    ).order_by(Complaint.id), {"dept": actor.department_id}))


def list_tasks(db: Session, complaint_id: int, *, actor: User, with_permissions=False):
    scope = _scope(db, actor, complaint_id=complaint_id)
    actor = scope.actor
    rows = _task_rows(db, complaint_id, department=None if scope.coordinator else actor.department_id)
    if not with_permissions:
        return rows
    writable = not scope.closed and decide(
        actor.role, "tasks", origin="http", restricted=scope.restricted
    ).allowed
    editable = [
        row["id"] for row in rows if writable and row["status"] != "done"
        and (actor.role == "admin" or (
            actor.department_id == row["department_id"] and not row["loop_flagged"]
        ))
    ]
    return {"tasks": rows, "can_create": writable and scope.coordinator, "editable": editable}


def _task_rows(db, complaint_id, *, department=None, task_id=None, delegated=False):
    tasks = db.execute(
        text("""
            SELECT t.id, t.complaint_id, t.department_id, d.name AS department_name,
                   t.title, t.owner_user_id, t.status, t.required, t.deadline_at,
                   t.loop_flagged, t.escalated_to_id, t.last_progress_at,
                   t.created_at, t.updated_at
            FROM complaint_tasks t
            JOIN departments d ON d.id = t.department_id
            WHERE t.complaint_id = :cid
              AND (CAST(:dept AS INTEGER) IS NULL OR t.department_id = :dept)
              AND (CAST(:tid AS INTEGER) IS NULL OR t.id = :tid)
            ORDER BY t.id ASC
        """),
        {"cid": complaint_id, "dept": department, "tid": task_id},
    ).mappings().all()

    results = []
    for row in tasks:
        tid = row["id"]
        item = dict(row)
        if delegated or department is not None:
            # Do not fetch another department's dependency IDs or hand-off notes.
            item.update(transfers=[], depends_on_task_ids=[], blocked_by_task_ids=[],
                        escalated_to_id=None, owner_user_id=None,
                        can_start_now=row["status"] in ("ready", "in_progress"))
            results.append(item)
            continue
        deps = [
            r[0] for r in db.execute(
                text("SELECT depends_on_task_id FROM task_dependencies WHERE task_id = :tid ORDER BY 1"),
                {"tid": tid},
            ).all()
        ]
        blocked_by = _incomplete_dependencies(db, tid)
        transfers = db.execute(
            text("""
                SELECT tr.id, tr.from_department_id, fd.name AS from_department,
                       tr.to_department_id, td.name AS to_department,
                       tr.reason, tr.transferred_by, tr.had_progress, tr.created_at
                FROM task_transfers tr
                JOIN departments fd ON fd.id = tr.from_department_id
                JOIN departments td ON td.id = tr.to_department_id
                WHERE tr.task_id = :tid
                ORDER BY tr.created_at ASC, tr.id ASC
            """),
            {"tid": tid},
        ).mappings().all()

        item["depends_on_task_ids"] = deps
        item["blocked_by_task_ids"] = blocked_by
        item["can_start_now"] = len(blocked_by) == 0 and row["status"] in ("ready", "in_progress")
        item["transfers"] = [dict(tr) for tr in transfers]
        results.append(item)
    return results


def create_task(
    db: Session,
    complaint_id: int,
    *,
    actor: User,
    department_id: int,
    title: str,
    owner_user_id: int | None = None,
    deadline_at: datetime | None = None,
    required: bool = True,
    depends_on_task_ids: list[int] | None = None,
) -> dict:
    deps = list(dict.fromkeys(depends_on_task_ids or []))

    scope = _scope(db, actor, complaint_id=complaint_id, write=True)
    _validate_department(db, department_id)
    if owner_user_id is not None:
        owner = db.scalar(select(User).where(
            User.id == owner_user_id, User.is_active, User.role == "officer",
            User.department_id == department_id,
        ).with_for_update(read=True).execution_options(populate_existing=True))
        if not owner or (scope.restricted and not owner.restricted_clearance):
            raise TaskError(422, "Invalid task owner")

    initial_status = "ready"
    if deps:
        rows = db.execute(
            text("SELECT id, status FROM complaint_tasks WHERE complaint_id = :cid AND id = ANY(:deps)"),
            {"cid": complaint_id, "deps": deps},
        ).all()
        if len(rows) != len(deps):
            raise TaskError(400, "All dependency tasks must exist under the same complaint.")
        if any(r[1] != "done" for r in rows):
            initial_status = "blocked"

    row = db.execute(
        text("""
            INSERT INTO complaint_tasks
                (complaint_id, department_id, title, owner_user_id, status, required, deadline_at)
            VALUES
                (:cid, :dept, :title, :owner, :status, :req, :deadline)
            RETURNING id
        """),
        {
            "cid": complaint_id,
            "dept": department_id,
            "title": title.strip(),
            "owner": owner_user_id,
            "status": initial_status,
            "req": required,
            "deadline": deadline_at,
        },
    ).first()
    task_id = row[0]

    for dep_id in deps:
        db.execute(
            text("INSERT INTO task_dependencies (task_id, depends_on_task_id) VALUES (:tid, :dep)"),
            {"tid": task_id, "dep": dep_id},
        )

    return _task_rows(db, complaint_id, task_id=task_id)[0]


def update_task_status(
    db: Session,
    task_id: int,
    new_status: str,
    *,
    actor: User,
) -> dict:
    scope = _scope(db, actor, task_id=task_id, write=True)
    task = scope.task
    if new_status not in ("ready", "in_progress", "done"):
        raise TaskError(400, "Status must be ready, in_progress, or done.")

    if task["status"] == new_status:
        return _task_rows(db, task["complaint_id"], task_id=task_id, delegated=not scope.coordinator)[0]
    if task["status"] == "done" or (task["loop_flagged"] and new_status != "done"):
        raise TaskError(409, "Task cannot be changed to this status.")
    if _incomplete_dependencies(db, task_id):
        raise TaskError(409, "Task is blocked until prerequisites are done.")

    now = datetime.now(timezone.utc)
    db.execute(
        text("""
            UPDATE complaint_tasks
            SET status = :status,
                last_progress_at = :now,
                updated_at = :now
            WHERE id = :tid
        """),
        {"status": new_status, "now": now, "tid": task_id},
    )

    if new_status == "done":
        downstream = db.execute(
            text("""
                SELECT td.task_id
                FROM task_dependencies td
                JOIN complaint_tasks ct ON ct.id = td.task_id
                WHERE td.depends_on_task_id = :tid AND ct.status = 'blocked'
            """),
            {"tid": task_id},
        ).all()
        for (child_id,) in downstream:
            if not _incomplete_dependencies(db, child_id):
                db.execute(
                    text("""
                        UPDATE complaint_tasks
                        SET status = 'ready', updated_at = :now
                        WHERE id = :cid
                    """),
                    {"now": now, "cid": child_id},
                )

    return _task_rows(db, task["complaint_id"], task_id=task_id, delegated=not scope.coordinator)[0]


def transfer_task(
    db: Session,
    task_id: int,
    *,
    to_department_id: int,
    reason: str,
    actor: User,
) -> dict:
    scope = _scope(db, actor, task_id=task_id, write=True)
    task = scope.task
    if task["status"] == "done":
        raise TaskError(409, "Completed tasks cannot be transferred.")
    _validate_department(db, to_department_id)

    if task["loop_flagged"]:
        raise TaskError(
            409,
            "Transfers are halted: this task hit a hand-off loop and was escalated to a senior officer.",
        )

    from_dept = task["department_id"]
    if from_dept == to_department_id:
        raise TaskError(400, "Target department must differ from current department.")

    last_transfer = db.execute(
        text("""
            SELECT from_department_id, to_department_id, created_at
            FROM task_transfers
            WHERE task_id = :tid
            ORDER BY created_at DESC, id DESC
            LIMIT 1
        """),
        {"tid": task_id},
    ).mappings().one_or_none()

    had_progress = bool(
        last_transfer
        and task["last_progress_at"]
        and task["last_progress_at"] > last_transfer["created_at"]
    )

    now = datetime.now(timezone.utc)
    db.execute(
        text("""
            INSERT INTO task_transfers
                (task_id, from_department_id, to_department_id, reason, transferred_by, had_progress, created_at)
            VALUES
                (:tid, :from_d, :to_d, :reason, :by_user, :progress, :now)
        """),
        {
            "tid": task_id,
            "from_d": from_dept,
            "to_d": to_department_id,
            "reason": reason.strip(),
            "by_user": scope.actor.id,
            "progress": had_progress,
            "now": now,
        },
    )

    visited = db.execute(
        text("""
            SELECT DISTINCT from_department_id
            FROM task_transfers
            WHERE task_id = :tid AND had_progress = FALSE
        """),
        {"tid": task_id},
    ).all()
    previously_returned_from = {r[0] for r in visited}

    is_loop = (not had_progress) and (to_department_id in previously_returned_from)

    if is_loop:
        senior_id = _find_senior_officer(db)
        db.execute(
            text("""
                UPDATE complaint_tasks
                SET loop_flagged = TRUE,
                    status = 'escalated',
                    escalated_to_id = :senior,
                    owner_user_id = COALESCE(:senior, owner_user_id),
                    updated_at = :now
                WHERE id = :tid
            """),
            {"senior": senior_id, "now": now, "tid": task_id},
        )
    else:
        db.execute(
            text("""
                UPDATE complaint_tasks
                SET department_id = :to_d,
                    owner_user_id = NULL,
                    updated_at = :now
                WHERE id = :tid
            """),
            {"to_d": to_department_id, "now": now, "tid": task_id},
        )

    return _task_rows(db, task["complaint_id"], task_id=task_id, delegated=not scope.coordinator)[0]
