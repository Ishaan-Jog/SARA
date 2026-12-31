"""Extension 01: live policy and schema updates (V2 -> V3 rejected -> V4), using the sample bundles."""
import importlib.util
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from app.policy_updates import PolicyValidationError, validate_answers, validate_snapshot
from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, submit

_spec = importlib.util.spec_from_file_location(
    "policy_samples", Path(__file__).parent.parent / "scripts" / "make_policy_samples.py")
samples = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(samples)
BUNDLES = samples.all_bundles()
UPLOAD_NAMES = {"departments": "department_directory.csv", "categories": "grievance_category_master.csv",
                "local_rules": "local_rules.csv", "fields": "fields.csv"}


def as_kwargs(bundle):
    return {"departments_bytes": bundle["department_directory.csv"],
            "categories_bytes": bundle["grievance_category_master.csv"],
            "local_rules_bytes": bundle["local_rules.csv"], "fields_bytes": bundle["fields.csv"]}


def files(bundle):
    return {field: (name, bundle[name], "text/csv") for field, name in UPLOAD_NAMES.items()}


# ------------------------------------------------------------------ validation without a database

@pytest.mark.parametrize("version", ["V2", "V3", "V4"])
def test_sample_versions_are_valid(version):
    snap = validate_snapshot(version, **as_kwargs(BUNDLES[version]))
    assert len(snap.departments) == 21 and len(snap.categories) == 30


@pytest.mark.parametrize("problem,code", [
    ("duplicate_id", "DUPLICATE_ID"), ("unknown_department", "UNKNOWN_DEPARTMENT"),
    ("unknown_field", "UNKNOWN_FIELD"), ("unsafe_closure", "UNSAFE_CLOSURE"),
])
def test_broken_v3_is_rejected_with_a_reason(problem, code):
    with pytest.raises(PolicyValidationError) as caught:
        validate_snapshot("V3", **as_kwargs(BUNDLES[f"invalid_V3/{problem}"]))
    errors = [e.as_dict() for e in caught.value.errors]
    assert [e["code"] for e in errors] == [code]
    assert errors[0]["file"].endswith(".csv") and errors[0]["row"] >= 2 and errors[0]["message"]


def test_answer_rules():
    fields = {"affected_households": {"field_type": "integer", "constraint_spec": "1..500"},
              "road_type": {"field_type": "enum", "constraint_spec": "Main road|Lane|Highway"}}
    missing, invalid = validate_answers(["affected_households", "road_type", "landmark"], fields,
                                        {"affected_households": 900, "road_type": "Lane"})
    assert missing == ["landmark"] and set(invalid) == {"affected_households"}


# ------------------------------------------------------------------ the demo check through the API

