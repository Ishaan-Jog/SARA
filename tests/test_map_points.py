"""Admin impact map: every complaint counted per place, with no personal data."""
from sqlalchemy import text

from tests.test_api import login, register_citizen, test_env  # noqa: F401


def file_complaint(client, headers, words, locality, taluka):
    reply = client.post("/complaints", headers=headers, json={
        "title": "Water pipeline leakage", "description": words, "category_code": "water_leakage",
        "location": {"locality": locality, "taluka": taluka, "pincode": "431801"}, "urgency": 3})
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def test_map_points_count_every_complaint_per_place_for_admins_only(test_env):
    client, db = test_env
    citizen = register_citizen(client, "map_points_citizen")
    old_id = file_complaint(client, citizen, "Pipe leaking near the bus stand, call 9876543210", "Bus Stand", "Bhokar")
    file_complaint(client, citizen, "Another leak near the bus stand", "Bus Stand", "Bhokar")
    file_complaint(client, citizen, "Leak near Gandhi Chowk", "Gandhi Chowk", "Nanded")
    db.execute(text("UPDATE complaints SET created_at = now() - interval '400 days' WHERE id = :id"), {"id": old_id})

    assert client.get("/hotspots/map-points", headers=citizen).status_code == 403
    assert client.get("/hotspots/map-points", headers=login(client, "test_water")).status_code == 403
    reply = client.get("/hotspots/map-points?include_history=false", headers=login(client, "test_admin"))
    assert reply.status_code == 200, reply.text
    places = {(p["taluka"], p["locality"]): p for p in reply.json()["places"]}
    assert places[("Bhokar", "Bus Stand")]["total"] == 2 and places[("Nanded", "Gandhi Chowk")]["total"] == 1
    assert reply.json()["total"] == 3
    body = reply.text
    assert "9876543210" not in body and "leak" not in body.lower() and "map_points_citizen" not in body


def test_map_points_does_not_count_rejected_cases_as_open(test_env):
    client, db = test_env
    citizen = register_citizen(client, "map_points_rejected")
    cid = file_complaint(client, citizen, "Water pipeline leak", "Bus Stand", "Bhokar")
    db.execute(text("UPDATE complaints SET status = 'Rejected' WHERE id = :id"), {"id": cid})
    admin = login(client, "test_admin")

    reply = client.get("/hotspots/map-points?include_history=false", headers=admin)
    assert reply.status_code == 200, reply.text
    place = next(p for p in reply.json()["places"] if p["taluka"] == "Bhokar" and p["locality"] == "Bus Stand")
    assert place["total"] == 1 and place["open"] == 0


def test_sensitive_cases_count_but_never_show_their_category(test_env):
    client, connection = test_env
    citizen = register_citizen(client, "map_points_sensitive")
    file_complaint(client, citizen, "Men harass women near the water tank every evening", "Water Tank", "Loha")
    places = {(p["taluka"], p["locality"]): p for p in
              client.get("/hotspots/map-points?include_history=false", headers=login(client, "test_admin")).json()["places"]}
    assert places[("Loha", "Water Tank")]["total"] == 1
    assert places[("Loha", "Water Tank")]["categories"] == []
