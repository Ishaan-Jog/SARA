"""Department task access is distinct from access to an entire case."""
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, submit
from tests.test_extension01 import UPLOAD_NAMES


@pytest.fixture
def team(test_env):
    client, db = test_env
    seed_official_data(db)
    citizen = register_citizen(client, "task_citizen")
    dept = db.scalar(text("SELECT responsible_department_id FROM demo_categories WHERE category_id='C003'"))
    make_officer(db, "lead_tasks", dept)
    make_officer(db, "cleared_tasks", dept, clearance=True)
    lead, cleared, linked, admin = (login(client, name) for name in
        ("lead_tasks", "cleared_tasks", "test_electrical", "test_admin"))
    a, b = [client.get("/auth/me", headers=h).json() for h in (lead, linked)]
    assert a["department_id"] != b["department_id"]
    return client, db, citizen, lead, cleared, linked, admin, a, b


def test_department_handoff_scope_and_audit(team):
    client, db, citizen, lead, _, linked, admin, a, b = team
    cid = submit(client, citizen, "C003")["id"]
    url = f"/complaints/{cid}/tasks"
    body = {"department_id": a["department_id"], "owner_user_id": a["id"], "title": "Inspect valve"}
    for headers, code in ((citizen, 403), (linked, 404)):
        assert client.get(url, headers=headers).status_code == code
        assert client.post(url, headers=headers, json=body).status_code == code
    for invalid in ({"owner_user_id": b["id"]}, {"owner_user_id": True}, {"department_id": 99999999},
                    {"title": "    "}, {"transferred_by": a["id"]}):
        assert client.post(url, headers=lead, json={**body, **invalid}).status_code == 422
    assert client.get(url, headers=admin).json() == []
    item = client.post(url, headers=lead, json=body)
    assert item.status_code == 201, item.text
    tid = item.json()["id"]
    assert client.post(url, headers=lead, json={**body, "title":"Sibling task"}).status_code == 201
    status = f"/tasks/{tid}/status"
    transfer = f"/tasks/{tid}/transfer"
    move = {"to_department_id": b["department_id"], "reason": "Inspect pump switch"}
    for headers, code in ((citizen, 403), (linked, 404)):
        assert client.patch(status, headers=headers, json={"status":"done"}).status_code == code
        assert client.post(transfer, headers=headers, json=move).status_code == code
    assert client.post(transfer, headers=lead, json={**move,"transferred_by":b["id"]}).status_code == 422
    assert client.get("/tasks/delegated", headers=linked).json() == []
    moved = client.post(transfer, headers=lead, json=move)
    assert moved.status_code == 200 and moved.json()["owner_user_id"] is None
    assert moved.json()["transfers"][0]["transferred_by"] == a["id"]
    assert client.get("/tasks/delegated", headers=linked).json() == [cid]
    assert client.get(f"/complaints/{cid}", headers=linked).status_code == 404
    visible = client.get(url, headers=linked).json()
    assert [row["id"] for row in visible] == [tid] and visible[0]["transfers"] == []
    for actor, create, edit in ((lead, True, False), (linked, False, True), (admin, True, True)):
        panel = client.get(url+"?with_permissions=true", headers=actor).json()
        assert panel["can_create"] is create and (tid in panel["editable"]) is edit
    assert client.post(url, headers=linked, json=body).status_code == 404
    assert client.patch(status, headers=lead, json={"status":"done"}).status_code == 404
    assert client.post(transfer, headers=lead, json=move).status_code == 404
    assert db.scalar(text("SELECT status FROM complaint_tasks WHERE id=:id"), {"id":tid}) == "ready"
    assert client.patch(status, headers=linked, json={"status":"done"}).status_code == 200
    assert client.get("/tasks/delegated", headers=linked).json() == []
    assert client.post(transfer, headers=admin, json=move).status_code == 409
    assert db.scalar(text("SELECT count(*) FROM task_transfers WHERE task_id=:id"), {"id":tid}) == 1


def test_revalidate_protection_and_escalation(team):
    client, db, citizen, lead, cleared, linked, admin, a, b = team
    cid = submit(client, citizen, "C003")["id"]
    url = f"/complaints/{cid}/tasks"
    body = {"department_id": a["department_id"], "title":"Inspect pump"}
    task = client.post(url, headers=lead, json=body).json()
    transfer = f"/tasks/{task['id']}/transfer"
    status = f"/tasks/{task['id']}/status"
    move = {"to_department_id": b["department_id"], "reason":"Switch inspection"}
    assert client.post(transfer, headers=lead, json=move).status_code == 200
    back = client.post(transfer, headers=linked, json={**move,"to_department_id":a["department_id"]})
    assert back.json()["loop_flagged"]
    assert client.patch(status, headers=linked, json={"status":"done"}).status_code == 403
    assert client.patch(status, headers=admin, json={"status":"done"}).status_code == 200

    second = client.post(url, headers=lead, json=body).json()
    status = f"/tasks/{second['id']}/status"
    db.execute(text("UPDATE complaints SET restricted=true WHERE id=:id"), {"id":cid})
    assert client.get(url, headers=lead).status_code == 404
    assert client.get(url, headers=cleared).status_code == 200
    assert client.post(url, headers=cleared, json=body).status_code == 403
    assert client.patch(status, headers=cleared, json={"status":"done"}).status_code == 403
    assert client.patch(status, headers=admin, json={"status":"done"}).status_code == 200
    db.execute(text("UPDATE complaints SET status='Resolved' WHERE id=:id"), {"id":cid})
    assert client.post(url, headers=admin, json=body).status_code == 409


def test_policy_activation_revokes_delegated_access(team):
    client, db, citizen, _, _, linked, admin, _, b = team
    cid = submit(client, citizen, "C005", description="Tap water is muddy and smells bad in our lane.",
                 locality="Gunj", taluka="Biloli")["id"]
    url = f"/complaints/{cid}/tasks"
    task = client.post(url, headers=admin, json={"title":"Check supply", "department_id":b["department_id"]})
    assert task.status_code == 201 and client.get("/tasks/delegated", headers=linked).json() == [cid]
    tid = task.json()["id"]
    v4 = Path(__file__).parent.parent / "data" / "policy_updates" / "V4"
    upload = {field: (name, (v4 / name).read_bytes(), "text/csv") for field, name in UPLOAD_NAMES.items()}
    assert client.post("/policy/versions/V4/activate", headers=admin, files=upload).status_code == 200
    assert client.get("/tasks/delegated", headers=linked).json() == []
    assert client.get(url, headers=linked).status_code == 404
    assert client.patch(f"/tasks/{tid}/status", headers=linked, json={"status":"done"}).status_code == 404
    assert db.scalar(text("SELECT status FROM complaint_tasks WHERE id=:id"), {"id":tid}) == "ready"