def test_live_policy_update_keeps_the_case_and_asks_only_what_is_missing(test_env):
    client, connection = test_env
    seed_official_data(connection)
    make_officer(connection, "pwd_officer", "D001")
    admin, officer = login(client, "test_admin"), login(client, "pwd_officer")
    citizen, other = register_citizen(client, "ext01_citizen"), register_citizen(client, "ext01_other")

    # An open pothole case in Nanded under the baseline (Public Works, 5 days).
    case = submit(client, citizen, "C001", description="Deep pothole on the main road near the market.",
                  locality="Vazirabad", taluka="Nanded", pincode="431601")
    assert case["department"] == "Public Works Department" and case["missing_fields"] == []
    created = datetime.fromisoformat(case["created_at"])
    assert client.get("/policy/active", headers=admin).json()["version"] == "V1"

    # Only admins change policy; a dry run changes nothing.
    assert client.post("/policy/versions/V2/activate", headers=officer, files=files(BUNDLES["V2"])).status_code == 403
    dry = client.post("/policy/versions/V2/validate", headers=admin, files=files(BUNDLES["V2"]))
    assert dry.status_code == 200 and dry.json()["counts"] == {"departments": 21, "categories": 30, "local_rules": 1, "fields": 1}
    assert client.get("/policy/active", headers=admin).json()["version"] == "V1"

    # V2: new department, four days from the ORIGINAL submission, one new question.
    applied = client.post("/policy/versions/V2/activate", headers=admin, files=files(BUNDLES["V2"]))
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "activated" and applied.json()["work_orders_queued"] >= 1
    same = client.get(f"/complaints/{case['id']}", headers=citizen).json()
    assert same["id"] == case["id"] and same["department"] == "Road Inspection Department"
    assert datetime.fromisoformat(same["sla_deadline"]) == created + timedelta(days=4)
    assert same["policy_version"] == "V2" and same["missing_fields"] == ["landmark"]
    history = client.get(f"/complaints/{case['id']}/policy-history", headers=citizen).json()["history"]
    assert [h["policy_version"] for h in history] == ["V2"] and history[0]["reason_code"] == "LOCAL_RULE_UPDATE"

    # Applying the same update again changes nothing and queues no second work order.
    def work_orders():
        return connection.execute(text("SELECT count(*) FROM webhook_outbox WHERE complaint_id = :c AND event = 'work_order.policy_updated'"),
                                  {"c": case["id"]}).scalar()
    assert work_orders() == 1
    again = client.post("/policy/versions/V2/activate", headers=admin, files=files(BUNDLES["V2"])).json()
    assert again["status"] == "noop_idempotent" and work_orders() == 1

    # The citizen is asked only for what is missing.
    asked = client.get(f"/complaints/{case['id']}/questions", headers=citizen).json()
    assert [(q["field_id"], q["prompt"]) for q in asked["questions"]] == [("landmark", "What is the nearest landmark?")]
    assert client.get(f"/complaints/{case['id']}/questions", headers=other).status_code == 404

    # A broken V3 is explained and V2 stays in force.
    broken = client.post("/policy/versions/V3/activate", headers=admin, files=files(BUNDLES["invalid_V3/unknown_field"]))
    assert broken.status_code == 422
    body = broken.json()
    assert body["active_version"] == "V2" and body["errors"][0]["code"] == "UNKNOWN_FIELD"
    assert "water_meter_number" in body["errors"][0]["message"]
    assert client.get("/policy/active", headers=admin).json()["version"] == "V2"
    log = client.get("/policy/versions", headers=admin).json()["log"]
    assert [entry["outcome"] for entry in log[:3]] == ["rejected", "noop_idempotent", "activated"]

    # New complaints follow the active local rule immediately, without a restart.
    new = submit(client, citizen, "C001", description="Another pothole on the station road in Nanded.",
                 locality="Station Road", taluka="nanded", pincode="431601")
    assert new["department"] == "Road Inspection Department" and new["missing_fields"] == ["landmark"]
    assert datetime.fromisoformat(new["sla_deadline"]) - datetime.fromisoformat(new["created_at"]) == timedelta(days=4)
    elsewhere = submit(client, citizen, "C001", description="Pothole near the bus stand in Bhokar town.",
                       locality="Bus Stand", taluka="Bhokar")
    assert elsewhere["department"] == "Public Works Department"
    assert datetime.fromisoformat(elsewhere["sla_deadline"]) - datetime.fromisoformat(elsewhere["created_at"]) == timedelta(days=5)

    # Answering clears the question and closes a waiting "missing information" follow-up.
    make_officer(connection, "road_officer", "D021")
    road = login(client, "road_officer")
    follow = client.post("/followups", headers=road, json={"complaint_id": case["id"], "reason": "missing_info", "wait_hours": 24})
    assert follow.status_code == 201, follow.text
    bad = client.patch(f"/complaints/{case['id']}/answers", headers=citizen, json={"answers": {"landmark": "  "}}).json()
    assert bad["ready"] is False and bad["missing_fields"] == ["landmark"]
    good = client.patch(f"/complaints/{case['id']}/answers", headers=citizen, json={"answers": {"landmark": "Opposite Gurudwara gate"}}).json()
    assert good["ready"] is True and good["missing_fields"] == []
    assert client.get(f"/complaints/{case['id']}", headers=citizen).json()["answers"] == {"landmark": "Opposite Gurudwara gate"}
    status = connection.execute(text("SELECT status FROM citizen_followups WHERE id = :i"), {"i": follow.json()["id"]}).scalar()
    assert status == "answered"

    # V3 then V4 apply in order; V4 adds one more question and shortens the deadline to three days.
    assert client.post("/policy/versions/V3/activate", headers=admin, files=files(BUNDLES["V3"])).json()["status"] == "activated"
    v4 = client.post("/policy/versions/V4/activate", headers=admin, files=files(BUNDLES["V4"]))
    assert v4.status_code == 200 and v4.json()["status"] == "activated"
    after = client.get(f"/complaints/{case['id']}", headers=citizen).json()
    assert after["missing_fields"] == ["road_type"]  # the landmark answer is kept
    assert datetime.fromisoformat(after["sla_deadline"]) == created + timedelta(days=3)
    question = client.get(f"/complaints/{case['id']}/questions", headers=citizen).json()["questions"][0]
    assert question["field_type"] == "enum" and question["choices"] == ["Main road", "Lane", "Highway"]
    history = client.get(f"/complaints/{case['id']}/policy-history", headers=citizen).json()["history"]
    assert [h["policy_version"] for h in history] == ["V2", "V3", "V4"]


