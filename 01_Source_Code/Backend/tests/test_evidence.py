"""Extension 04: field verification and anti-spoofing."""
import importlib.util
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

from app.ai.evidence import EvidenceRejected, analyse, assess, to_signed
from tests.test_api import login, register_citizen, test_env  # noqa: F401
from tests.test_backend_core import make_officer, seed_official_data, submit

_spec = importlib.util.spec_from_file_location("samples", Path(__file__).parent.parent / "scripts" / "make_evidence_samples.py")
samples_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(samples_module)


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    return samples_module.main(tmp_path_factory.mktemp("evidence"))


def row(facts, *, id, complaint_id=1, kind="after"):
    return {"id": id, "complaint_id": complaint_id, "kind": kind, "sha256": facts.sha256, "phash": to_signed(facts.phash),
            "crop_hashes": [to_signed(h) for h in facts.crop_hashes], "width": facts.width, "height": facts.height,
            "taken_at": facts.taken_at, "gps_lat": facts.gps_lat, "gps_lon": facts.gps_lon,
            "sharpness": facts.sharpness, "brightness": facts.brightness}


def codes(result):
    return {k: [f["code"] for f in v] for k, v in result["findings"].items()}


# ------------------------------------------------------------------ the checks

def test_upload_facts_and_metadata_is_stripped(samples):
    facts = analyse(samples["before"].read_bytes())
    assert facts.taken_at is not None and facts.gps_lat == pytest.approx(19.213, abs=0.001)
    stored = Image.open(io.BytesIO(facts.sanitized_jpeg))
    assert len(stored.getexif()) == 0  # no GPS or camera data leaves the server
    with pytest.raises(EvidenceRejected):
        analyse(b"not an image")


def test_plausible_repair(samples):
    before, after = analyse(samples["before"].read_bytes()), analyse(samples["after_repaired"].read_bytes())
    result = assess(after=row(after, id=2), before=row(before, id=1, kind="before"),
                    complaint_created_at=datetime.now(timezone.utc) - timedelta(hours=1), others=[])
    c = codes(result)
    assert result["verdict"] == "plausible", result
    assert {"SAME_SCENE_CHANGED", "SAME_LOCATION", "TIME_CONSISTENT", "IMAGE_CLEAR", "NOT_SEEN_BEFORE"} <= set(c["matched"])
    assert c["suspicious"] == [] and c["uncertain"] == []


def test_cropped_copy_from_another_complaint(samples):
    earlier = analyse(samples["after_repaired"].read_bytes())
    cropped = analyse(samples["after_cropped"].read_bytes())
    before = analyse(samples["before"].read_bytes())
    result = assess(after=row(cropped, id=9, complaint_id=2), before=row(before, id=8, complaint_id=2, kind="before"),
                    complaint_created_at=datetime.now(timezone.utc) - timedelta(hours=1),
                    others=[row(earlier, id=3, complaint_id=1)])
    c = codes(result)
    assert result["verdict"] == "needs_review"
    assert "CROPPED_COPY" in c["suspicious"]
    assert {"NO_TIMESTAMP", "NO_LOCATION"} <= set(c["uncertain"])  # missing metadata: ask, don't accuse
    finding = result["findings"]["suspicious"][0]
    assert finding["evidence"]["photo_id"] == 3 and finding["evidence"]["complaint_id"] == 1


def test_different_location_and_old_photo(samples):
    before = analyse(samples["before"].read_bytes())
    created = datetime.now(timezone.utc) - timedelta(hours=1)
    far = assess(after=row(analyse(samples["after_far"].read_bytes()), id=2), before=row(before, id=1, kind="before"),
                 complaint_created_at=created, others=[])
    assert "DIFFERENT_LOCATION" in codes(far)["suspicious"] and far["verdict"] == "needs_review"
    old = assess(after=row(analyse(samples["after_old"].read_bytes()), id=2), before=row(before, id=1, kind="before"),
                 complaint_created_at=created, others=[])
    assert "TAKEN_BEFORE_COMPLAINT" in codes(old)["suspicious"]


def test_same_photo_twice_and_missing_before(samples):
    before = analyse(samples["before"].read_bytes())
    created = datetime.now(timezone.utc) - timedelta(hours=1)
    same = assess(after=row(before, id=2), before=row(before, id=1, kind="before"), complaint_created_at=created, others=[])
    assert "REUSED_FILE" in codes(same)["suspicious"]
    alone = assess(after=row(analyse(samples["after_repaired"].read_bytes()), id=2), before=None,
                   complaint_created_at=created, others=[])
    assert alone["verdict"] == "more_evidence" and "NO_BEFORE_PHOTO" in codes(alone)["uncertain"]


