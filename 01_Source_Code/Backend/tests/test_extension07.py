"""Extension 07: a dispute reopens the same grievance and moves it up one level; missed
deadlines move it up again; a missed senior deadline flags human intervention.
Runs through the API with a simulated clock, inside the rolled-back test transaction."""
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, submit

V4 = Path(__file__).parent.parent / "data" / "policy_updates" / "V4"
UPLOAD = {"departments": "department_directory.csv", "categories": "grievance_category_master.csv",
          "local_rules": "local_rules.csv", "fields": "fields.csv"}


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_dispute_then_missed_deadlines_under_one_id(test_env):
    client, connection = test_env
    seed_official_data(connection)
    make_officer(connection, "water_ext07", "D002")
    make_officer(connection, "power_ext07", "D005")
    officer, other, admin = login(client, "water_ext07"), login(client, "power_ext07"), login(client, "test_admin")
    citizen = register_citizen(client, "ext07_citizen")

    case = submit(client, citizen, "C003")
    created = case["created_at"]
    first_deadline = case["sla_deadline"]
    client.patch(f"/complaints/{case['id']}/status", headers=officer, json={"status": "In Progress"})
    done = client.patch(f"/complaints/{case['id']}/status", headers=officer,
                        json={"status": "Resolved", "resolution_note": "Pipe joint replaced and tested."})
    assert done.status_code == 200, done.text

    # 1. The citizen disputes: same ID, reopened, moved to the supervisor with a new deadline.
    reopened = client.post(f"/complaints/{case['id']}/reopen", headers=citizen)
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["id"] == case["id"] and reopened.json()["status"] == "Reopened"
    timeline = client.get(f"/escalations/{case['id']}/timeline", headers=officer).json()
    assert timeline["escalation_level"] == "supervisor" and timeline["reopen_count"] == 1
    assert timeline["escalations"][0]["trigger_type"] == "dispute"
    assert timeline["escalations"][0]["triggered_by"] == "CITIZEN"
    assert at(timeline["escalations"][0]["previous_deadline"]) == at(first_deadline)
    supervisor_deadline = at(timeline["current_deadline"])

    # Only staff who can see the case read its timeline; only admins run the clock.
    assert client.get(f"/escalations/{case['id']}/timeline", headers=other).status_code == 404
    assert client.get(f"/escalations/{case['id']}/timeline", headers=citizen).status_code == 403
    assert client.post("/escalations/sweep", headers=officer, json={}).status_code == 403

    # 2. Simulated clock: the supervisor misses the deadline -> senior officer.
    late = (supervisor_deadline + timedelta(minutes=1)).isoformat()
    swept = client.post("/escalations/sweep", headers=admin, json={"as_of": late, "complaint_id": case["id"]}).json()
    assert [(e["from_level"], e["to_level"]) for e in swept["escalations"]] == [("supervisor", "senior_officer")]
    # Each trigger is processed once.
    again = client.post("/escalations/sweep", headers=admin, json={"as_of": late, "complaint_id": case["id"]}).json()
    assert again["escalated_count"] == 0

    # 3. The senior officer misses the deadline -> human intervention.
    senior_deadline = at(client.get(f"/escalations/{case['id']}/timeline", headers=officer).json()["current_deadline"])
    final = client.post("/escalations/sweep", headers=admin,
                        json={"as_of": (senior_deadline + timedelta(minutes=1)).isoformat(), "complaint_id": case["id"]}).json()
    assert final["escalations"][0]["to_level"] == "human_intervention"
    assert final["escalations"][0]["human_intervention_required"] is True

    # 4. One ID, original age kept, every previous deadline and reason kept, each new owner notified once.
    timeline = client.get(f"/escalations/{case['id']}/timeline", headers=officer).json()
    assert timeline["complaint_id"] == case["id"] and at(timeline["original_created_at"]) == at(created)
    events = timeline["escalations"]
    assert [e["to_level"] for e in events] == ["supervisor", "senior_officer", "human_intervention"]
    assert at(events[1]["previous_deadline"]) == at(events[0]["new_deadline"])
    assert at(events[2]["previous_deadline"]) == at(events[1]["new_deadline"])
    assert all(e["reason"] for e in events) and timeline["human_intervention_required"] is True
    audiences = connection.execute(text(
        "SELECT audience FROM notification_outbox WHERE complaint_id = :c AND template LIKE 'escalation.%' ORDER BY id"),
        {"c": case["id"]}).scalars().all()
    assert audiences == ["supervisor", "senior_officer", "human_intervention"]
    # Nothing closes the case; the citizen's evidence of the dispute stays in the audit trail.
    assert client.get(f"/complaints/{case['id']}", headers=citizen).json()["status"] == "Reopened"


def test_escalation_hours_come_from_the_active_policy(test_env):
    client, connection = test_env
    seed_official_data(connection)
    admin, citizen = login(client, "test_admin"), register_citizen(client, "ext07_v4")
    files = {field: (name, (V4 / name).read_bytes(), "text/csv") for field, name in UPLOAD.items()}
    assert client.post("/policy/versions/V4/activate", headers=admin, files=files).json()["status"] == "activated"

    # Official V4: potholes (C001) escalate after 12 h at supervisor level and 6 h at senior level.
    case = submit(client, citizen, "C001", locality="Lahan", taluka="Ardhapur")
    missed = at(case["sla_deadline"]) + timedelta(minutes=1)
    first = client.post("/escalations/sweep", headers=admin, json={"as_of": missed.isoformat(), "complaint_id": case["id"]}).json()
    step = first["escalations"][0]
    assert step["trigger_type"] == "sla_miss" and step["to_level"] == "supervisor"
    assert at(step["new_deadline"]) - missed == timedelta(hours=12)
    second_at = at(step["new_deadline"]) + timedelta(minutes=1)
    second = client.post("/escalations/sweep", headers=admin, json={"as_of": second_at.isoformat(), "complaint_id": case["id"]}).json()
    assert at(second["escalations"][0]["new_deadline"]) - second_at == timedelta(hours=6)
