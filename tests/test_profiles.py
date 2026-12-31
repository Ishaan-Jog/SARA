from io import BytesIO

from PIL import Image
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


def test_photo_is_private_and_reencoded(test_env):
    import base64
    client, _ = test_env
    owner = login(client, "test_water")
    other = login(client, "test_admin")
    route = "/auth/me/photo"
    buf = BytesIO()
    Image.new("RGB", (512, 256), "blue").save(buf, "PNG")
    saved = client.put(route, headers=owner, files={"file": ("pic.png", buf.getvalue())})
    assert saved.status_code == 200
    image = Image.open(BytesIO(base64.b64decode(saved.json()["photo"].split(",")[1])))
    assert image.format == "JPEG" and image.size == (384, 192) and not image.getexif()
    noise = BytesIO()
    Image.effect_noise((240, 240), 80).convert("RGB").save(noise, "PNG")
    png = noise.getvalue()
    assert 145_000 <= len(png) <= 155_000
    large = client.put(route, headers=owner, files={"file": ("profile.png", png, "image/png")})
    assert large.status_code == 200, large.text
    image = Image.open(BytesIO(base64.b64decode(large.json()["photo"].split(",")[1])))
    assert image.format == "JPEG" and image.size == (240, 240)
    for image_format, mime in (("JPEG", "image/jpeg"), ("WEBP", "image/webp")):
        source = BytesIO()
        Image.new("RGB", (80, 60), "green").save(source, image_format)
        response = client.put(route, headers=owner,
                              files={"file": (f"profile.{image_format.lower()}", source.getvalue(), mime)})
        assert response.status_code == 200, response.text
        image = Image.open(BytesIO(base64.b64decode(response.json()["photo"].split(",")[1])))
        assert image.format == "JPEG" and image.size == (80, 60)
    large = client.put(route, headers=owner, files={"file": ("profile.png", png, "image/png")})
    assert large.status_code == 200

    assert client.get(route, headers=other).json()["photo"] is None
    oversized_pixels = BytesIO()
    Image.new("RGB", (4001, 4000), "white").save(oversized_pixels, "PNG", optimize=True)
    assert len(oversized_pixels.getvalue()) < 3 * 1024 * 1024
    animated = BytesIO()
    frames = [Image.new("RGB", (16, 16), color) for color in ("red", "blue")]
    frames[0].save(animated, "WEBP", save_all=True, append_images=frames[1:], duration=100, loop=0)
    for body, code in (
        (b"", 422), (b"not an image", 422), (b"<svg/>", 422),
        (oversized_pixels.getvalue(), 422), (animated.getvalue(), 422),
        (b"x" * (3 * 1024 * 1024 + 1), 413),
    ):
        assert client.put(route, headers=owner, files={"file": ("fake.jpg", body)}).status_code == code
    assert client.get(route, headers=owner).json() == large.json()
    assert client.delete(route, headers=owner).status_code == 200
    assert client.get(route, headers=owner).json()["photo"] is None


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
