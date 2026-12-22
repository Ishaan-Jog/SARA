from datetime import datetime, timezone, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from main import app
from app.database import engine, get_db
from app.models import User, Department, Complaint
from app.security import hash_password

TEST_PASSWORD = "testing-only-password-123"


@pytest.fixture
def test_env():

    if engine.url.host not in (
        "localhost", "127.0.0.1", "::1"
    ):
        raise RuntimeError(
            "Integration tests require local PostgreSQL"
        )

    test_engine = create_engine(
        engine.url.set(database="mini_sara_test")
    )

    with test_engine.connect() as connection:
        transaction = connection.begin()

        def override_get_db():
            with Session(
                bind=connection,
                join_transaction_mode="create_savepoint"
            ) as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db

        try:
            with Session(
                bind=connection,
                join_transaction_mode="create_savepoint"
            ) as db:

                water = db.scalars(
                    select(Department).where(
                        Department.name == "Water Supply"
                    )
                ).one()

                electrical = db.scalars(
                    select(Department).where(
                        Department.name == "Electrical"
                    )
                ).one()

                db.add_all([
                    User(
                        username="test_water",
                        password_hash=hash_password(TEST_PASSWORD),
                        role="officer",
                        department_id=water.id
                    ),
                    User(
                        username="test_electrical",
                        password_hash=hash_password(TEST_PASSWORD),
                        role="officer",
                        department_id=electrical.id
                    ),
                    User(
                        username="test_admin",
                        password_hash=hash_password(TEST_PASSWORD),
                        role="admin"
                    )
                ])

                db.commit()

            with TestClient(app) as client:
                yield client, connection

        finally:
            app.dependency_overrides.pop(get_db, None)

            if transaction.is_active:
                transaction.rollback()

    test_engine.dispose()


def login(client, username):

    response = client.post(
        "/auth/login",
        json={
            "username": username,
            "password": TEST_PASSWORD
        }
    )

    assert response.status_code == 200

    token = response.json()["access_token"]

    return {
        "Authorization": f"Bearer {token}"
    }


def register_citizen(client, username):

    response = client.post(
        "/auth/register",
        json={
            "username": username,
            "password": TEST_PASSWORD
        }
    )

    assert response.status_code == 201

    return login(client, username)


def submit_complaint(client, headers):

    response = client.post(
        "/complaints",
        headers=headers,
        json={
            "title": "Water pipeline leakage",
            "description": "Water pipeline leaking near the road.",
            "category_code": "water_leakage",
            "location": {
                "locality": "Pimpri",
                "taluka": "Haveli",
                "pincode": "411018"
            },
            "urgency": 4
        }
    )

    assert response.status_code == 201

    return response.json()


def test_authentication(test_env):

    client, _ = test_env

    response = client.get("/complaints")

    assert response.status_code == 401

    headers = register_citizen(
        client, "test_citizen"
    )

    response = client.get(
        "/auth/me", headers=headers
    )

    assert response.status_code == 200
    assert response.json()["role"] == "citizen"
    assert "password_hash" not in response.json()

    response = client.post(
        "/auth/login",
        json={
            "username": "test_citizen",
            "password": "wrong-password"
        }
    )

    assert response.status_code == 401


def test_privilege_escalation_rejected(test_env):

    client, _ = test_env

    response = client.post(
        "/auth/register",
        json={
            "username": "new_user",
            "password": TEST_PASSWORD,
            "role": "admin"
        }
    )

    assert response.status_code == 422


def test_automatic_routing(test_env):

    client, _ = test_env

    headers = register_citizen(
        client, "test_citizen"
    )

    complaint = submit_complaint(
        client, headers
    )

    assert complaint["department"] == "Water Supply"
    assert complaint["status"] == "Assigned"

    created = datetime.fromisoformat(
        complaint["created_at"].replace("Z", "+00:00")
    )

    deadline = datetime.fromisoformat(
        complaint["sla_deadline"].replace("Z", "+00:00")
    )

    assert deadline - created == timedelta(hours=48)


def test_access_and_lifecycle(test_env):

    client, _ = test_env

    owner = register_citizen(
        client, "test_owner"
    )

    other = register_citizen(
        client, "test_other"
    )

    officer = login(client, "test_water")
    wrong_officer = login(client, "test_electrical")

    complaint = submit_complaint(client, owner)
    complaint_id = complaint["id"]

    path = f"/complaints/{complaint_id}"

    assert client.get(
        path, headers=other
    ).status_code == 404

    assert client.get(
        "/complaints",
        headers=other
    ).json() == []

    assert client.get(
        path, headers=wrong_officer
    ).status_code == 404

    assert client.patch(
        f"{path}/status",
        headers=owner,
        json={"status": "In Progress"}
    ).status_code == 403

    assert client.patch(
        f"{path}/status",
        headers=wrong_officer,
        json={"status": "In Progress"}
    ).status_code == 404

    assert client.patch(
        f"{path}/status",
        headers=officer,
        json={
            "status": "Resolved",
            "resolution_note": "Pipeline repaired successfully."
        }
    ).status_code == 409

    assert client.patch(
        f"{path}/status",
        headers=officer,
        json={"status": "In Progress"}
    ).status_code == 200

    resolved = client.patch(
        f"{path}/status",
        headers=officer,
        json={
            "status": "Resolved",
            "resolution_note": "Pipeline repaired successfully."
        }
    )

    assert resolved.status_code == 200
    assert resolved.json()["status"] == "Resolved"
    assert resolved.json()["resolved_at"] is not None

    assert client.post(
        f"{path}/reopen",
        headers=other
    ).status_code == 404

    reopened = client.post(
        f"{path}/reopen",
        headers=owner
    )

    assert reopened.status_code == 200
    assert reopened.json()["status"] == "Reopened"

    logs = client.get(
        f"{path}/audit-logs",
        headers=officer
    )

    assert logs.status_code == 200
    assert len(logs.json()) == 5


def test_sla_escalation(test_env):

    client, connection = test_env

    citizen = register_citizen(
        client, "test_citizen"
    )

    admin = login(client, "test_admin")

    complaint = submit_complaint(
        client, citizen
    )

    complaint_id = complaint["id"]

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        record = db.get(
            Complaint, complaint_id
        )

        record.sla_deadline = (
            datetime.now(timezone.utc)
            - timedelta(hours=1)
        )

        db.commit()

    assert client.post(
        "/complaints/escalate-overdue",
        headers=citizen
    ).status_code == 403

    first = client.post(
        "/complaints/escalate-overdue",
        headers=admin
    )

    assert first.status_code == 200
    assert first.json()["escalated_count"] == 1
    assert complaint_id in first.json()["complaint_ids"]

    second = client.post(
        "/complaints/escalate-overdue",
        headers=admin
    )

    assert second.status_code == 200
    assert second.json()["escalated_count"] == 0
