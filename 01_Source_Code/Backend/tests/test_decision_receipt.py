"""AI Decision Receipt: built only from stored agent outputs and audit records."""
import json
import uuid

from sqlalchemy import text

from tests.test_api import login, register_citizen, test_env  # noqa: F401


def new_complaint(client, headers, words="Water pipeline leaking near the bus stand in Bhokar town 431801"):
    reply = client.post("/complaints", headers=headers, json={
        "title": "Water pipeline leakage", "description": words, "category_code": "water_leakage",
        "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"}, "urgency": 3})
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def test_receipt_is_for_staff_with_case_access_only(test_env):
    client, _ = test_env
    citizen = register_citizen(client, "receipt_owner")
    cid = new_complaint(client, citizen)
    assert client.get(f"/complaints/{cid}/receipt", headers=citizen).status_code == 403
    assert client.get(f"/complaints/{cid}/receipt", headers=login(client, "test_electrical")).status_code == 404
    assert client.get(f"/complaints/{cid}/receipt", headers={}).status_code == 401
    assert client.get(f"/complaints/{cid}/receipt", headers=login(client, "test_water")).status_code == 200


def test_receipt_before_the_agent_has_run_says_so(test_env):
    client, _ = test_env
    citizen = register_citizen(client, "receipt_norun")
    cid = new_complaint(client, citizen)
    r = client.get(f"/complaints/{cid}/receipt", headers=login(client, "test_water")).json()
    assert r["built_from"].startswith("stored agent outputs")
    assert r["agent_run"]["status"] == "queued"  # registered; the worker has not processed it yet
    assert r["understanding"]["category"]["code"] == "water_leakage"
    assert r["understanding"]["location"]["taluka"] == "Bhokar"
    assert any(u["item"] == "AI analysis" and "queued" in u["why"] for u in r["uncertain"])
    assert any(u["item"] == "Photo evidence" for u in r["uncertain"])
    # Either the real formula breakdown, or an honest "could not be scored".
    if r["sla"]["current"]:
        assert r["sla"]["current"]["factors"].keys() == {"T", "D", "H", "B"}
    else:
        assert any(u["item"] == "SLA risk" for u in r["uncertain"])


