"""One department per service after catalog sync, and urgency from the citizen's words."""
from sqlalchemy import select, text

from app.ai.urgency import suggest_urgency
from app.catalog_sync import sync_catalog
from app.models import Department, User
from app.security import hash_password
from tests.test_api import TEST_PASSWORD, login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, session_factory, submit


def dept_of(connection, code):
    return connection.execute(text(
        "SELECT d.name, d.external_department_id FROM categories c JOIN departments d ON d.id = c.department_id WHERE c.code = :c"
    ), {"c": code}).one()


def test_practice_categories_join_the_official_departments(test_env):
    client, connection = test_env
    # A complaint and an officer that exist BEFORE the official catalog is synced.
    citizen = register_citizen(client, "routing_citizen")
    early = submit(client, citizen, "water_leakage")
    with session_factory(connection)() as db:
        practice = db.scalars(select(Department).where(Department.id == db.scalar(
            text("SELECT department_id FROM categories WHERE code = 'water_leakage'")))).one()
        db.add(User(username="practice_officer", password_hash=hash_password(TEST_PASSWORD), role="officer",
                    department_id=practice.id))
        db.commit()

    seed_official_data(connection)  # runs sync_catalog

    for code, official in (("water_leakage", "D002"), ("low_water_pressure", "D002"), ("pothole", "D001"),
                           ("drainage", "D003"), ("garbage", "D003"), ("streetlight", "D005")):
        name, ext = dept_of(connection, code)
        if ext is not None or code in ("water_leakage", "streetlight", "pothole", "drainage"):
            assert ext == official, (code, name, ext)

    make_officer(connection, "official_water", "D002")
    for officer in ("official_water", "practice_officer"):
        headers = login(client, officer)
        assert client.get(f"/complaints/{early['id']}", headers=headers).status_code == 200, officer
    later_practice = submit(client, citizen, "water_leakage")
    later_official = submit(client, citizen, "C003")
    seen = {c["id"] for c in client.get("/complaints", headers=login(client, "official_water")).json()}
    assert {early["id"], later_practice["id"], later_official["id"]} <= seen
    assert later_practice["department"] == later_official["department"]

    with session_factory(connection)() as db:  # idempotent
        again = sync_catalog(db)
        db.commit()
    assert again["complaints_moved"] == 0 and again["officers_moved"] == 0


def test_urgency_suggestions():
    def u(t, p=None, hint=None):
        return suggest_urgency(t, default_priority=p, model_hint=hint)[0]
    assert u("Live electric wire fallen near the school, children walk here", "CRITICAL", 2) == 5
    assert u("No drinking water in our area for 5 days, elderly people suffering", "MEDIUM", 2) == 5
    assert u("बस स्थानकाजवळ पाईपलाईन फुटली आहे, रस्त्यावर पूर आला", "HIGH", 2) == 4
    assert u("मेरे इलाके में तीन दिन से पानी नहीं आ रहा है", "MEDIUM") == 5
    assert u("Garbage not collected this week", "MEDIUM", 2) == 3
    assert u("Small crack in the footpath, not urgent", "MEDIUM", 2) == 2
    assert u("Park bench paint is fading", "LOW", None) == 1
    value, reasons = suggest_urgency("Open manhole on the road, danger", default_priority="HIGH")
    assert value == 4 and any("safety risk" in r for r in reasons)


def test_intake_returns_suggested_urgency_with_reasons(test_env):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "urgency_citizen")
    body = client.post("/intake/extract", headers=citizen, json={
        "text": "Water pipeline burst near the bus stand in Bhokar town 431801, road flooded, children going to school"}).json()
    assert body["draft"]["urgency"] >= 4
    assert body["urgency_reasons"] and any("vulnerable" in r or "safety" in r for r in body["urgency_reasons"])
