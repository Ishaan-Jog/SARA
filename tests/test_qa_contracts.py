"""Cross-cutting contracts on the in-process app and rolled-back sara_test fixture."""
import re
from uuid import uuid4

import numpy as np
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.ai.similarity import cosine_distance, cosine_scores, cosine_similarity
from app.ai.urgency import PRIORITY_BASE, suggest_urgency
from app.followups import compute_missing_fields, to_complaint_create
from app.schemas import ComplaintCreate, RegisterRequest
from main import app
from tests.test_api import register_citizen, test_env  # noqa: F401
from tests.test_backend_core import seed_official_data
from tests.test_drafts import FLAT

PUBLIC = {("GET", path) for path in ("/", "/health", "/departments", "/categories")}
PUBLIC.update({("POST", "/auth/login"), ("POST", "/auth/register"), ("POST", "/api/public/status")})


def test_route_inventory_and_anonymous_contract(test_env):
    client, _ = test_env
    errors = []
    for path, methods in app.openapi()["paths"].items():
        for verb, op in methods.items():
            method = verb.upper()
            public = (method, path) in PUBLIC
            assert bool(op.get("security")) != public, (method, path)
            url = re.sub(r"\{[^}]+\}", "1", path)
            response = client.request(method, url)
            expected = (200 if method == "GET" else 422) if public else 401
            if response.status_code != expected:
                errors.append((method, path, response.status_code, expected))
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["x-content-type-options"] == "nosniff"
    assert not errors, errors


@pytest.mark.parametrize("un,pw,valid", [
    (2, 12, False), (3, 11, False), (3, 12, True), (100, 128, True),
    (101, 128, False), (100, 129, False)
])
def test_registration_bounds(un, pw, valid):
    try:
        RegisterRequest(name="Test Citizen", phone="9000000000", username="a"*un, password="b"*pw)
    except ValidationError:
        assert not valid
    else:
        assert valid


@pytest.mark.parametrize("field,value", [
    ("title", "1234"), ("title", "t"*101), ("description", "   "),
    ("description", "d"*4001),  # citizen words: any length 1-4000 (rule of 30 Dec; was 10-1000) ("locality", "X"), ("taluka", "Y"*101),
    ("pincode", "012345"), ("pincode", "4110337"), ("pincode", "41103a"),
    ("urgency", True), ("urgency", 0), ("urgency", 6), ("urgency", "3"),
])
def test_draft_conversion_revalidates(field, value):
    with pytest.raises(ValidationError):
        to_complaint_create({**FLAT, field: value, "skipped": [field]})


def test_transcription_preserves_original_description():
    body = {
        "title": "Water leakage",
        "description": "पाणी येत नाही",
        "category_code": "C003",
        "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"},
        "urgency": 3,
    }
    assert ComplaintCreate.model_validate(body).description == "पाणी येत नाही"
    for field, value in (

        ("category_code", "पाणी"),
        ("ai_formatted_description", "पाणी गळती"),
    ):
        with pytest.raises(ValidationError):
            ComplaintCreate.model_validate({**body, field: value})
    result = ComplaintCreate.model_validate({
        **body, "title": "पाणी गळती",
        "location": {"locality": "चिंचवड", "taluka": "भोकर", "pincode": "४३१८०१"},
    })
    assert result.title == "Water leakage"
    assert result.description == body["description"]
    assert result.location.model_dump() == {"locality": "Chinchwad", "taluka": "Bhokar", "pincode": "431801"}


def test_profile_language_is_owner_only(test_env):
    client, _ = test_env
    first = register_citizen(client, "language_first")
    second = register_citizen(client, "language_second")
    for invalid in ({"preferred_language": "fr"}, {"preferred_language": "hi", "role": "admin"}):
        assert client.patch("/auth/me", headers=first, json=invalid).status_code == 422
    assert client.patch("/auth/me", headers=first, json={"preferred_language": "mr"}).status_code == 200
    assert client.get("/auth/me", headers=first).json()["preferred_language"] == "mr"
    assert client.get("/auth/me", headers=second).json()["preferred_language"] == "en"
    response = client.post("/intake/transcribe-fields", headers=first,
                           json={"locality": "शिवाजी नगर", "taluka": "हवेली"})
    assert response.json() == {"title": None, "locality": "Shivaji Nagar", "taluka": "Haveli"}


@pytest.mark.parametrize("skipped", [None, True, "pincode", {}, [], ["title"], ["pincode"]])
def test_only_explicit_pin_skip_is_optional(skipped):
    payload = {**FLAT, "title": "", "pincode": None, "skipped": skipped}
    assert compute_missing_fields(payload) == (["title"] if skipped == ["pincode"] else ["title", "pincode"])


def test_draft_failure_correction_and_replay(test_env):
    client, db = test_env
    seed_official_data(db)
    owner = register_citizen(client, "qa_recovery")
    body = {**FLAT, "urgency": 0}
    draft = client.post("/drafts", headers=owner, json={"payload": body}).json()
    url = "/drafts/" + draft["id"]
    headers = {**owner, "Idempotency-Key": str(uuid4())}
    assert client.post(url+"/submit", headers=headers).status_code == 422
    assert client.get(url, headers=owner).json()["status"] == "draft"
    assert db.scalar(text("select count(*) from complaints")) == 0
    assert client.patch(url, headers=owner, json={"payload": {"urgency": 5}}).status_code == 200
    first = client.post(url+"/submit", headers=headers)
    assert first.status_code == 201
    repeat = client.post(url+"/submit", headers=owner)
    assert repeat.status_code == 200 and repeat.json()["id"] == first.json()["id"]
    for urgency, expected in ((5, 200), (4, 409)):
        other = client.post("/drafts", headers=owner, json={"payload": {**FLAT,"urgency":urgency}})
        result = client.post("/drafts/"+other.json()["id"]+"/submit", headers=headers)
        assert result.status_code == expected
        if expected == 200:
            assert result.json()["id"] == first.json()["id"]
    assert db.scalar(text("select count(*) from complaints")) == 1


@pytest.mark.parametrize("priority", PRIORITY_BASE)
@pytest.mark.parametrize("hint", [None, 1, 3, 5])
def test_urgency_floors(priority, hint):
    for message in ("", "minor", "3 days", "7 days", "live wire", "१० दिवस", "दो दिन"):
        level, _ = suggest_urgency(message, default_priority=priority, model_hint=hint)
        assert max(PRIORITY_BASE[priority], hint or 1) <= level <= 5


@pytest.mark.parametrize("rows", [[[0, 0]], [[1]], [[1, np.inf]], [[np.nan, 2]], [], [1, 2]])
def test_invalid_vector_batches(rows):
    with pytest.raises(ValueError):
        cosine_scores([1, 1], rows)


def test_rank_math_matches_individual_scores():
    rng = np.random.default_rng(42)
    for dim in (1, 3, 1536):
        q = rng.normal(size=dim)
        rows = np.vstack([q, -q, rng.normal(size=(8, dim))])
        actual = cosine_scores(q, rows)
        np.testing.assert_allclose(actual[:2], [1, -1], atol=1e-12)
        for row, score in zip(rows, actual):
            assert -1 <= score <= 1
            assert cosine_similarity(row, q) == pytest.approx(score)
            assert cosine_distance(q, row) == pytest.approx(1 - score)