def test_receipt_reports_what_the_agents_actually_stored(test_env):
    client, connection = test_env
    citizen = register_citizen(client, "receipt_full")
    first = new_complaint(client, citizen, "Pipe burst near Bhokar bus stand since morning 431801")
    cid = new_complaint(client, citizen)
    run_id = uuid.uuid4()
    result = {
        "queue": "ROUTINE", "reason_code": "ELIGIBLE_ROUTINE",
        "agents": {"case_memory": "recommendation", "duplicates": "candidates", "sla": "assessed", "recurrence": "unavailable"},
        "case_memory": {"status": "recommendation", "cases": 2, "top_similarity": 0.83, "source_ids": ["G-101"],
                        "evidence": [{"grievance_id": "G-101", "similarity": 0.83}, {"grievance_id": "G-102", "similarity": 0.61}]},
        "duplicates": {"status": "candidates", "candidates": 1, "best_score": 0.91},
        "sla": {"status": "assessed", "risk": 0.42},
        "recurrence": {"status": "unavailable", "matches": 0},
        "actions": ["duplicate_proposals_created", "work_order_dispatched", "citizen_notified"],
    }
    connection.execute(text("""INSERT INTO agent_runs (run_id, complaint_id, source_hash, idempotency_key, status, attempts, result)
                               VALUES (:r, :c, :h, :k, 'completed', 1, CAST(:res AS jsonb))"""),
                       {"r": run_id, "c": cid, "h": "a" * 64, "k": f"receipt-{cid}", "res": json.dumps(result)})
    connection.execute(text("""INSERT INTO case_recommendations (complaint_id, run_id, source_hash, status, steps, source_ids, model)
                               VALUES (:c, :r, :h, 'recommendation', CAST(:steps AS jsonb), ARRAY['G-101'], 'test-model')"""),
                       {"c": cid, "r": run_id, "h": "a" * 64,
                        "steps": json.dumps([{"step": "Replace the damaged pipe joint", "source_id": "G-101"}])})
    connection.execute(text("""INSERT INTO duplicate_proposals (incoming_id, anchor_id, semantic_similarity, hours_apart, duplicate_score, status)
                               VALUES (:c, :a, 0.88, 2.5, 0.91, 'pending')"""), {"c": cid, "a": first})
    connection.execute(text("""INSERT INTO ai_audit_events (complaint_id, run_id, agent, action, model, confidence, reasoning)
                               VALUES (:c, :r, 'case-memory-agent', 'recommendation', 'test-model', 0.83,
                                       '1 grounded step(s) from 2 similar historical case(s); citations validated. Advisory only.')"""),
                       {"c": cid, "r": run_id})

    r = client.get(f"/complaints/{cid}/receipt", headers=login(client, "test_water")).json()
    assert r["agent_run"]["status"] == "completed" and r["agent_run"]["source"].startswith("agent_runs#")
    # Historical cases: references and similarity exactly as the agent stored them, best first.
    assert [(h["reference"], h["similarity"], h["cited_in_recommendation"]) for h in r["history"]["retrieved"]] == \
        [("G-101", 0.83, True), ("G-102", 0.61, False)]
    assert r["history"]["recommendation"]["cited_references"] == ["G-101"]
    # Duplicate: the stored scores and why it was suggested.
    proposal = r["duplicates"]["proposals"][0]
    assert (proposal["other_case"], proposal["similarity"], proposal["score"], proposal["status"]) == (first, 0.88, 0.91, "pending")
    assert "waiting for an admin" in proposal["why"]
    # Actions are split into proposed / human / executed, each with its source record.
    assert any("duplicate" in a["action"] for a in r["actions"]["proposed"])
    assert any(a["source"].startswith("case_recommendations#") for a in r["actions"]["proposed"])
    assert any(a["source"].startswith("ai_audit_events#") for a in r["actions"]["executed"])
    assert any(a["by"].startswith("CITIZEN") for a in r["actions"]["approved_by_human"])
    # Unavailable agents are reported, not hidden.
    assert any(u["item"] == "Recurrence" for u in r["uncertain"])
    assert r["sla"]["score_at_analysis"] == 0.42


def test_rejected_duplicate_shows_who_rejected_it_and_why(test_env):
    client, connection = test_env
    citizen = register_citizen(client, "receipt_rejected")
    a = new_complaint(client, citizen, "Pipe burst near Bhokar bus stand since morning 431801")
    b = new_complaint(client, citizen)
    admin_id = connection.execute(text("SELECT id FROM users WHERE username = 'test_admin'")).scalar()
    connection.execute(text("""INSERT INTO duplicate_proposals (incoming_id, anchor_id, semantic_similarity, hours_apart, duplicate_score,
                               status, reviewed_at, reviewed_by, review_note)
                               VALUES (:b, :a, 0.82, 30, 0.81, 'rejected', now(), :u, 'Different pipe, other side of the road')"""),
                       {"a": a, "b": b, "u": admin_id})
    r = client.get(f"/complaints/{b}/receipt", headers=login(client, "test_admin")).json()
    p = r["duplicates"]["proposals"][0]
    assert p["status"] == "rejected" and "test_admin" in p["why"] and "Different pipe" in p["why"]
    assert any("rejected" in h["decision"] for h in r["actions"]["approved_by_human"])


def test_restricted_case_receipt_stays_restricted(test_env):
    client, _ = test_env
    citizen = register_citizen(client, "receipt_restricted")
    cid = new_complaint(client, citizen, "Men harass women near the water tank every evening")
    assert client.get(f"/complaints/{cid}/receipt", headers=login(client, "test_water")).status_code == 404
