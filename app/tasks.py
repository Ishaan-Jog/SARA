"""Extension 03: Linked department tasks, dependency gating, and hand-off loop detection."""

from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.orm import Session


class TaskError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _find_senior_officer(db: Session) -> int | None:
    row = db.execute(
        text("""
            SELECT id FROM users
            WHERE role IN ('admin')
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


def list_tasks(db: Session, complaint_id: int) -> list[dict]:
    tasks = db.execute(
        text("""
            SELECT t.id, t.complaint_id, t.department_id, d.name AS department_name,
                   t.title, t.owner_user_id, t.status, t.required, t.deadline_at,
                   t.loop_flagged, t.escalated_to_id, t.last_progress_at,
                   t.created_at, t.updated_at
            FROM complaint_tasks t
            JOIN departments d ON d.id = t.department_id
            WHERE t.complaint_id = :cid
            ORDER BY t.id ASC
        """),
        {"cid": complaint_id},
    ).mappings().all()

    results = []
    for row in tasks:
        tid = row["id"]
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

        item = dict(row)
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
    department_id: int,
    title: str,
    owner_user_id: int | None = None,
    deadline_at: datetime | None = None,
    required: bool = True,
    depends_on_task_ids: list[int] | None = None,
) -> dict:
    deps = list(dict.fromkeys(depends_on_task_ids or []))

    exists = db.execute(
        text("SELECT 1 FROM complaints WHERE id = :cid"), {"cid": complaint_id}
    ).first()
    if not exists:
        raise TaskError(404, "Complaint not found")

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

    return next(t for t in list_tasks(db, complaint_id) if t["id"] == task_id)


def update_task_status(
    db: Session,
    task_id: int,
    new_status: str,
) -> dict:
    if new_status not in ("ready", "in_progress", "done"):
        raise TaskError(400, "Status must be ready, in_progress, or done.")

    task = db.execute(
        text("SELECT id, complaint_id, status FROM complaint_tasks WHERE id = :tid FOR UPDATE"),
        {"tid": task_id},
    ).mappings().one_or_none()
    if not task:
        raise TaskError(404, "Task not found")

    if new_status in ("in_progress", "done"):
        blocked_by = _incomplete_dependencies(db, task_id)
        if blocked_by:
            raise TaskError(
                409,
                f"Task is blocked until prerequisite task(s) {blocked_by} are done.",
            )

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

    return next(t for t in list_tasks(db, task["complaint_id"]) if t["id"] == task_id)


def transfer_task(
    db: Session,
    task_id: int,
    *,
    to_department_id: int,
    reason: str,
    transferred_by: int,
) -> dict:
    task = db.execute(
        text("""
            SELECT id, complaint_id, department_id, status, loop_flagged, last_progress_at
            FROM complaint_tasks
            WHERE id = :tid FOR UPDATE
        """),
        {"tid": task_id},
    ).mappings().one_or_none()
    if not task:
        raise TaskError(404, "Task not found")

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
            "by_user": transferred_by,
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
                    updated_at = :now
                WHERE id = :tid
            """),
            {"to_d": to_department_id, "now": now, "tid": task_id},
        )

    return next(t for t in list_tasks(db, task["complaint_id"]) if t["id"] == task_id)
