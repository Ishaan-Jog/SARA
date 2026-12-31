import re

import httpx
from fastapi.testclient import TestClient

from app.routers import public_status
from app.database import SessionLocal
from app.services import _next_registration_number
from tests.test_api import test_env, TEST_PASSWORD  # noqa: F401
from main import app


def _reset_rate_limits():
    with public_status._rate_lock:
        public_status._rate_buckets.clear()


def _login(client: TestClient, username: str, password: str = TEST_PASSWORD) -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


class _FakeResponse:
    def __init__(self, body: dict):
        self._body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self._body


def test_registration_number_format_and_uniqueness():
    pattern = re.compile(r"^SARA-2026-\d{6}$")
    with SessionLocal() as db:
        first = _next_registration_number(db, 2026)
        second = _next_registration_number(db, 2026)
        db.rollback()
    assert pattern.match(first), f"Unexpected format: {first}"
    assert pattern.match(second), f"Unexpected format: {second}"
    assert int(second.split("-")[-1]) == int(first.split("-")[-1]) + 1


def test_public_status_rejects_missing_token(monkeypatch):
    _reset_rate_limits()
    called = False

    def fake_post(*args, **kwargs):
        nonlocal called
        called = True
        return _FakeResponse({"success": True})

    monkeypatch.setattr(public_status.httpx, "post", fake_post)
    client = TestClient(app)

    resp = client.post(
        "/api/public/status",
        json={"registration_number": "SARA-2026-ABCDEF", "recaptcha_token": "   "},
    )
    assert resp.status_code == 400
    assert called is False


def test_public_status_rejects_invalid_token(monkeypatch):
    _reset_rate_limits()
    monkeypatch.setattr(
        public_status.httpx,
        "post",
        lambda *args, **kwargs: _FakeResponse({"success": False, "error-codes": ["invalid-input-response"]}),
    )
    client = TestClient(app)

    resp = client.post(
        "/api/public/status",
        json={"registration_number": "SARA-2026-ABCDEF", "recaptcha_token": "bad-token"},
    )
    assert resp.status_code == 400


def test_public_status_handles_siteverify_timeout(monkeypatch):
    _reset_rate_limits()

    def raise_timeout(*args, **kwargs):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(public_status.httpx, "post", raise_timeout)
    client = TestClient(app)

    resp = client.post(
        "/api/public/status",
        json={"registration_number": "SARA-2026-ABCDEF", "recaptcha_token": "valid-looking-token"},
    )
    assert resp.status_code == 400


def test_public_status_rate_limit(monkeypatch):
    _reset_rate_limits()
    monkeypatch.setattr(
        public_status.httpx,
        "post",
        lambda *args, **kwargs: _FakeResponse({"success": False}),
    )
    client = TestClient(app)
    for _ in range(public_status.STATUS_RATE_LIMIT):
        resp = client.post(
            "/api/public/status",
            json={"registration_number": "SARA-2026-ABCDEF", "recaptcha_token": "bad"},
        )
        assert resp.status_code == 400
    blocked = client.post(
        "/api/public/status",
        json={"registration_number": "SARA-2026-ABCDEF", "recaptcha_token": "bad"},
    )
    assert blocked.status_code == 429


def test_public_status_lookup_returns_only_non_sensitive_fields(test_env, monkeypatch):  # noqa: F811
    _reset_rate_limits()
    seen_calls: list[dict] = []

    def fake_post(url, data=None, timeout=None):
        seen_calls.append({"url": url, "data": data, "timeout": timeout})
        return _FakeResponse({"success": True})

    monkeypatch.setattr(public_status.httpx, "post", fake_post)
    client, _ = test_env
    reg = client.post(
        "/auth/register",
        json={"username": "public_status_citizen", "password": TEST_PASSWORD, "name": "Public Status Citizen", "phone": "9876500011"},
    )
    assert reg.status_code == 201, reg.text
    citizen_headers = _login(client, "public_status_citizen")

    created_1 = client.post(
        "/complaints",
        headers=citizen_headers,
        json={
            "title": "Water pipe leak near school",
            "description": "Private phone 9876543210 leaking pipe near gate",
            "category_code": "water_leakage",
            "location": {"locality": "Station Road", "taluka": "Nanded", "pincode": "431601"},
            "urgency": 3,
        },
    )
    assert created_1.status_code == 201, created_1.text
    c1 = created_1.json()

    created_2 = client.post(
        "/complaints",
        headers=citizen_headers,
        json={
            "title": "Another water pipe leak",
            "description": "Second leak near main market",
            "category_code": "water_leakage",
            "location": {"locality": "Main Market", "taluka": "Nanded", "pincode": "431601"},
            "urgency": 2,
        },
    )
    assert created_2.status_code == 201, created_2.text
    c2 = created_2.json()

    assert c1["registration_number"] != c2["registration_number"]
    assert c1["registration_number"].startswith("SARA-")

    # Case-insensitive & trimmed lookup WITHOUT auth header
    lookup = client.post(
        "/api/public/status",
        json={
            "registration_number": f"  {c1['registration_number'].lower()}  ",
            "recaptcha_token": "mock-valid-token",
        },
    )
    assert lookup.status_code == 200, lookup.text
    assert seen_calls[0]["url"] == public_status.RECAPTCHA_VERIFY_URL
    assert seen_calls[0]["data"]["response"] == "mock-valid-token"
    assert seen_calls[0]["timeout"] == public_status.RECAPTCHA_TIMEOUT_SECONDS

    data = lookup.json()
    assert set(data.keys()) == {
        "registration_number",
        "status",
        "category",
        "department",
        "created_at",
        "updated_at",
        "timeline",
    }
    assert data["registration_number"] == c1["registration_number"]
    assert data["status"] == c1["status"]
    assert data["department"] == c1["department"]
    assert len(data["timeline"]) >= 1
    assert "9876543210" not in str(data)
    assert "Station Road" not in str(data)
    assert "Water pipe leak near school" not in str(data)

    # Unknown registration number returns 404
    missing = client.post(
        "/api/public/status",
        json={
            "registration_number": "SARA-2099-ZZZZZZ",
            "recaptcha_token": "mock-valid-token",
        },
    )
    assert missing.status_code == 404
