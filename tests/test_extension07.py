"""Extension 07 tests: reopening on dispute, level-by-level SLA escalation,
simulated clock, idempotency, human intervention flag, and unified timeline."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest
from sqlalchemy import text

from app import escalations, services
from app.database import SessionLocal
from app.models import Complaint, User


@pytest.fixture()
def ext07_env():
    db = SessionLocal()
    tag = uuid4().hex[:8]
    citizen_id = None
    admin_id = None
    cid = None
    t0 = datetime(2026, 12, 30, 10, 0, 0, tzinfo=timezone.utc)
    try:
        dept = db.execute(text("SELECT id FROM departments ORDER BY id ASC LIMIT 1")).scalar_one()
        cat = db.execute(text("SELECT id FROM categories ORDER BY id ASC LIMIT 1")).scalar_one()

        citizen_id = db.execute(
            text("""
                INSERT INTO users (username, password_hash, role, department_id)
                VALUES (:u, 'test-hash', 'citizen', NULL)
                RETURNING id
            """),
            {"u": f"ext07_citizen_{tag}"},
        ).scalar_one()

        admin_id = db.execute(
            text("""
                INSERT INTO users (username, password_hash, role, department_id)
                VALUES (:u, 'test-hash', 'admin', NULL)
                RETURNING id
            """),
            {"u": f"ext07_admin_{tag}"},
        ).scalar_one()

        initial_deadline = t0 + timedelta(hours=24)
        cid = db.execute(
            text("""
                INSERT INTO complaints (
                    title, description, locality, taluka, pincode, urgency, status, department_id, category_id,
                    citizen_id, created_at, sla_deadline, resolved_at,
                    escalation_level, current_owner_role, reopen_count,
                    human_intervention_required
                )
                VALUES (
                    :title, 'Test pothole near main road', 'Test Locality', 'Test Taluka', '411001', 2, 'Resolved',
                    :dept, :cat, :citizen, :created_at, :dl, :resolved_at,
                    'duty_officer', 'duty_officer', 0, FALSE
                )
                RETURNING id
            """),
            {
                "title": f"Ext07 demo {tag}",
                "dept": dept,
                "cat": cat,
                "citizen": citizen_id,
                "created_at": t0,
                "dl": initial_deadline,
                "resolved_at": t0 + timedelta(hours=2),
            },
        ).scalar_one()
        db.commit()

        yield {
            "db": db,
            "cid": cid,
            "citizen_id": citizen_id,
            "admin_id": admin_id,
            "t0": t0,
        }
    finally:
        db.rollback()
        if cid is not None:
            db.execute(text("DELETE FROM complaint_escalations WHERE complaint_id = :id"), {"id": cid})
            db.execute(text("DELETE FROM audit_logs WHERE complaint_id = :id"), {"id": cid})
            db.execute(text("DELETE FROM complaints WHERE id = :id"), {"id": cid})
        if citizen_id is not None:
            db.execute(text("DELETE FROM users WHERE id = :id"), {"id": citizen_id})
        if admin_id is not None:
            db.execute(text("DELETE FROM users WHERE id = :id"), {"id": admin_id})
        db.commit()
        db.close()


def test_dispute_then_missed_deadlines_full_chain(ext07_env):
    db = ext07_env["db"]
    cid = ext07_env["cid"]
    t0 = ext07_env["t0"]

    citizen = db.get(User, ext07_env["citizen_id"])
    complaint = db.get(Complaint, cid)
    orig_created_at = complaint.created_at

    # 1. Citizen disputes resolution -> reopens same ID & escalates duty_officer -> supervisor
    reopened = services.reopen_complaint(db, cid, citizen)
    assert reopened.id == cid
    assert reopened.status == "Reopened"

    tl1 = escalations.get_timeline(db, cid)
    assert tl1["complaint_id"] == cid
    assert tl1["escalation_level"] == "supervisor"
    assert tl1["current_owner_role"] == "supervisor"
    assert tl1["reopen_count"] == 1
    assert tl1["human_intervention_required"] is False
    assert tl1["original_created_at"] == orig_created_at.isoformat()
    assert len(tl1["escalations"]) == 1
    assert tl1["escalations"][0]["trigger_type"] == "dispute"

    # 2. Simulated clock misses supervisor deadline -> escalates supervisor -> senior_officer
    sup_deadline = datetime.fromisoformat(tl1["current_deadline"])
    sim_after_sup = sup_deadline + timedelta(minutes=1)
    swept1 = escalations.sweep_overdue_escalations(
        db, actor="SYSTEM:test", as_of=sim_after_sup, complaint_id=cid
    )
    db.commit()
    assert len(swept1) == 1
    assert swept1[0]["from_level"] == "supervisor"
    assert swept1[0]["to_level"] == "senior_officer"

    # 3. Idempotency check: re-running sweep at the same deadline does NOT double-escalate
    swept_dup = escalations.sweep_overdue_escalations(
        db, actor="SYSTEM:test", as_of=sim_after_sup + timedelta(minutes=5), complaint_id=cid
    )
    db.commit()
    assert swept_dup == []

    # 4. Simulated clock misses senior_officer deadline -> flags human intervention
    tl2 = escalations.get_timeline(db, cid)
    sen_deadline = datetime.fromisoformat(tl2["current_deadline"])
    sim_after_sen = sen_deadline + timedelta(minutes=1)
    swept2 = escalations.sweep_overdue_escalations(
        db, actor="SYSTEM:test", as_of=sim_after_sen, complaint_id=cid
    )
    db.commit()
    assert len(swept2) == 1
    assert swept2[0]["to_level"] == "human_intervention"
    assert swept2[0]["human_intervention_required"] is True

    # 5. Unified timeline under ONE complaint ID
    tl_final = escalations.get_timeline(db, cid)
    assert tl_final["complaint_id"] == cid
    assert tl_final["original_created_at"] == orig_created_at.isoformat()
    assert tl_final["escalation_level"] == "human_intervention"
    assert tl_final["human_intervention_required"] is True
    assert [e["to_level"] for e in tl_final["escalations"]] == [
        "supervisor",
        "senior_officer",
        "human_intervention",
    ]
