"""Extension 06: recurring hotspots and possible root causes."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.ai.hotspots import Report, analyse_area, build_incidents, find_hotspots, related
from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, submit

T0 = datetime(2026, 1, 5, 9, tzinfo=timezone.utc)
AS_OF = datetime(2026, 12, 1, tzinfo=timezone.utc)
NAMES = {"C001": "Potholes / damaged roads", "C003": "Pipeline leakage", "C013": "Delayed certificate"}


def rep(ref, day, repaired_day=None, category="C003", locality="Gandhi Chowk", taluka="Nanded", pincode="431601"):
    return Report(ref=ref, source="live", category=category, category_name=NAMES[category], department="D002",
                  taluka=taluka, locality=locality, pincode=pincode, status="Resolved" if repaired_day else "Assigned",
                  reported_at=T0 + timedelta(days=day),
                  repaired_at=T0 + timedelta(days=repaired_day) if repaired_day is not None else None)


# ------------------------------------------------------------------ the demo check

ONE_LEAK = [rep("#1", 0, 3), rep("#2", 0.5, 3), rep("#3", 1, 4), rep("#4", 2, 3)]
LEAKS_MONTHS_APART = [rep("#11", 0, 4), rep("#12", 95, 99), rep("#13", 190, 193)]


def test_several_reports_of_one_leak_are_one_incident():
    result = analyse_area(ONE_LEAK)
    assert result["classification"] == "single_incident"
    assert result["incident_count"] == 1 and result["report_count"] == 4
    assert result["returns_after_repair"] == 0
    assert result["hypothesis"] is None and result["confidence"] is None
    assert "one incident reported several times, not a recurring problem" in result["explanation"]


def test_separate_leaks_months_apart_are_recurring():
    result = analyse_area(LEAKS_MONTHS_APART)
    assert result["classification"] == "recurring"
    assert result["incident_count"] == 3 and result["returns_after_repair"] == 2
    assert [i["days_after_repair"] for i in result["incidents"]] == [None, 91, 91]
    assert result["incidents"][1]["follows_incident"] == 1
    assert result["cases"] == ["#11", "#12", "#13"]
    assert result["incidents"][0]["first_reported"] == "2026-01-05" and result["incidents"][0]["repaired_on"] == "2026-01-09"
    assert "pipe" in result["hypothesis"]["cause"] and result["hypothesis"]["inspection"]
    assert result["confidence"]["level"] == "high"
    assert any("taluka and locality name only" in u for u in result["uncertainty"])


def test_find_hotspots_shows_only_the_recurring_pattern_by_default():
    reports = [Report(**{**r.__dict__, "locality": "Shivaji Nagar"}) for r in ONE_LEAK] + LEAKS_MONTHS_APART
    default = find_hotspots(reports, as_of=AS_OF)
    assert [h["area"]["locality"] for h in default] == ["Gandhi Chowk"]
    both = find_hotspots(reports, as_of=AS_OF, include=("recurring", "single_incident"))
    assert [h["classification"] for h in both] == ["recurring", "single_incident"]


# ------------------------------------------------------------------ incident rules

def test_report_just_after_a_repair_is_a_late_report_not_a_return():
    incidents = build_incidents([rep("#1", 0, 3), rep("#2", 5)])
    assert len(incidents) == 1 and incidents[0].late_reports == 1
    result = analyse_area([rep("#1", 0, 3), rep("#2", 5)])
    assert result["classification"] == "single_incident"
    assert any("within a week of a repair" in u for u in result["uncertainty"])


def test_repeats_without_a_repair_are_not_a_recurrence():
    result = analyse_area([rep("#1", 0), rep("#2", 60), rep("#3", 120)])
    assert result["classification"] == "persistent_unrepaired"
    assert result["returns_after_repair"] == 0 and result["hypothesis"] is None


def test_leak_then_pothole_on_the_same_road_points_to_the_pipe():
    result = analyse_area([rep("#1", 0, 4), rep("#2", 40, 45, category="C001"), rep("#3", 120, 124)])
    assert result["classification"] == "recurring" and result["returns_after_repair"] == 2
    assert "water main under the road" in result["hypothesis"]["cause"]
    # The second leak follows the pothole repair, but the leak itself also came back.
    assert "the same kind of problem came back" in result["confidence"]["factors"]
    assert any("is a hypothesis" in u for u in result["uncertainty"])


def test_cause_comes_from_what_returned_not_everything_in_the_area():
    # A footpath complaint long ago does not turn a repeated leak into a road problem.
    result = analyse_area([rep("#1", 0, 3, category="C001"), rep("#2", 300, 304), rep("#3", 400, 403)])
    assert result["returns_after_repair"] == 1
    assert "water main under the road" not in result["hypothesis"]["cause"]
    assert "pipe section" in result["hypothesis"]["cause"]


def test_unrelated_or_long_after_cross_category_is_not_linked():
    assert related("C003", "C001") and not related("C009", "C003") and not related("C004", "C001")
    # A pothole 200 days after a leak repair is too far apart to link the two.
    result = analyse_area([rep("#1", 0, 4), rep("#2", 204, 210, category="C001")])
    assert result["classification"] == "persistent_unrepaired" and result["returns_after_repair"] == 0


def test_simulated_clock_hides_the_future_and_service_categories_are_ignored():
    early = find_hotspots(LEAKS_MONTHS_APART, as_of=T0 + timedelta(days=50))
    assert early == []  # only the first leak exists then
    later = find_hotspots(LEAKS_MONTHS_APART, as_of=T0 + timedelta(days=96))
    assert later and later[0]["returns_after_repair"] == 1
    service = [rep(f"#{n}", d, d + 2, category="C013") for n, d in ((1, 0), (2, 90), (3, 180))]
    assert find_hotspots(service, as_of=AS_OF) == []


def test_different_pincodes_lower_confidence():
    base = analyse_area(LEAKS_MONTHS_APART)["confidence"]["score"]
    mixed = [LEAKS_MONTHS_APART[0], LEAKS_MONTHS_APART[1], Report(**{**LEAKS_MONTHS_APART[2].__dict__, "pincode": "431602"})]
    result = analyse_area(mixed)
    assert result["confidence"]["score"] < base
    assert any("different PIN codes" in u for u in result["uncertainty"])


# ------------------------------------------------------------------ the API

def backdate(connection, complaint_id, day, repaired_day=None):
    created = T0 + timedelta(days=day)
    resolved = T0 + timedelta(days=repaired_day) if repaired_day is not None else None
    connection.execute(text("""
        UPDATE complaints SET created_at = :c, resolved_at = :r,
               status = CASE WHEN :r IS NULL THEN status ELSE 'Resolved' END
        WHERE id = :id"""), {"c": created, "r": resolved, "id": complaint_id})


def test_hotspot_api_scan_and_officer_review(test_env):
    client, connection = test_env
    seed_official_data(connection)
    make_officer(connection, "hs_water", "D002")
    make_officer(connection, "hs_power", "D005")
    water, power, admin = login(client, "hs_water"), login(client, "hs_power"), login(client, "test_admin")
    citizen = register_citizen(client, "hs_citizen")

    def file(locality, day, repaired_day=None, **extra):
        c = submit(client, citizen, "C003", description="Water pipeline leaking on the main road.",
                   locality=locality, taluka="Nanded", pincode="431601", **extra)
        backdate(connection, c["id"], day, repaired_day)
        return c["id"]

    one_leak = [file("Shivaji Nagar", d, 3) for d in (0, 0.5, 1, 2)]
    months_apart = [file("Gandhi Chowk", d, r) for d, r in ((0, 4), (95, 99), (190, 193))]
    hidden = file("Gandhi Chowk", 250, 252)
    connection.execute(text("UPDATE complaints SET restricted = TRUE WHERE id = :id"), {"id": hidden})

    params = {"as_of": AS_OF.isoformat(), "include_history": "false", "taluka": "Nanded"}
    found = client.get("/hotspots", headers=water, params=params)
    assert found.status_code == 200, found.text
    hotspots = found.json()["hotspots"]
    assert [h["area"]["locality"] for h in hotspots] == ["Gandhi Chowk"]
    gandhi = hotspots[0]
    assert gandhi["cases"] == [f"#{i}" for i in months_apart]  # the restricted case is left out
    assert "description" not in str(gandhi) and "leaking on the main road" not in str(gandhi)

    compare = client.get("/hotspots", headers=water, params={**params, "include_single": "true"}).json()["hotspots"]
    assert {h["area"]["locality"]: h["classification"] for h in compare} == {
        "Gandhi Chowk": "recurring", "Shivaji Nagar": "single_incident"}

    around = client.get(f"/complaints/{one_leak[0]}/hotspot", headers=water, params={"as_of": AS_OF.isoformat(), "include_history": "false"}).json()
    assert around["classification"] == "single_incident"
    assert client.get(f"/complaints/{one_leak[0]}/hotspot", headers=citizen).status_code == 403

    # Other departments do not see water hotspots; citizens see nothing.
    assert client.get("/hotspots", headers=power, params=params).json()["hotspots"] == []
    assert client.get("/hotspots", headers=citizen).status_code == 403

    # The scan proposes once; scanning again with the same evidence changes nothing.
    assert client.post("/hotspots/scan", headers=water, json={}).status_code == 403
    first = client.post("/hotspots/scan", headers=admin, json={"as_of": AS_OF.isoformat()}).json()
    assert first["proposed"] >= 1
    again = client.post("/hotspots/scan", headers=admin, json={"as_of": AS_OF.isoformat()}).json()
    assert again["proposed"] == 0 and again["refreshed"] == 0

    queue = client.get("/hotspots/inspections", headers=water).json()
    mine = [q for q in queue if q["locality"] == "Gandhi Chowk"]
    assert len(mine) == 1 and mine[0]["department_name"] == "Water Supply Department"
    proposal = mine[0]
    assert [e["cases"] for e in proposal["evidence"]] == [[f"#{i}"] for i in months_apart]
    assert proposal["uncertainty"] and proposal["status"] == "proposed"
    assert all(q["locality"] != "Gandhi Chowk" for q in client.get("/hotspots/inspections", headers=power).json())

    # Only the department asked to inspect (or an admin) decides, once.
    assert client.post(f"/hotspots/inspections/{proposal['id']}/decision", headers=power,
                       json={"decision": "approve", "note": "Looks right"}).status_code == 403
    ok = client.post(f"/hotspots/inspections/{proposal['id']}/decision", headers=water,
                     json={"decision": "approve", "note": "Schedule pressure test next week."})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    assert client.post(f"/hotspots/inspections/{proposal['id']}/decision", headers=water,
                       json={"decision": "reject", "note": "Changed my mind"}).status_code == 409

    # A new leak is new evidence: a fresh proposal, not a duplicate of the decided one.
    file("Gandhi Chowk", 280, 283)
    later = (AS_OF + timedelta(days=30)).isoformat()
    assert client.post("/hotspots/scan", headers=admin, json={"as_of": later}).json()["proposed"] >= 1
    open_now = [q for q in client.get("/hotspots/inspections", headers=water).json() if q["locality"] == "Gandhi Chowk"]
    assert len(open_now) == 1 and open_now[0]["id"] != proposal["id"]

    notes = connection.execute(text(
        "SELECT template FROM notification_outbox WHERE dedupe_key = :k"), {"k": f"hotspot-inspection-{proposal['id']}"}).scalars().all()
    assert notes == ["preventive_inspection_approved"]
    events = connection.execute(text(
        "SELECT action FROM ai_audit_events WHERE agent = 'hotspot-agent'")).scalars().all()
    assert "preventive_inspection_proposed" in events
