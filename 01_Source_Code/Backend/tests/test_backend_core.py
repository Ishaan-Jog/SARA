"""Integration tests for the backend core: official catalog + policy engine,
restricted visibility, AI-9 orchestration, SLA intelligence, outboxes and the
confirm / dispute loop. Uses the PostgreSQL test database; no paid API calls."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.ai.case_memory import RecommendationDraft, RecommendationStep, validate_references
from app.ai.history_index import store_case_embedding
from app.ai.history_ingest import insert_snapshot, load_dataset
from app.ai.llm import LLMError
from app.catalog_sync import sync_catalog
from app.models import Department, User
from app.orchestration import delivery, jobs
from app.orchestration.orchestrator import Dependencies, process_batch
from app.security import hash_password
from tests.test_api import TEST_PASSWORD, login, register_citizen, test_env  # noqa: F401

VECTOR = np.zeros(1536, dtype=np.float32)
VECTOR[0] = 1.0


def session_factory(connection):
    return lambda: Session(bind=connection, join_transaction_mode="create_savepoint")


def seed_official_data(connection, history_category="C003"):
    """Load the official CSVs, sync the live catalog, embed a few eligible history rows."""
    with session_factory(connection)() as db:
        insert_snapshot(db, load_dataset(Path("data")))
        sync_catalog(db)
        ids = db.scalars(text(
            "SELECT grievance_id FROM demo_rag_eligible WHERE category_id = :c ORDER BY grievance_id LIMIT 3"
        ), {"c": history_category}).all()
        for gid in ids:
            store_case_embedding(db, gid, VECTOR)
        db.commit()
    return ids


def make_officer(connection, username, external_department_id, clearance=False):
    with session_factory(connection)() as db:
        dept = db.scalars(select(Department).where(
            Department.external_department_id == external_department_id)).one()
        db.add(User(username=username, password_hash=hash_password(TEST_PASSWORD), role="officer",
                    department_id=dept.id, restricted_clearance=clearance))
        db.commit()


def fake_recommend(request, policy, cases):
    case = cases[0]
    draft = RecommendationDraft(steps=[RecommendationStep(
        action="Schedule a field inspection of the reported pipeline section.",
        source_id=case.grievance_id, evidence_quote=case.resolution_text[:30])])
    validate_references(draft, cases)  # same citation check the real generator runs
    return draft


def deps_for(connection, embed=None, now=None):
    calls = []

    def default_embed(value):
        calls.append(value)
        return VECTOR

    deps = Dependencies(session_factory=session_factory(connection), embed=embed or default_embed,
                        recommend=fake_recommend, chat_model="test-model", concurrent=False)
    if now:
        deps.now = now
    return deps, calls


def submit(client, headers, category_code, description="Water pipeline leaking near the bus stand road.",
           locality="Bus Stand", taluka="Bhokar", urgency=3, pincode="431801", **extra):
    response = client.post("/complaints", headers=headers, json={
        "title": "Civic complaint report", "description": description, "category_code": category_code,
        "location": {"locality": locality, "taluka": taluka, "pincode": pincode},
        "urgency": urgency, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def fetch(connection, sql, **params):
    return [dict(r) for r in connection.execute(text(sql), params).mappings().all()]


# ------------------------------------------------------------------ catalog + policy

def test_catalog_sync_policy_and_restricted_visibility(test_env):
    client, connection = test_env
    seed_official_data(connection)
    with session_factory(connection)() as db:  # idempotent second sync
        again = sync_catalog(db)
        db.commit()
    assert again == {"departments": 20, "categories": 30, "practice_categories_moved": 0,
                     "complaints_moved": 0, "officers_moved": 0}

    citizen = register_citizen(client, "policy_citizen")
    sensitive = submit(client, citizen, "C017", description="A man follows women near the market every evening.")
    routine = submit(client, citizen, "C003")
    low_conf = submit(client, citizen, "C003", intake_confidence=0.3)
    hinted = submit(client, citizen, "C003", intake_sensitive_hint=True)

    decisions = {r["complaint_id"]: r for r in fetch(connection, "SELECT * FROM complaint_policy_decisions")}
    assert decisions[sensitive["id"]]["queue"] == "RESTRICTED_REVIEW"
    assert decisions[sensitive["id"]]["external_ai_allowed"] is False
    assert decisions[routine["id"]]["reason_code"] == "ELIGIBLE_ROUTINE"
    assert decisions[low_conf["id"]]["reason_code"] == "LOW_CONFIDENCE"
    assert decisions[hinted["id"]]["reason_code"] == "MODEL_FLAGGED_SENSITIVE"

    queued = fetch(connection, "SELECT complaint_id FROM agent_runs WHERE status = 'queued'")
    assert {sensitive["id"], routine["id"]} <= {r["complaint_id"] for r in queued}

    sensitive_dept = fetch(connection, "SELECT responsible_department_id AS d FROM demo_categories "
                                       "WHERE category_id = 'C017'")[0]["d"]
    make_officer(connection, "plain_officer", sensitive_dept)
    make_officer(connection, "cleared_officer", sensitive_dept, clearance=True)
    plain, cleared, admin = (login(client, u) for u in ("plain_officer", "cleared_officer", "test_admin"))

    assert client.get(f"/complaints/{sensitive['id']}", headers=plain).status_code == 404
    assert client.get(f"/complaints/{sensitive['id']}", headers=cleared).status_code == 200
    assert client.get(f"/complaints/{sensitive['id']}", headers=admin).status_code == 200
    assert client.get("/review-queue?queue=RESTRICTED_REVIEW", headers=plain).status_code == 403
    restricted = client.get("/review-queue?queue=RESTRICTED_REVIEW", headers=cleared).json()
    assert [r["id"] for r in restricted] == [sensitive["id"]]
    assert restricted[0]["title"] == "[Identity-protected case]"


# ------------------------------------------------------------------ orchestration

def test_orchestration_routine_case_end_to_end(test_env):
    client, connection = test_env
    history_ids = seed_official_data(connection)
    citizen = register_citizen(client, "routine_citizen")
    complaint = submit(client, citizen, "C003")
    deps, calls = deps_for(connection)

    done = process_batch(deps)
    assert done == [{"job_id": done[0]["job_id"], "complaint_id": complaint["id"], "status": "completed"}]
    assert len(calls) == 1  # one embedding call

    rec = fetch(connection, "SELECT * FROM case_recommendations WHERE complaint_id = :id", id=complaint["id"])
    assert rec[0]["status"] == "recommendation"
    assert set(rec[0]["source_ids"]) <= set(history_ids)

    events = fetch(connection, "SELECT * FROM ai_audit_events WHERE complaint_id = :id ORDER BY id",
                   id=complaint["id"])
    assert {e["agent"] for e in events} >= {"policy-agent", "case-memory-agent", "action-agent"}
    for e in events:  # the brief's audit format
        assert e["actor"] == "AI_SYSTEM" and e["model"] and e["reasoning"] and e["created_at"]

    hooks = fetch(connection, "SELECT * FROM webhook_outbox WHERE complaint_id = :id", id=complaint["id"])
    assert [h["event"] for h in hooks] == ["work_order.created"]
    assert hooks[0]["mock_webhook_id"].startswith("MOCK-WEBHOOK-")
    assert hooks[0]["payload"]["priority"]["score"] > 0
    notes = fetch(connection, "SELECT audience, template FROM notification_outbox WHERE complaint_id = :id",
                  id=complaint["id"])
    assert {"audience": "citizen", "template": "registered_and_routed"} in notes

    result = fetch(connection, "SELECT result FROM agent_runs WHERE complaint_id = :id", id=complaint["id"])[0]
    assert "error" not in result["result"]["agents"].values(), result  # every agent ran cleanly

    # AI never changes the complaint's status
    assert client.get(f"/complaints/{complaint['id']}", headers=citizen).json()["status"] == "Assigned"

    # Idempotent: the same version is not queued or acted on twice
    with session_factory(connection)() as db:
        assert jobs.enqueue_run(db, complaint["id"], fetch(
            connection, "SELECT source_hash FROM agent_runs WHERE complaint_id = :id",
            id=complaint["id"])[0]["source_hash"]) is False
    assert process_batch(deps) == []

    analysis = client.get(f"/complaints/{complaint['id']}/analysis", headers=login(client, "test_admin"))
    assert analysis.status_code == 200
    body = analysis.json()
    assert body["policy"]["queue"] == "ROUTINE" and body["recommendations"] and body["ai_audit"]
    assert client.get(f"/complaints/{complaint['id']}/analysis", headers=citizen).status_code == 403


def test_restricted_case_never_reaches_external_ai(test_env):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "restricted_citizen")
    complaint = submit(client, citizen, "C017", description="My supervisor harasses me at the ration office daily.")

    def forbidden_embed(_value):
        raise AssertionError("restricted text must never be embedded")

    deps, _ = deps_for(connection, embed=forbidden_embed)
    assert [d["status"] for d in process_batch(deps)] == ["needs_review"]

    notes = fetch(connection, "SELECT audience, payload FROM notification_outbox WHERE complaint_id = :id",
                  id=complaint["id"])
    restricted = [n for n in notes if n["audience"] == "restricted_queue"]
    assert restricted and "harass" not in str(restricted[0]["payload"]).lower()
    hooks = fetch(connection, "SELECT event, payload FROM webhook_outbox WHERE complaint_id = :id", id=complaint["id"])
    assert hooks[0]["event"] == "restricted_case.assigned"
    assert set(hooks[0]["payload"]) == {"complaint_id", "reason_code"}
    assert not fetch(connection, "SELECT 1 FROM complaint_embeddings WHERE complaint_id = :id", id=complaint["id"])


def test_duplicates_and_sla_alert_through_orchestration(test_env):
    client, connection = test_env
    seed_official_data(connection)
    first = submit(client, register_citizen(client, "dup_one"), "C003", urgency=5)
    second = submit(client, register_citizen(client, "dup_two"), "C003", urgency=5)

    # Make the second report nearly due so the SLA agent raises an alert.
    connection.execute(text("UPDATE complaints SET created_at = sla_deadline - interval '2 hours' WHERE id = :id"),
                       {"id": second["id"]})
    connection.execute(text("UPDATE complaints SET created_at = sla_deadline - interval '3 hours' WHERE id = :id"),
                       {"id": first["id"]})
    deadline_before = fetch(connection, "SELECT sla_deadline, status FROM complaints WHERE id = :id", id=second["id"])

    deps, _ = deps_for(connection)
    assert {d["status"] for d in process_batch(deps)} == {"completed"}
    for run in fetch(connection, "SELECT result FROM agent_runs"):
        assert "error" not in run["result"]["agents"].values(), run

    proposals = fetch(connection, "SELECT * FROM duplicate_proposals WHERE incoming_id = :id", id=second["id"])
    assert len(proposals) == 1 and proposals[0]["anchor_id"] == first["id"]
    assert proposals[0]["status"] == "pending"  # grouping still needs an admin

    alerts = fetch(connection, "SELECT * FROM sla_risk_alerts WHERE complaint_id = :id", id=second["id"])
    assert alerts and alerts[0]["active"]
    assert "critical_urgency" in alerts[0]["alert_details"]["alert_reasons"]
    events = {e["event"] for e in fetch(connection, "SELECT event FROM webhook_outbox WHERE complaint_id = :id",
                                        id=second["id"])}
    assert events == {"work_order.created", "escalation.sla_risk"}
    assert fetch(connection, "SELECT sla_deadline, status FROM complaints WHERE id = :id",
                 id=second["id"]) == deadline_before  # advisory only

    admin = login(client, "test_admin")
    risk = client.get(f"/sla/risks/{second['id']}", headers=admin)
    assert risk.status_code == 200, risk.text
    risk = risk.json()
    assert set(risk["risk"]["factors"]) == {"T", "D", "H", "B"}
    assert client.post("/sla/scan", headers=admin).json()["alerted"] >= 1
    assert client.post("/sla/scan", headers=admin).json()["alerted"] >= 1  # idempotent re-scan
    assert len(fetch(connection, "SELECT 1 FROM sla_risk_alerts WHERE complaint_id = :id", id=second["id"])) == 1
    assert client.get("/sla/alerts", headers=login(client, "dup_one")).status_code == 403

    # Admin approves the AI-proposed link; both complaints keep their own IDs.
    review = client.post(f"/duplicates/proposals/{proposals[0]['id']}/decision", headers=admin,
                         json={"decision": "approve", "note": "Same leak at the bus stand"})
    assert review.status_code == 200, review.text
    members = fetch(connection, "SELECT complaint_id FROM incident_members ORDER BY complaint_id")
    assert [m["complaint_id"] for m in members] == sorted([first["id"], second["id"]])


def test_transient_failures_retry_then_fail_without_touching_complaint(test_env):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "retry_citizen")
    complaint = submit(client, citizen, "C003")

    def broken_embed(_value):
        raise LLMError("provider outage")

    clock = {"now": datetime.now(timezone.utc)}
    deps, _ = deps_for(connection, embed=broken_embed, now=lambda: clock["now"])
    statuses = []
    for _ in range(3):
        statuses += [d["status"] for d in process_batch(deps)]
        clock["now"] += timedelta(hours=1)
    # Retried twice; the last attempt carries on without the model instead of dropping all actions.
    assert statuses == ["retry_pending", "retry_pending", "completed"]
    run = fetch(connection, "SELECT attempts, status, result FROM agent_runs WHERE complaint_id = :id",
                id=complaint["id"])[0]
    assert run["attempts"] == 3 and run["status"] == "completed"
    assert run["result"]["case_memory"]["status"] == "unavailable"
    assert "citizen_notified" in run["result"]["actions"]
    assert client.get(f"/complaints/{complaint['id']}", headers=citizen).json()["status"] == "Assigned"


def test_without_an_openai_key_actions_still_run(test_env):
    """No OPENAI_API_KEY: the policy gate, notifications and work orders still happen;
    case memory and duplicates are reported as unavailable."""
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "offline_citizen")
    complaint = submit(client, citizen, "C003")
    deps, _ = deps_for(connection)
    deps.embed, deps.recommend, deps.chat_model = None, None, "offline"
    assert [d["status"] for d in process_batch(deps)] == ["completed"]
    run = fetch(connection, "SELECT result FROM agent_runs WHERE complaint_id = :id", id=complaint["id"])[0]["result"]
    assert run["case_memory"]["status"] == "unavailable" and run["duplicates"]["status"] == "unavailable"
    assert "citizen_notified" in run["actions"]
    queued = fetch(connection, "SELECT count(*) AS n FROM webhook_outbox WHERE complaint_id = :id", id=complaint["id"])[0]["n"]
    assert queued >= 1


def test_recurrence_finds_resolved_repeat_in_same_place(test_env):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "recurrence_citizen")
    officer_dept = fetch(connection, "SELECT responsible_department_id AS d FROM demo_categories "
                                     "WHERE category_id = 'C003'")[0]["d"]
    make_officer(connection, "water_official", officer_dept)
    officer = login(client, "water_official")

    old = submit(client, citizen, "C003")
    deps, _ = deps_for(connection)
    process_batch(deps)
    resolve(client, old["id"], officer)
    connection.execute(text("UPDATE complaints SET resolved_at = now() - interval '20 days', "
                            "created_at = now() - interval '25 days' WHERE id = :id"), {"id": old["id"]})

    new = submit(client, citizen, "C003")
    process_batch(deps)
    run = fetch(connection, "SELECT result FROM agent_runs WHERE complaint_id = :id", id=new["id"])[0]["result"]
    assert run["recurrence"] == {"status": "recurring", "matches": 1}
    admin = login(client, "test_admin")
    detail = client.get(f"/sla/risks/{new['id']}", headers=admin).json()
    assert detail["recurrence"]["matches"][0]["complaint_id"] == old["id"]


# ------------------------------------------------------------------ citizen loop + delivery

def resolve(client, complaint_id, officer):
    for status in ("In Progress", "Resolved"):
        body = {"status": status}
        if status == "Resolved":
            body["resolution_note"] = "Pipeline joint replaced and pressure tested."
        assert client.patch(f"/complaints/{complaint_id}/status", headers=officer, json=body).status_code == 200


def test_citizen_confirm_closes_and_dispute_reopens(test_env):
    client, connection = test_env
    citizen = register_citizen(client, "loop_citizen")
    officer = login(client, "test_water")
    payload = dict(category_code="water_leakage", description="Water pipeline leaking near the road.",
                   locality="Pimpri", taluka="Haveli", urgency=4)
    confirmed = submit(client, citizen, **payload)
    disputed = submit(client, citizen, **payload)

    assert client.post(f"/complaints/{confirmed['id']}/confirm-resolution", headers=citizen).status_code == 409
    resolve(client, confirmed["id"], officer)
    resolve(client, disputed["id"], officer)
    assert client.post(f"/complaints/{confirmed['id']}/confirm-resolution", headers=officer).status_code == 403

    closed = client.post(f"/complaints/{confirmed['id']}/confirm-resolution", headers=citizen)
    assert closed.status_code == 200 and closed.json()["status"] == "Closed"
    assert client.post(f"/complaints/{confirmed['id']}/reopen", headers=citizen).status_code == 409

    reopened = client.post(f"/complaints/{disputed['id']}/reopen", headers=citizen)
    assert reopened.json()["status"] == "Reopened"
    events = fetch(connection, "SELECT complaint_id, event FROM webhook_outbox ORDER BY id")
    assert {"complaint_id": confirmed["id"], "event": "work_order.closed"} in events
    assert {"complaint_id": disputed["id"], "event": "work_order.reopened"} in events


def test_delivery_is_simulated_unless_local(test_env, monkeypatch):
    client, connection = test_env
    citizen = register_citizen(client, "delivery_citizen")
    officer = login(client, "test_water")
    c = submit(client, citizen, "water_leakage", locality="Pimpri", taluka="Haveli")
    resolve(client, c["id"], officer)
    client.post(f"/complaints/{c['id']}/reopen", headers=citizen)

    monkeypatch.setenv("MOCK_WEBHOOK_URL", "https://example.com/hook")
    with session_factory(connection)() as db, pytest.raises(ValueError):
        delivery.deliver_pending(db)

    monkeypatch.delenv("MOCK_WEBHOOK_URL")
    with session_factory(connection)() as db:
        counts = delivery.deliver_pending(db)
        db.commit()
    assert counts["webhooks_simulated"] >= 1 and counts["notifications_simulated"] >= 1

    sent = []
    monkeypatch.setenv("MOCK_WEBHOOK_URL", "http://localhost:9000/hook")
    client.post(f"/complaints/{c['id']}/reopen", headers=citizen)  # 409: not resolved; nothing new
    resolve(client, c["id"], officer)
    client.post(f"/complaints/{c['id']}/reopen", headers=citizen)
    with session_factory(connection)() as db:
        counts = delivery.deliver_pending(db, post=lambda url, body: sent.append((url, body)))
        db.commit()
    assert counts["webhooks_delivered"] == 1 and sent[0][1]["event"] == "work_order.reopened"
