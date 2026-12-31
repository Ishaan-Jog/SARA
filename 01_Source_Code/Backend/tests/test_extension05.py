"""Extension 05: resumable drafts, one grievance per retried submission, and citizens who never reply."""
import uuid

import pytest
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, submit

CHAT_TEXT = "Water pipeline leaking near the bus stand in Bhokar town 431801 since two days"


def count_complaints(connection, username):
    return connection.execute(text(
        "SELECT count(*) FROM complaints c JOIN users u ON u.id = c.citizen_id WHERE u.username = :u"), {"u": username}).scalar()


@pytest.mark.parametrize("skip_pin", [False, True])
def test_unfinished_report_resumes_and_a_retried_submission_creates_one_grievance(test_env, skip_pin):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "ext05_citizen")

    # The chat saves an unfinished report as the citizen talks (client-chosen ID, safe to resend).
    draft_id = str(uuid.uuid4())
    partial = {"messages": [{"from": "citizen", "text": "Water pipe leaking"}], "category_code": "C003"}
    first = client.post("/drafts", headers=citizen, json={"draft_id": draft_id, "payload": partial})
    again = client.post("/drafts", headers=citizen, json={"draft_id": draft_id, "payload": partial})
    assert first.status_code == again.status_code == 201 and again.json()["id"] == draft_id
    assert "locality" in first.json()["missing_fields"]

    # Later, from another device: the draft is listed and resumes where it stopped.
    listed = client.get("/drafts", headers=citizen).json()["drafts"]
    assert [d["id"] for d in listed] == [draft_id]
    assert listed[0]["payload"]["messages"][0]["text"] == "Water pipe leaking"

    # The chat finishes; the draft carries the intake preview it came from.
    preview = client.post("/intake/extract", headers=citizen, json={"text": CHAT_TEXT})
    assert preview.status_code == 200, preview.text
    report_id = preview.json()["report_id"]
    final = {"title": "Pipeline leakage", "description": CHAT_TEXT, "category_code": "C003", "urgency": 3,
             "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"}, "report_id": report_id}
    if skip_pin:
        final["location"]["pincode"] = None
        final["skipped"] = ["pincode"]
        final["description"] = CHAT_TEXT.replace("431801 ", "")
    patched = client.patch(f"/drafts/{draft_id}", headers=citizen, json={"payload": final})
    assert patched.status_code == 200 and patched.json()["missing_fields"] == []

    # The connection drops after the server saved the grievance; the device retries with the same key.
    key = {"Idempotency-Key": str(uuid.uuid4())}
    sent = client.post(f"/drafts/{draft_id}/submit", headers={**citizen, **key})
    assert sent.status_code == 201, sent.text
    assert sent.json()["location"]["pincode"] == final["location"]["pincode"]
    retried = client.post(f"/drafts/{draft_id}/submit", headers={**citizen, **key})
    assert retried.status_code == 200 and retried.json()["id"] == sent.json()["id"]
    assert count_complaints(connection, "ext05_citizen") == 1

    # The intake preview is linked to the same grievance (Extension 02 path kept).
    linked = connection.execute(text("SELECT complaint_id FROM intake_reports WHERE id = :r"), {"r": report_id}).scalar()
    assert linked == sent.json()["id"]
    # A submitted draft no longer shows as unfinished, cannot be edited and is not discarded.
    assert client.get("/drafts", headers=citizen).json()["drafts"][0]["status"] == "submitted"
    assert client.patch(f"/drafts/{draft_id}", headers=citizen, json={"payload": {"title": "x"}}).status_code == 404
    assert client.post(f"/drafts/{draft_id}/discard", headers=citizen).status_code == 404


def test_drafts_are_private_and_can_be_discarded(test_env):
    client, connection = test_env
    seed_official_data(connection)
    owner, other = register_citizen(client, "ext05_owner"), register_citizen(client, "ext05_other")
    draft = client.post("/drafts", headers=owner, json={"payload": {"title": "Streetlight out"}}).json()
    assert client.post(f"/drafts/{draft['id']}/discard", headers=other).status_code == 404
    assert client.post("/drafts", headers=other, json={"draft_id": draft["id"], "payload": {}}).status_code == 409
    assert client.post(f"/drafts/{draft['id']}/discard", headers=owner).json()["status"] == "discarded"
    assert client.get("/drafts", headers=owner).json()["drafts"] == []
    bad = client.post("/drafts", headers=owner, json={"payload": {**{"title": "Pipeline leakage", "description": CHAT_TEXT,
                      "category_code": "C003", "locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"},
                      "report_id": "not-a-uuid"}}).json()
    assert client.post(f"/drafts/{bad['id']}/submit", headers=owner).status_code == 422


