from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.case_retriever import (
    get_category_policy,
    retrieve_cases
)
from app.ai.history_index import (
    store_case_embedding
)
from app.ai.history_ingest import (
    load_dataset,
    insert_snapshot
)
from app.ai.tool_executor import ReadOnlyTools
from app.ai.vector_store import EMBEDDING_DIMENSIONS, calculate_source_hash, \
    search_my_complaints
from app.ai.vector_store import (
    prepare_complaint_text,
    upsert_embedding
)
from app.database import engine, get_db
from app.models import User, Department, Complaint, ComplaintEmbedding
from app.security import hash_password
from main import app

TEST_PASSWORD = "testing-only-password-123"


@pytest.fixture
def test_env():

    docker_test = (
        engine.url.host == "db"
        and engine.url.database == "sara_test"
        and engine.url.username == "sara_tester"
    )
    if not docker_test and engine.url.host not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError(
            "Integration tests require local PostgreSQL"
        )

    test_engine = create_engine(
        engine.url.set(database="sara_test")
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
            "name": "Test Citizen",
            "phone": "9000000000",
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
            "name": "Test Citizen",
            "phone": "9000000000",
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
    # 5 lifecycle events + 1 policy decision at registration + 1 escalation on dispute (Extension 07)
    assert len(logs.json()) == 7
    assert any(log["action"].startswith("Escalated duty_officer -> supervisor") for log in logs.json())
    assert any(
        log["action"].startswith("Policy: ")
        and log["actor"] == "SYSTEM:policy"
        for log in logs.json()
    )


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

def test_tool_complaint_ownership(test_env):

    client, connection = test_env

    owner_headers = register_citizen(
        client,
        "tool_owner"
    )

    register_citizen(
        client,
        "tool_other"
    )

    complaint = submit_complaint(
        client,
        owner_headers
    )

    complaint_id = complaint["id"]


    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        owner = db.scalar(
            select(User).where(
                User.username == "tool_owner"
            )
        )

        other = db.scalar(
            select(User).where(
                User.username == "tool_other"
            )
        )

        assert owner is not None
        assert other is not None

        owner_tools = ReadOnlyTools(
            db=db,
            user=owner
        )

        other_tools = ReadOnlyTools(
            db=db,
            user=other
        )


        allowed_result = (
            owner_tools.get_complaint_status(
                complaint_id
            )
        )

        assert allowed_result["ok"] is True

        assert (
            allowed_result["complaint"]["complaint_id"]
            == complaint_id
        )

        assert (
            allowed_result["complaint"]["status"]
            == "Assigned"
        )


        denied_result = (
            other_tools.get_complaint_status(
                complaint_id
            )
        )

        assert denied_result == {
            "ok": False,
            "error": "Complaint not found or unavailable."
        }


        other_list = (
            other_tools.list_my_complaints(limit=10)
        )

        assert other_list["complaints"] == []


        owner_list = (
            owner_tools.list_my_complaints(limit=10)
        )

        assert len(owner_list["complaints"]) == 1

        assert (
            owner_list["complaints"][0]["complaint_id"]
            == complaint_id
        )

def test_tool_category_catalogue(test_env):

    client, connection = test_env

    register_citizen(
        client,
        "catalogue_citizen"
    )

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        user = db.scalar(
            select(User).where(
                User.username == "catalogue_citizen"
            )
        )

        assert user is not None

        executor = ReadOnlyTools(
            db=db,
            user=user
        )

        result = executor.list_categories()

        assert result["ok"] is True

        categories = {
            category["code"]: category
            for category in result["categories"]
        }

        assert "water_leakage" in categories

        assert (
            categories["water_leakage"]["department"]
            == "Water Supply"
        )

        assert (
            categories["water_leakage"]["sla_hours"]
            == 48
        )

def test_tool_officer_access_denied(test_env):

    _, connection = test_env

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        officer = db.scalar(
            select(User).where(
                User.username == "test_water"
            )
        )

        assert officer is not None

        with pytest.raises(PermissionError):

            ReadOnlyTools(
                db=db,
                user=officer
            )

def test_embedding_storage(test_env):

    client, connection = test_env

    headers = register_citizen(
        client,
        "test_vector_citizen"
    )

    complaint = submit_complaint(
        client,
        headers
    )

    complaint_id = complaint["id"]

    vector = np.zeros(
        EMBEDDING_DIMENSIONS,
        dtype=np.float32
    )

    vector[0] = 1.0

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        record = db.get(
            Complaint,
            complaint_id
        )

        source_text = prepare_complaint_text(
            record.title,
            record.description
        )

        upsert_embedding(
            db=db,
            complaint_id=complaint_id,
            embedding=vector,
            source_text=source_text
        )

        db.commit()

        stored = db.get(
            ComplaintEmbedding,
            complaint_id
        )

        assert stored is not None

        assert stored.embedding_model == (
            "text-embedding-3-small"
        )

        assert stored.source_hash == (
            calculate_source_hash(source_text)
        )

        np.testing.assert_allclose(
            stored.embedding,
            vector
        )

def test_embedding_upsert(test_env):

    client, connection = test_env

    headers = register_citizen(
        client,
        "test_upsert_citizen"
    )

    complaint = submit_complaint(
        client,
        headers
    )

    complaint_id = complaint["id"]

    first_vector = np.zeros(
        EMBEDDING_DIMENSIONS
    )

    second_vector = np.zeros(
        EMBEDDING_DIMENSIONS
    )

    first_vector[0] = 1.0
    second_vector[1] = 1.0

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        record = db.get(
            Complaint,
            complaint_id
        )

        source_text = prepare_complaint_text(
            record.title,
            record.description
        )

        upsert_embedding(
            db,
            complaint_id,
            first_vector,
            source_text
        )

        upsert_embedding(
            db,
            complaint_id,
            second_vector,
            source_text
        )

        db.commit()

        count = db.scalar(
            select(func.count())
            .select_from(ComplaintEmbedding)
            .where(
                ComplaintEmbedding.complaint_id
                == complaint_id
            )
        )

        assert count == 1

        stored = db.get(
            ComplaintEmbedding,
            complaint_id
        )

        np.testing.assert_allclose(
            stored.embedding,
            second_vector
        )

def test_semantic_search(test_env):

    client, connection = test_env

    owner_headers = register_citizen(
        client,
        "test_search_owner"
    )

    other_headers = register_citizen(
        client,
        "test_search_other"
    )

    complaint1 = submit_complaint(
        client,
        owner_headers
    )

    complaint2 = submit_complaint(
        client,
        owner_headers
    )

    private_complaint = submit_complaint(
        client,
        other_headers
    )

    vector1 = np.zeros(
        EMBEDDING_DIMENSIONS
    )

    vector2 = np.zeros(
        EMBEDDING_DIMENSIONS
    )

    private_vector = np.zeros(
        EMBEDDING_DIMENSIONS
    )

    vector1[:2] = [0.9, 0.1]

    vector2[1] = 1.0

    private_vector[0] = 1.0

    query_vector = np.zeros(
        EMBEDDING_DIMENSIONS
    )

    query_vector[0] = 1.0

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        records = [
            (complaint1["id"], vector1),
            (complaint2["id"], vector2),
            (
                private_complaint["id"],
                private_vector
            )
        ]

        for complaint_id, vector in records:

            record = db.get(
                Complaint,
                complaint_id
            )

            source_text = prepare_complaint_text(
                record.title,
                record.description
            )

            upsert_embedding(
                db,
                complaint_id,
                vector,
                source_text
            )

        db.commit()

        owner = db.get(
            Complaint,
            complaint1["id"]
        )

        results = search_my_complaints(
            db=db,
            citizen_id=owner.citizen_id,
            query_embedding=query_vector,
            top_k=5,
            min_similarity=0.8
        )

        assert len(results) == 1

        assert (
            results[0].complaint_id
            == complaint1["id"]
        )

        assert results[0].similarity == (
            pytest.approx(0.9938837, abs=1e-5)
        )

        returned_ids = [
            result.complaint_id
            for result in results
        ]

        assert (
            private_complaint["id"]
            not in returned_ids
        )

def test_historical_case_retrieval(test_env):

    _, connection = test_env

    dataset = load_dataset(
        Path("data")
    )

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        insert_snapshot(
            db,
            dataset
        )

        eligible_count = db.scalar(
            text(
                """
                SELECT COUNT(*)
                FROM demo_rag_eligible
                """
            )
        )

        assert eligible_count == 342

        # Controlled vectors for deterministic tests.

        query = np.zeros(
            1536,
            dtype=np.float32
        )

        query[0] = 1.0

        related_vector = np.zeros(
            1536,
            dtype=np.float32
        )

        related_vector[:2] = [
            0.9,
            0.1
        ]

        distant_vector = np.zeros(
            1536,
            dtype=np.float32
        )

        distant_vector[1] = 1.0

        # Eligible pipeline leakage case.

        store_case_embedding(
            db,
            "GRV-00145",
            related_vector
        )

        # Another eligible pipeline leakage case,
        # with intentionally low similarity.

        store_case_embedding(
            db,
            "GRV-00170",
            distant_vector
        )

        # AI-closed pipeline leakage case.
        # The view must exclude it.

        store_case_embedding(
            db,
            "GRV-00023",
            query
        )

        # Unresolved pipeline leakage case.

        store_case_embedding(
            db,
            "GRV-00020",
            query
        )

        # Different water supply category.

        store_case_embedding(
            db,
            "GRV-00016",
            query
        )

        # Sensitive historical grievance.

        store_case_embedding(
            db,
            "GRV-00003",
            query
        )

        db.commit()

        results = retrieve_cases(
            db=db,
            query_embedding=query,
            category_id="C003",
            top_k=5,
            min_similarity=0.8
        )

        assert len(results) == 1

        assert results[0].grievance_id == (
            "GRV-00145"
        )

        assert results[0].similarity == (
            pytest.approx(
                0.9938837,
                abs=1e-5
            )
        )

        sensitive_policy = get_category_policy(
            db,
            "C018"
        )

        assert sensitive_policy.sensitive

        assert sensitive_policy.identity_hiding

        restricted_results = retrieve_cases(
            db=db,
            query_embedding=query,
            category_id="C018"
        )

        assert restricted_results == []


def test_duplicate_incident_lifecycle(test_env):

    client, connection = test_env

    citizen1 = register_citizen(
        client,
        "duplicate_citizen_one"
    )

    citizen2 = register_citizen(
        client,
        "duplicate_citizen_two"
    )

    admin = login(
        client,
        "test_admin"
    )

    root = submit_complaint(
        client,
        citizen1
    )

    alternative = submit_complaint(
        client,
        citizen1
    )

    wrong_location = submit_complaint(
        client,
        citizen1
    )

    old_complaint = submit_complaint(
        client,
        citizen1
    )

    weak_match = submit_complaint(
        client,
        citizen1
    )

    incoming = submit_complaint(
        client,
        citizen2
    )

    root_id = root["id"]

    alternate_id = alternative["id"]

    wrong_location_id = wrong_location["id"]

    old_id = old_complaint["id"]

    weak_id = weak_match["id"]

    incoming_id = incoming["id"]

    now = datetime.now(timezone.utc)

    strong_vector = np.zeros(
        1536,
        dtype=np.float32
    )

    strong_vector[0] = 1.0

    weak_vector = np.zeros(
        1536,
        dtype=np.float32
    )

    weak_vector[1] = 1.0

    dataset = load_dataset(
        Path("data")
    )

    with Session(
        bind=connection,
        join_transaction_mode="create_savepoint"
    ) as db:

        insert_snapshot(
            db,
            dataset
        )

        cases = [
            (
                root_id,
                18,
                "Pimpri",
                strong_vector
            ),

            (
                alternate_id,
                10,
                "Pimpri",
                strong_vector
            ),

            (
                wrong_location_id,
                5,
                "Different locality",
                strong_vector
            ),

            (
                old_id,
                100,
                "Pimpri",
                strong_vector
            ),

            (
                weak_id,
                2,
                "Pimpri",
                weak_vector
            ),

            (
                incoming_id,
                0,
                "Pimpri",
                strong_vector
            )
        ]

        for complaint_id, age, locality, vector in cases:

            db.execute(
                text(
                    """
                    UPDATE complaints

                    SET

                        created_at = :created_at,

                        locality = :locality,

                        taluka = 'Haveli'

                    WHERE id = :complaint_id
                    """
                ),
                {
                    "created_at": (
                        now - timedelta(hours=age)
                    ),

                    "locality": locality,

                    "complaint_id": complaint_id
                }
            )

            record = db.execute(
                text(
                    """
                    SELECT
                        title,
                        description

                    FROM complaints

                    WHERE id = :complaint_id
                    """
                ),
                {
                    "complaint_id": complaint_id
                }
            ).mappings().one()

            source_text = prepare_complaint_text(
                record["title"],
                record["description"]
            )

            upsert_embedding(
                db=db,

                complaint_id=complaint_id,

                embedding=vector,

                source_text=source_text
            )

        db.commit()

    path = (
        f"/duplicates/{incoming_id}/propose"
    )

    # 1. Citizen cannot generate proposals.

    forbidden = client.post(
        path,
        headers=citizen2
    )

    assert forbidden.status_code == 403

    # 2. Admin can generate proposals.

    response = client.post(
        path,
        headers=admin
    )

    assert response.status_code == 200

    proposals = response.json()

    by_anchor = {
        p["anchor_id"]: p
        for p in proposals
    }

    assert set(by_anchor) == {
        root_id,
        alternate_id
    }

    assert wrong_location_id not in by_anchor

    assert old_id not in by_anchor

    assert weak_id not in by_anchor

    # 3. Repeated detection is idempotent.

    repeated = client.post(
        path,
        headers=admin
    )

    assert repeated.status_code == 200

    assert {
        p["id"]
        for p in repeated.json()
    } == {
        p["id"]
        for p in proposals
    }

    # 4. Reject one proposed match.

    rejected_id = by_anchor[
        alternate_id
    ]["id"]

    rejected = client.post(
        f"/duplicates/proposals/"
        f"{rejected_id}/decision",

        headers=admin,

        json={
            "decision": "reject",

            "note": (
                "These reports describe "
                "different physical incidents."
            )
        }
    )

    assert rejected.status_code == 200

    assert rejected.json()["status"] == (
        "rejected"
    )

    assert rejected.json()["incident_id"] is None

    # 5. Rejected proposal is not regenerated.

    repeated = client.post(
        path,
        headers=admin
    )

    assert repeated.status_code == 200

    assert {
        p["anchor_id"]
        for p in repeated.json()
    } == {
        root_id
    }

    approved_id = by_anchor[
        root_id
    ]["id"]

    decision_path = (
        f"/duplicates/proposals/"
        f"{approved_id}/decision"
    )

    approval_data = {
        "decision": "approve",

        "note": (
            "Both reports refer to the same "
            "simulated pipeline incident."
        )
    }

    # 6. Citizen cannot approve a proposal.

    forbidden = client.post(
        decision_path,

        headers=citizen2,

        json=approval_data
    )

    assert forbidden.status_code == 403

    # 7. Admin approves the proposal.

    approved = client.post(
        decision_path,

        headers=admin,

        json=approval_data
    )

    assert approved.status_code == 200

    result = approved.json()

    assert result["status"] == "approved"

    incident_id = result["incident_id"]

    assert incident_id is not None

    # 8. Inspect incident membership.

    incident_response = client.get(
        f"/duplicates/incidents/{incident_id}",

        headers=admin
    )

    assert incident_response.status_code == 200

    incident = incident_response.json()

    assert incident["root_complaint_id"] == (
        root_id
    )

    member_ids = {
        member["complaint_id"]

        for member in incident["members"]
    }

    assert member_ids == {
        root_id,
        incoming_id
    }

    # 9. Repeated approval must fail.

    second_approval = client.post(
        decision_path,

        headers=admin,

        json=approval_data
    )

    assert second_approval.status_code == 409

    # 10. Grouped complaint cannot be
    # proposed into another incident.

    grouped_again = client.post(
        path,
        headers=admin
    )

    assert grouped_again.status_code == 409

    # 11. Citizen ownership is preserved.

    own_complaint = client.get(
        f"/complaints/{incoming_id}",

        headers=citizen2
    )

    assert own_complaint.status_code == 200

    assert own_complaint.json()["status"] == (
        incoming["status"]
    )

    other_complaint = client.get(
        f"/complaints/{root_id}",

        headers=citizen2
    )

    assert other_complaint.status_code == 404

    root_response = client.get(
        f"/complaints/{root_id}",

        headers=citizen1
    )

    assert root_response.status_code == 200

    assert root_response.json()["status"] == (
        root["status"]
    )

    # 12. Citizen cannot access incident details.

    private_incident = client.get(
        f"/duplicates/incidents/{incident_id}",

        headers=citizen2
    )

    assert private_incident.status_code == 403