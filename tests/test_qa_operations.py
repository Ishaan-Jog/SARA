"""Exercise administrative HTTP contracts with simulated AI and local outboxes."""
import pytest
from sqlalchemy import text

from app.orchestration.orchestrator import process_batch
from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import deps_for, seed_official_data, submit


def test_tasks_through_http(test_env):
    client, db = test_env
    seed_official_data(db)
    citizen = register_citizen(client, "qa_tasks")
    admin = login(client, "test_admin")
    cid = submit(client, citizen, "C003")["id"]
    a, b = db.scalars(text("select id from departments order by id limit 2")).all()
    url = f"/complaints/{cid}/tasks"
    body = {"department_id": a, "title": "Inspect supply line"}
    assert client.post(url, headers=citizen, json=body).status_code == 403
    assert client.get(url, headers=admin).json() == []
    created = client.post(url, headers=admin, json=body)
    assert created.status_code == 201 and created.json()["can_start_now"]
    task = "/tasks/" + str(created.json()["id"])
    status = task + "/status"
    assert client.patch(status, headers=admin, json={"status": "unknown"}).status_code == 400
    updated = client.patch(status, headers=admin, json={"status": "in_progress"})
    assert updated.status_code == 200 and updated.json()["status"] == "in_progress"
    transfer = task + "/transfer"
    move = {"reason": "Requires road repair", "to_department_id": a}
    assert client.post(transfer, headers=admin, json=move).status_code == 400
    move["to_department_id"] = b
    sent = client.post(transfer, headers=admin, json=move)
    assert sent.status_code == 200 and sent.json()["department_id"] == b
    assert client.get(url, headers=admin).json()[0]["department_id"] == b
    assert db.scalar(text("select count(*) from task_transfers where task_id=:id"),
                     {"id": created.json()["id"]}) == 1


def test_admin_dashboard_after_processing(test_env, monkeypatch):
    client, db = test_env
    seed_official_data(db)
    citizen = register_citizen(client, "qa_admin_views")
    admin = login(client, "test_admin")
    schema = client.get("/policy/schema/C003", headers=citizen)
    assert schema.status_code == 200 and schema.json()["category_code"] == "C003"
    submit(client, citizen, "C003")
    deps, _ = deps_for(db)
    monkeypatch.setattr("app.orchestration.orchestrator.default_dependencies", lambda: deps)
    monkeypatch.setattr("app.routers.orchestration.deliver_pending", lambda session: [])
    process = "/agent-runs/process?limit=1"
    assert client.post(process, headers=citizen).status_code == 403
    # The auth dependency closes its savepoint at response teardown. Simulate
    # an independent worker outside that scope to retain its outboxes.
    assert process_batch(deps)[0]["status"] == "completed"
    run = client.post(process, headers=admin)
    assert run.status_code == 200 and run.json()["jobs"] == []
    for url in ("/agent-runs", "/duplicates/proposals", "/outbox/notifications",
                "/outbox/webhooks", "/sla/alerts", "/sla/risks"):
        response = client.get(url, headers=admin)
        assert response.status_code == 200 and isinstance(response.json(), list), url
        if url in ("/agent-runs", "/outbox/notifications", "/outbox/webhooks"):
            assert response.json(), url


@pytest.mark.parametrize("url,maximum", [
    ("/agent-runs", 200), ("/outbox/notifications", 500),
    ("/outbox/webhooks", 500), ("/sla/risks", 500), ("/review-queue", 500),
])
def test_dashboard_page_limits(test_env, url, maximum):
    client, _ = test_env
    admin = login(client, "test_admin")
    for n in (0, 1, maximum, maximum+1):
        result = client.get(url, headers=admin, params={"limit": n})
        assert result.status_code == (200 if 1 <= n <= maximum else 422)
