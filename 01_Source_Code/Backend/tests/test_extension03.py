"""Extension 03 tests: department dependencies, auto-unlock, closure guard, and A->B->A loop detection."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest
from sqlalchemy import text

from app import tasks as task_service
from app.database import SessionLocal
from app.models import User


@pytest.fixture()
def ext03_env():
    """Seed temporary users and a complaint using exact schema columns, then clean up."""
    db = SessionLocal()
    tag = uuid4().hex[:8]
    citizen_id = None
    admin_id = None
    cid = None
    try:
        depts = db.execute(text("SELECT id, name FROM departments ORDER BY id ASC LIMIT 3")).all()
        assert len(depts) >= 2, "Need at least 2 seeded departments in test DB"

        dept_water = depts[0][0]
        dept_road = depts[1][0]
        dept_elec = depts[2][0] if len(depts) >= 3 else depts[1][0]

        citizen_id = db.execute(
            text("""
                INSERT INTO users (username, password_hash, role, department_id)
                VALUES (:u, 'test-hash', 'citizen', NULL)
                RETURNING id
            """),
            {"u": f"ext03_citizen_{tag}"},
        ).scalar_one()

        admin_id = db.execute(
            text("""
                INSERT INTO users (username, password_hash, role, department_id)
                VALUES (:u, 'test-hash', 'admin', NULL)
                RETURNING id
            """),
            {"u": f"ext03_admin_{tag}"},
        ).scalar_one()

        cid = db.execute(
            text("""
                INSERT INTO complaints (citizen_id, department_id, title, description, locality, taluka, pincode, urgency, status, registration_number)
                VALUES (:uid, :did, 'Burst pipe demo', 'Pipe burst damaged road and streetlight', 'Main Road', 'Nanded', '431601', 3, 'Pending', :reg)
                RETURNING id
            """),
            {"uid": citizen_id, "did": dept_water, "reg": f"TEST-EXT03-{tag}"},
        ).scalar_one()
        db.commit()

        yield {
            "db": db,
            "complaint_id": cid,
            "user_id": citizen_id,
            "admin_id": admin_id,
            "dept_water": dept_water,
            "dept_road": dept_road,
            "dept_elec": dept_elec,
        }
    finally:
        db.rollback()
        if cid is not None:
            db.execute(text("DELETE FROM complaints WHERE id = :cid"), {"cid": cid})
        for uid in (citizen_id, admin_id):
            if uid is not None:
                db.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})
        db.commit()
        db.close()


def test_parallel_and_blocked_dependency_flow(ext03_env):
    db = ext03_env["db"]
    cid = ext03_env["complaint_id"]
    actor = db.get(User, ext03_env["admin_id"])
    deadline = datetime.now(timezone.utc) + timedelta(days=2)

    water = task_service.create_task(
        db, cid, actor=actor, department_id=ext03_env["dept_water"], title="Repair burst pipe", deadline_at=deadline
    )
    elec = task_service.create_task(
        db, cid, actor=actor, department_id=ext03_env["dept_elec"], title="Inspect streetlight", deadline_at=deadline
    )
    road = task_service.create_task(
        db,
        cid,
        actor=actor, department_id=ext03_env["dept_road"],
        title="Repair road surface",
        deadline_at=deadline,
        depends_on_task_ids=[water["id"]],
    )
    db.commit()

    # Water and Electricity can start immediately; Road must wait
    assert water["status"] == "ready"
    assert water["can_start_now"] is True
    assert elec["status"] == "ready"
    assert elec["can_start_now"] is True
    assert road["status"] == "blocked"
    assert road["can_start_now"] is False
    assert road["blocked_by_task_ids"] == [water["id"]]

    # Cannot start Road while Water is unfinished
    with pytest.raises(task_service.TaskError) as exc:
        task_service.update_task_status(db, road["id"], "in_progress", actor=actor)
    assert exc.value.status_code == 409

    # Grievance cannot be closed while required tasks remain open
    assert task_service.has_incomplete_required_tasks(db, cid) is True

    # Completing Water automatically unlocks Road
    task_service.update_task_status(db, water["id"], "done", actor=actor)
    db.commit()

    refreshed = {t["id"]: t for t in task_service.list_tasks(db, cid, actor=actor)}
    assert refreshed[road["id"]]["status"] == "ready"
    assert refreshed[road["id"]]["can_start_now"] is True
    assert refreshed[road["id"]]["blocked_by_task_ids"] == []

    # Complete remaining tasks -> closure guard clears
    task_service.update_task_status(db, elec["id"], "done", actor=actor)
    task_service.update_task_status(db, road["id"], "done", actor=actor)
    db.commit()
    assert task_service.has_incomplete_required_tasks(db, cid) is False


def test_handoff_loop_stops_and_escalates(ext03_env):
    db = ext03_env["db"]
    cid = ext03_env["complaint_id"]
    actor = db.get(User, ext03_env["admin_id"])
    dept_a = ext03_env["dept_water"]
    dept_b = ext03_env["dept_road"]

    task = task_service.create_task(
        db, cid, actor=actor, department_id=dept_a, title="Clear blocked drain"
    )
    db.commit()

    # Transfer A -> B (no progress)
    after_ab = task_service.transfer_task(
        db, task["id"], to_department_id=dept_b, reason="Not our jurisdiction", actor=actor
    )
    db.commit()
    assert after_ab["loop_flagged"] is False
    assert after_ab["department_id"] == dept_b
    assert len(after_ab["transfers"]) == 1

    # Transfer B -> A (no progress) => loop detected & escalated
    after_aba = task_service.transfer_task(
        db, task["id"], to_department_id=dept_a, reason="Returning unchanged", actor=actor
    )
    db.commit()
    assert after_aba["loop_flagged"] is True
    assert after_aba["status"] == "escalated"
    assert after_aba["escalated_to_id"] is not None
    assert len(after_aba["transfers"]) == 2
    assert after_aba["transfers"][0]["from_department_id"] == dept_a
    assert after_aba["transfers"][1]["to_department_id"] == dept_a

    # Further transfers are blocked
    with pytest.raises(task_service.TaskError) as exc:
        task_service.transfer_task(
            db, task["id"], to_department_id=dept_b, reason="Try again", actor=actor
        )
    assert exc.value.status_code == 409