def test_local_rule_review_applies_to_new_complaints(test_env):
    client, connection = test_env
    seed_official_data(connection)
    admin, citizen = login(client, "test_admin"), register_citizen(client, "ext01_kandhar")
    assert client.post("/policy/versions/V3/activate", headers=admin, files=files(BUNDLES["V3"])).status_code == 200
    leak = submit(client, citizen, "C003", description="Water pipeline leaking near the Kandhar bus stand.",
                  locality="Bus Stand", taluka="Kandhar", pincode="431714")
    assert leak["missing_fields"] == ["affected_households"]
    queue = connection.execute(text("SELECT queue, reason_code FROM complaint_policy_decisions WHERE complaint_id = :c"),
                               {"c": leak["id"]}).one()
    assert tuple(queue) == ("HUMAN_REVIEW", "LOCAL_RULE_REQUIRE_REVIEW")
    too_many = client.patch(f"/complaints/{leak['id']}/answers", headers=citizen, json={"answers": {"affected_households": 900}}).json()
    assert too_many["ready"] is False and "between 1 and 500" in too_many["invalid_fields"]["affected_households"]
    asked = client.get(f"/complaints/{leak['id']}/questions", headers=citizen).json()["questions"]
    assert asked[0]["field_id"] == "affected_households" and asked[0]["error"] and (asked[0]["min"], asked[0]["max"]) == (1, 500)


def test_official_v4_flags_apply_to_new_complaints(test_env):
    """The official V4 marks C005 (water quality) sensitive and adds C031-C060. New complaints
    must follow the ACTIVE flags, not the V1 master."""
    client, connection = test_env
    seed_official_data(connection)
    admin, citizen = login(client, "test_admin"), register_citizen(client, "ext01_v4")
    v4 = Path(__file__).parent.parent / "data" / "policy_updates" / "V4"
    upload = {field: (name, (v4 / name).read_bytes(), "text/csv") for field, name in UPLOAD_NAMES.items()}

    def decision(cid):
        return tuple(connection.execute(text(
            "SELECT queue, reason_code FROM complaint_policy_decisions WHERE complaint_id = :c"), {"c": cid}).one())

    before = submit(client, citizen, "C005", description="Tap water is muddy and smells bad in our lane.",
                    locality="Gunj", taluka="Biloli")
    assert decision(before["id"]) == ("ROUTINE", "ELIGIBLE_ROUTINE")  # V1: not sensitive
    no_auto = submit(client, citizen, "C027", description="A storm flooded the road after heavy rain.",
                     locality="Main Road", taluka="Bhokar")
    assert decision(no_auto["id"]) == ("ROUTINE", "ELIGIBLE_ROUTINE")

    assert client.post("/policy/versions/V4/activate", headers=admin, files=upload).json()["status"] == "activated"
    # The open case is re-checked under V4 and protected.
    assert connection.execute(text("SELECT restricted FROM complaints WHERE id = :c"), {"c": before["id"]}).scalar() is True
    assert connection.execute(text("SELECT restricted FROM complaints WHERE id = :c"), {"c": no_auto["id"]}).scalar() is False
    assert decision(no_auto["id"]) == ("ROUTINE", "NOT_AUTO_RESOLUTION_ELIGIBLE")

    new_no_auto = submit(client, citizen, "C027", description="Heavy rain flooded the road again.",
                         locality="Main Road", taluka="Bhokar")
    assert connection.execute(text("SELECT restricted FROM complaints WHERE id = :c"), {"c": new_no_auto["id"]}).scalar() is False
    assert decision(new_no_auto["id"]) == ("ROUTINE", "NOT_AUTO_RESOLUTION_ELIGIBLE")
    make_officer(connection, "disaster_officer", "D019")
    disaster_officer = login(client, "disaster_officer")
    assert client.get(f"/complaints/{new_no_auto['id']}", headers=disaster_officer).status_code == 200
    security_cases = {row["complaint_id"] for row in client.get("/security/review", headers=admin).json()}
    assert no_auto["id"] not in security_cases and new_no_auto["id"] not in security_cases

    after = submit(client, citizen, "C005", description="Tap water is muddy again in our lane today.",
                   locality="Gunj", taluka="Biloli")
    assert decision(after["id"]) == ("RESTRICTED_REVIEW", "SENSITIVE_CATEGORY")
    assert connection.execute(text("SELECT restricted FROM complaints WHERE id = :c"), {"c": after["id"]}).scalar() is True

    tanker = client.post("/complaints", headers=citizen, json={
        "title": "Tanker missed", "description": "The water tanker did not come to our street today.",
        "category_code": "C032", "location": {"locality": "Gunj", "taluka": "Biloli", "pincode": "431710"}, "urgency": 3})
    assert tanker.status_code == 201, tanker.text
    assert tanker.json()["department"] == "Water Operations Cell"
    assert decision(tanker.json()["id"])[1] != "UNMAPPED_CATEGORY"
