from sqlalchemy import text

from tests.test_api import TEST_PASSWORD, login, register_citizen, submit_complaint, test_env  # noqa: F401


def test_registration_and_edit(test_env):
    client, _ = test_env
    fields = {"username": "profile_first", "password": TEST_PASSWORD,
              "name": "  आर्या पाटील  ", "phone": "९००००००००१"}
    for change in ({"name": ""}, {"phone": None}, {"phone": "1234"}, {"email": "abc"}):
        assert client.post("/auth/register", json=fields | change).status_code == 422
    created = client.post("/auth/register", json=fields)
    assert created.status_code == 201
    account = created.json()
    assert account["name"] == "आर्या पाटील" and account["phone"] == "9000000001"
    assert account["email"] is None
    owner = login(client, fields["username"])
    other = register_citizen(client, "profile_other")
    for change in ({"name": None}, {"phone": ""}, {"email": "bad"}, {"role": "admin"},
                   {"id": 45}, {"profile_photo": "bad"}, {"username": "A"}):
        assert client.patch("/auth/me", headers=owner, json=change).status_code == 422
    conflict = client.patch("/auth/me", headers=owner, json={"username": "profile_other", "name": "Wrong"})
    assert conflict.status_code == 409
    assert client.get("/auth/me", headers=owner).json() == account
    changes = {"name": "New Name", "phone": "+919000000002", "username": "new_login",
               "email": "test@example.org"}
    updated = client.patch("/auth/me", headers=owner, json=changes)
    assert updated.json() == account | changes
    assert client.post("/auth/login", json={"username": fields["username"], "password": TEST_PASSWORD}).status_code == 401
    assert client.get("/auth/me", headers=login(client, "new_login")).json() == updated.json()
    assert client.patch("/auth/me", headers=owner, json={"email": None}).json()["email"] is None
    assert client.get("/auth/me", headers=other).json()["username"] == "profile_other"


def test_profile_photo_routes_are_removed(test_env):
    client, _ = test_env
    owner = login(client, "test_water")
    for method in ("GET", "PUT", "DELETE"):
        assert client.request(method, "/auth/me/photo", headers=owner).status_code == 404


def test_contacts_only_admin_list_and_detail(test_env):
    client, db = test_env
    citizen = register_citizen(client, "profile_contact")
    admin, officer = login(client, "test_admin"), login(client, "test_water")
    cid = submit_complaint(client, citizen)["id"]
    path = f"/complaints/{cid}"
    profile = client.patch("/auth/me", headers=citizen, json={
        "name": "Example Person", "phone": "9000000005", "email": "private@example.org"
    }).json()
    for headers in (admin, officer, citizen):
        detail = client.get(path, headers=headers).json()
        listed = next(row for row in client.get("/complaints", headers=headers).json() if row["id"] == cid)
        for row in (detail, listed):
            assert profile["email"] not in str(row)
            if headers == admin:
                assert row["citizen"] == {key: profile[key] for key in ("id", "name", "phone")}
            else:
                assert "citizen" not in row and "citizen_id" not in row
                assert profile["phone"] not in str(row) and profile["name"] not in str(row)
    audit = client.get(path + "/audit-logs", headers=officer)
    assert audit.status_code == 200 and "CITIZEN:" not in audit.text
    db.execute(text("UPDATE complaint_policy_decisions SET mask_identity=true WHERE complaint_id=:id"), {"id": cid})
    assert "citizen" not in client.get(path, headers=admin).json()
    db.execute(text("UPDATE complaint_policy_decisions SET mask_identity=false WHERE complaint_id=:id"), {"id": cid})
    db.execute(text("UPDATE complaints SET restricted=true WHERE id=:id"), {"id": cid})
    assert "citizen" not in client.get(path, headers=admin).json()