def test_citizen_who_never_replies_is_reminded_then_flagged_and_the_case_stays_open(test_env):
    client, connection = test_env
    seed_official_data(connection)
    make_officer(connection, "water_ext05", "D002")
    make_officer(connection, "power_ext05", "D005")
    officer, power, admin = login(client, "water_ext05"), login(client, "power_ext05"), login(client, "test_admin")
    citizen, stranger = register_citizen(client, "ext05_silent"), register_citizen(client, "ext05_stranger")
    case = submit(client, citizen, "C003")

    # Only the case's own department can ask the citizen.
    assert client.post("/followups", headers=power, json={"complaint_id": case["id"], "reason": "missing_info"}).status_code == 404
    asked = client.post("/followups", headers=officer, json={"complaint_id": case["id"], "reason": "missing_info", "wait_hours": 0})
    assert asked.status_code == 201, asked.text
    assert [f["complaint_id"] for f in client.get("/followups/mine", headers=citizen).json()["followups"]] == [case["id"]]
    assert client.get("/followups/mine", headers=stranger).json()["followups"] == []
    assert client.get("/followups", headers=power).json()["followups"] == []

    # Simulated clock: two reminders a day apart, then a person is asked to look. Nothing closes.
    t0 = datetime.now(timezone.utc) + timedelta(minutes=1)
    actions = []
    for hours in (0, 24, 48, 72):
        result = client.post("/followups/scan", headers=admin, json={"as_of": (t0 + timedelta(hours=hours)).isoformat()}).json()
        actions.append([d["action"] for d in result["details"]])
    assert actions == [["reminded"], ["reminded"], ["escalated_human"], []]
    row = client.get(f"/followups?complaint_id={case['id']}", headers=officer).json()["followups"][0]
    assert row["status"] == "escalated_human" and row["reminder_count"] == 2
    assert client.get(f"/complaints/{case['id']}", headers=citizen).json()["status"] == "Assigned"
    templates = connection.execute(text(
        "SELECT template FROM notification_outbox WHERE complaint_id = :c AND template LIKE 'followup%' ORDER BY id"),
        {"c": case["id"]}).scalars().all()
    assert templates == ["followup_reminder_missing_info", "followup_reminder_missing_info", "followup_no_reply_human_attention"]
    audit = [a["action"] for a in client.get(f"/complaints/{case['id']}/audit-logs", headers=officer).json()]
    assert any("Silence does not close the case" in a for a in audit)

    # Only the citizen who filed it can reply; a reply closes the follow-up, not the case.
    assert client.post(f"/followups/{case['id']}/answered", headers=stranger, json={"message": "hi"}).status_code == 404
    reply = client.post(f"/followups/{case['id']}/answered", headers=citizen, json={"message": "The leak is near the school gate."})
    assert reply.status_code == 200 and reply.json()["closed_followups"] == 1
    assert client.get("/followups/mine", headers=citizen).json()["followups"] == []
    audit = [a["action"] for a in client.get(f"/complaints/{case['id']}/audit-logs", headers=officer).json()]
    assert "Citizen replied: The leak is near the school gate." in audit


def test_urgent_case_goes_to_a_person_after_one_reminder(test_env):
    client, connection = test_env
    seed_official_data(connection)
    make_officer(connection, "water_urgent", "D002")
    officer, admin = login(client, "water_urgent"), login(client, "test_admin")
    citizen = register_citizen(client, "ext05_urgent")
    case = submit(client, citizen, "C003", urgency=5)
    client.post("/followups", headers=officer, json={"complaint_id": case["id"], "reason": "confirm_resolution", "wait_hours": 0})
    t0 = datetime.now(timezone.utc) + timedelta(minutes=1)
    first = client.post("/followups/scan", headers=admin, json={"as_of": t0.isoformat()}).json()
    second = client.post("/followups/scan", headers=admin, json={"as_of": (t0 + timedelta(hours=24)).isoformat()}).json()
    assert [d["action"] for d in first["details"]] == ["reminded"]
    assert second["details"] == [{"followup_id": second["details"][0]["followup_id"], "complaint_id": case["id"],
                                  "action": "escalated_human", "urgent": True}]
    audience = connection.execute(text(
        "SELECT audience FROM notification_outbox WHERE template = 'followup_no_reply_human_attention' AND complaint_id = :c"),
        {"c": case["id"]}).scalar()
    assert audience == "supervisor"

    # Confirming or disputing a resolution is the citizen's answer to a confirm_resolution follow-up.
    client.patch(f"/complaints/{case['id']}/status", headers=officer, json={"status": "In Progress"})
    client.patch(f"/complaints/{case['id']}/status", headers=officer, json={"status": "Resolved", "resolution_note": "Pipe joint replaced."})
    assert client.post(f"/complaints/{case['id']}/confirm-resolution", headers=citizen).status_code == 200
    status = connection.execute(text("SELECT status FROM citizen_followups WHERE complaint_id = :c"), {"c": case["id"]}).scalar()
    assert status == "answered"
