"""Extension 05: resumable drafts submit exactly one grievance, in either payload shape."""
import uuid

import pytest

from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import seed_official_data

NESTED = {"title": "Water leakage", "description": "Water pipeline leaking near the bus stand",
          "category_code": "C003", "urgency": 3,
          "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"}}
FLAT = {"title": "Water leakage", "description": "Water pipeline leaking near the bus stand",
        "category_code": "C003", "urgency": 3, "locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"}


@pytest.mark.parametrize("payload", [NESTED, FLAT], ids=["nested-location", "flat-location"])
def test_draft_submits_once_with_retries(test_env, payload):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, f"draft_{'n' if 'location' in payload else 'f'}")
    draft = client.post("/drafts", headers=citizen, json={"payload": payload})
    assert draft.status_code == 201 and draft.json()["missing_fields"] == []
    key = {"Idempotency-Key": str(uuid.uuid4())}
    first = client.post(f"/drafts/{draft.json()['id']}/submit", headers={**citizen, **key})
    assert first.status_code == 201, first.text
    retry = client.post(f"/drafts/{draft.json()['id']}/submit", headers={**citizen, **key})
    assert retry.status_code == 200 and retry.json()["id"] == first.json()["id"]
    assert first.json()["location"]["taluka"] == "Bhokar"
    count = connection.exec_driver_sql("SELECT count(*) FROM complaints WHERE citizen_id = (SELECT citizen_id FROM complaint_drafts WHERE id = %s)",
                                       (draft.json()["id"],)).scalar_one()
    assert count == 1


def test_incomplete_draft_and_privacy(test_env):
    client, connection = test_env
    seed_official_data(connection)
    owner, other = register_citizen(client, "draft_owner"), register_citizen(client, "draft_other")
    partial = client.post("/drafts", headers=owner, json={"payload": {"title": "Leak", "location": {"locality": "Bus Stand"}}})
    assert set(partial.json()["missing_fields"]) == {"description", "category_code", "taluka", "pincode"}
    resp = client.post(f"/drafts/{partial.json()['id']}/submit", headers=owner)
    assert resp.status_code == 422 and "Missing fields" in resp.json()["detail"]
    assert client.get(f"/drafts/{partial.json()['id']}", headers=other).status_code == 404
