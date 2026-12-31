"""Intake on the live catalog: the model may only choose codes that
POST /complaints accepts, so a ready preview never fails on submission."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.extraction import extract_complaint
from app.ai.intake import load_intake_categories
from app.ai.prompts import COMPLAINT_EXTRACTION_PROMPT, PRACTICE_CATEGORIES, build_extraction_prompt
from app.ai.schemas import ComplaintDraft, ComplaintPreview, draft_model_for
from app.catalog_sync import sync_catalog
from tests.test_api import register_citizen, test_env  # noqa: F401
from tests.test_backend_core import seed_official_data

OFFICIAL = (("C003", "Water Supply / Pipeline leakage"), ("C017", "Women and Child Welfare / Women safety / harassment concern"))


def draft_data(code):
    return {
        "language": "marathi", "title": "Water pipeline leakage",
        "description": "A water pipeline has burst near the bus stand road.",
        "category_code": code,
        "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"},
        "urgency": 4,
    }


def fake_client(code):
    """OpenAI stand-in that answers with whatever schema it was asked for."""
    client = Mock()

    def parse(**kwargs):
        client.kwargs = kwargs
        return SimpleNamespace(status="completed", output=[],
                               output_parsed=kwargs["text_format"].model_validate(draft_data(code)))

    client.responses.parse.side_effect = parse
    return client


def test_prompt_lists_the_given_catalog_and_safety_rules():
    prompt = build_extraction_prompt(OFFICIAL)
    assert "C003: Water Supply / Pipeline leakage" in prompt
    assert "C017: Women and Child Welfare / Women safety / harassment concern" in prompt
    assert "water_leakage" not in prompt
    assert "chai-paani" in prompt and "harassment" in prompt
    assert "Marathi, Hindi, English or a mix" in prompt
    # The default prompt still describes the six practice codes
    for code, _ in PRACTICE_CATEGORIES:
        assert f"{code}:" in COMPLAINT_EXTRACTION_PROMPT


def test_catalog_draft_model_accepts_only_catalog_codes():
    model = draft_model_for(("C003", "C017"))
    assert model.model_validate(draft_data("C003")).category_code == "C003"
    assert model.model_validate(draft_data(None)).category_code is None
    with pytest.raises(ValidationError):
        model.model_validate(draft_data("water_leakage"))
    assert draft_model_for(("C003", "C017")) is model  # cached
    with pytest.raises(ValueError):
        draft_model_for(())


def test_extract_uses_catalog_prompt_and_schema():
    client = fake_client("C017")
    draft = extract_complaint("एक माणूस रोज पाठलाग करतो", client, "test-model", categories=list(OFFICIAL))
    assert draft.category_code == "C017"
    assert client.kwargs["text_format"] is draft_model_for(("C003", "C017"))
    assert "C017: Women and Child Welfare / Women safety / harassment concern" in client.kwargs["instructions"]
    assert client.kwargs["store"] is False

    # Without a catalog the original behaviour is unchanged
    client = fake_client("water_leakage")
    extract_complaint("Pipeline burst", client, "test-model")
    assert client.kwargs["text_format"] is ComplaintDraft


def test_preview_serializes_official_codes():
    draft = draft_model_for(("C003",)).model_validate(draft_data("C003"))
    body = ComplaintPreview(draft=draft, missing_fields=[], validation_errors=[],
                            ready_for_confirmation=False, payload=None).model_dump(mode="json")
    assert body["draft"]["category_code"] == "C003"


def test_live_catalog_prefers_official_codes(test_env):
    _, connection = test_env
    with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
        before = load_intake_categories(db)
    assert {code for code, _ in before} == {c for c, _ in PRACTICE_CATEGORIES}

    seed_official_data(connection)
    with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
        after = load_intake_categories(db)
        sync_catalog(db)  # idempotent: still 30 official codes
        again = load_intake_categories(db)
    assert len(after) == 30 and all(code.startswith("C") for code, _ in after)
    assert after == again
    assert ("C003", "Water Supply / Pipeline leakage") in after


@pytest.mark.parametrize("code,queue,text", [
    ("C003", "ROUTINE", "Water pipeline leaking near the bus stand in Bhokar town 431801."),
    ("C017", "RESTRICTED_REVIEW", "A man keeps following women near the bus stand in Bhokar town 431801."),
])
def test_ready_preview_submits_without_catalog_mismatch(test_env, monkeypatch, code, queue, text):
    """Extension 02 flow on the official catalog: the model answers only with
    catalog codes, the local draft keeps the location, and /intake/confirm
    turns the owner-bound preview into a complaint with the right policy."""
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, f"intake_{code.lower()}")

    @contextmanager
    def fake_create_client():
        yield fake_client(code)

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-used")
    monkeypatch.setattr("app.routers.intake.create_client", fake_create_client)
    preview = client.post("/intake/extract", headers=citizen, json={"text": text})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["draft"]["category_code"] == code
    assert body["draft"]["location"]["taluka"] == "Bhokar"  # local, never the model's
    assert body["ready_for_confirmation"] is True
    assert body["requires_review"] is (queue != "ROUTINE")

    created = client.post("/intake/confirm", headers=citizen, json={
        "report_id": body["report_id"], "confirmed": True, "payload": body["payload"]})
    assert created.status_code == 201, created.text
    decision = connection.exec_driver_sql(
        "SELECT queue FROM complaint_policy_decisions WHERE complaint_id = %s", (created.json()["id"],)
    ).scalar_one()
    assert decision == queue


def test_offline_footpath_intake_is_classified_without_false_review(test_env, monkeypatch):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "footpath_intake")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    preview = client.post("/intake/extract", headers=citizen, json={
        "text": "I have a damaged footpath in my area"})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["draft"]["category_code"] == "C002"
    assert body["requires_review"] is False
    created = client.post("/intake/confirm", headers=citizen, json={
        "report_id": body["report_id"],
        "confirmed": True,
        "payload": {
            "title": body["draft"]["title"],
            "description": "I have a damaged footpath in my area",
            "category_code": "C002",
            "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"},
            "urgency": 3,
        },
    })
    assert created.status_code == 201, created.text
    complaint_id = created.json()["id"]
    assert connection.execute(
        text("SELECT restricted FROM complaints WHERE id = :id"), {"id": complaint_id}
    ).scalar() is False
    assert connection.execute(text(
        "SELECT queue FROM complaint_policy_decisions WHERE complaint_id = :id"
    ), {"id": complaint_id}).scalar_one() == "ROUTINE"


def test_intake_review_flag_uses_human_not_restricted_queue(test_env, monkeypatch):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "intake_needs_review")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    preview = client.post("/intake/extract", headers=citizen, json={
        "text": "Water supply has stopped in our lane for three days"})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["requires_review"] is True
    assert body["draft"]["category_code"] is None

    created = client.post("/intake/confirm", headers=citizen, json={
        "report_id": body["report_id"],
        "confirmed": True,
        "payload": {
            "title": "Irregular water supply",
            "description": "Water supply has stopped in our lane for three days",
            "category_code": "C004",
            "location": {"locality": "Bus Stand", "taluka": "Bhokar", "pincode": "431801"},
            "urgency": 3,
        },
    })
    assert created.status_code == 201, created.text
    complaint_id = created.json()["id"]
    assert connection.execute(
        text("SELECT restricted FROM complaints WHERE id = :id"), {"id": complaint_id}
    ).scalar() is False
    decision = connection.execute(text(
        "SELECT queue, reason_code FROM complaint_policy_decisions WHERE complaint_id = :id"
    ), {"id": complaint_id}).one()
    assert tuple(decision) == ("HUMAN_REVIEW", "INTAKE_REQUIRES_REVIEW")