def test_unclear_photo_asks_for_more_evidence(samples):
    small = Image.open(samples["after_repaired"]).resize((320, 240)).point(lambda v: v // 6)
    buf = io.BytesIO()
    small.save(buf, format="JPEG")
    facts = analyse(buf.getvalue())
    before = analyse(samples["before"].read_bytes())
    result = assess(after=row(facts, id=2), before=row(before, id=1, kind="before"),
                    complaint_created_at=datetime.now(timezone.utc) - timedelta(hours=1), others=[])
    unclear = [f for f in result["findings"]["uncertain"] if f["code"] == "UNCLEAR_IMAGE"]
    assert unclear and "not a sign of cheating" in unclear[0]["text"]


# ------------------------------------------------------------------ the API

def upload(client, headers, complaint_id, kind, path):
    return client.post(f"/complaints/{complaint_id}/evidence", headers=headers, data={"kind": kind},
                       files={"photo": (path.name, path.read_bytes(), "image/jpeg")})


def test_evidence_workflow_end_to_end(test_env, samples):
    client, connection = test_env
    seed_official_data(connection)
    make_officer(connection, "field_officer", "D002")
    officer, admin = login(client, "field_officer"), login(client, "test_admin")
    citizen_a, citizen_b = register_citizen(client, "ev_citizen_a"), register_citizen(client, "ev_citizen_b")
    first = submit(client, citizen_a, "C003")
    second = submit(client, citizen_b, "C003", description="Another pipeline leak reported near the market road.")

    # Citizen may add a before photo, but not an after photo.
    assert upload(client, citizen_a, first["id"], "before", samples["before"]).status_code == 201
    assert upload(client, citizen_a, first["id"], "after", samples["after_repaired"]).status_code == 403

    # Plausible repair on the first complaint.
    r = upload(client, officer, first["id"], "after", samples["after_repaired"])
    assert r.status_code == 201 and r.json()["has_location"] is True
    image = client.get(r.json()["image_url"], headers=officer)
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    assert len(Image.open(io.BytesIO(image.content)).getexif()) == 0
    result = client.post(f"/complaints/{first['id']}/evidence/assess", headers=officer).json()
    assert result["verdict"] == "plausible" and result["status"] == "not_required"
    assert client.patch(f"/complaints/{first['id']}/status", headers=officer, json={"status": "In Progress"}).status_code == 200
    resp = client.patch(f"/complaints/{first['id']}/status", headers=officer,
                        json={"status": "Resolved", "resolution_note": "Pothole patched and pipe repaired."})
    assert resp.status_code == 200, resp.text

    # A cropped copy of that photo used for a different complaint goes to a person.
    up = upload(client, officer, second["id"], "after", samples["after_cropped"])
    assert up.status_code == 201, up.text
    review = client.post(f"/complaints/{second['id']}/evidence/assess", headers=officer)
    assert review.status_code == 201, review.text
    review = review.json()
    assert review["verdict"] == "needs_review" and review["status"] == "pending"
    assert any(f["code"] == "CROPPED_COPY" for f in review["findings"]["suspicious"])
    client.patch(f"/complaints/{second['id']}/status", headers=officer, json={"status": "In Progress"})
    blocked = client.patch(f"/complaints/{second['id']}/status", headers=officer,
                           json={"status": "Resolved", "resolution_note": "Repaired the leak today."})
    assert blocked.status_code == 409 and "human review" in blocked.json()["detail"]

    # Only an administrator decides, and not the person who asked for the check.
    assert client.post(f"/evidence-reviews/{review['id']}/decision", headers=officer,
                       json={"decision": "reject", "note": "Looks reused"}).status_code == 403
    queue = client.get("/evidence-reviews", headers=admin).json()
    assert [q["id"] for q in queue] == [review["id"]]
    decided = client.post(f"/evidence-reviews/{review['id']}/decision", headers=admin,
                          json={"decision": "reject", "note": "Cropped copy of complaint #%d's photo." % first["id"]})
    assert decided.status_code == 200 and decided.json()["status"] == "rejected"
    again = client.patch(f"/complaints/{second['id']}/status", headers=officer,
                         json={"status": "Resolved", "resolution_note": "Repaired the leak today."})
    assert again.status_code == 409 and "rejected" in again.json()["detail"]

    # Separation of duties: the admin who requested a check cannot decide it.
    upload(client, admin, second["id"], "after", samples["after_far"])
    own = client.post(f"/complaints/{second['id']}/evidence/assess", headers=admin).json()
    assert own["status"] == "pending"
    assert client.post(f"/evidence-reviews/{own['id']}/decision", headers=admin,
                       json={"decision": "approve", "note": "I took this one"}).status_code == 409

    # The citizen sees outcomes, not internal findings; other citizens see nothing.
    mine = client.get(f"/complaints/{second['id']}/evidence", headers=citizen_b).json()
    assert mine["reviews"] and "findings" not in mine["reviews"][0]
    assert client.get(f"/complaints/{second['id']}/evidence", headers=citizen_a).status_code == 404

    # AI audit entries exist for every check.
    events = connection.exec_driver_sql(
        "SELECT action FROM ai_audit_events WHERE agent = 'evidence-agent' ORDER BY id").scalars().all()
    assert events == ["evidence_plausible", "evidence_needs_review", "evidence_more_evidence"]  # no before photo: ask, not accuse


# ---- hardening (security pass, 31 Dec): decoders and image size are checked before decoding
import io as _io
import warnings as _warnings

import pytest as _pytest
from PIL import Image as _Image

from app.ai.evidence import EvidenceRejected as _Rejected, analyse as _analyse


def _encode(fmt, size=(64, 48), mode="RGB", **kw):
    buf = _io.BytesIO()
    _Image.new(mode, size, (120, 90, 60) if mode == "RGB" else 0).save(buf, format=fmt, **kw)
    return buf.getvalue()


@_pytest.mark.parametrize("data,message", [
    (lambda: _encode("PNG", (14000, 14000), "L", optimize=True), "too large"),   # ~185 KB decompression bomb
    (lambda: _encode("PNG", (9500, 9500), "L", optimize=True), "too large"),     # 90 megapixels
    (lambda: _encode("TIFF", (10, 10), "I"), "not a readable photo"),            # TIFF decoder never runs
    (lambda: _encode("GIF"), "not a readable photo"),
    (lambda: _encode("BMP"), "not a readable photo"),
    (lambda: _encode("JPEG")[:300], "not a readable photo"),
    (lambda: b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 8, "not a readable photo"),
])
def test_hostile_or_odd_files_are_refused_cleanly(data, message):
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore")
        with _pytest.raises(_Rejected, match=message):
            _analyse(data())


@_pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_normal_phone_photos_still_work(fmt):
    assert _analyse(_encode(fmt, (4000, 3000))).width > 0
