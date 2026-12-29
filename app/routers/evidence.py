"""Extension 04 routes: field evidence upload, automated checks and human review.

* Officers (in scope) and admins upload before/after photos; the citizen who
  filed the complaint may add a before photo.
* POST .../evidence/assess compares the latest after photo with the before
  photo, the complaint time and every other stored photo.
* Anything suspicious or uncertain becomes a pending human review. While a
  review is pending or rejected, the case cannot be marked Resolved.
* A plausible result is still only advisory: the citizen confirms closure.
"""
from __future__ import annotations

import json
import os
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Path, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app import crud, observability, policy, services
from app.ai.evidence import EvidenceRejected, analyse, assess, to_signed
from app.ai.evidence_vision import describe_change
from app.ai.llm import LLMError, create_client
from app.database import DatabaseSession, write_transaction
from app.orchestration.actions import enqueue_notification, record_ai_event
from app.security import CurrentUser

router = APIRouter(tags=["Field verification"])
RULES_MODEL = "deterministic-evidence-v1"


def _visible_complaint(db, complaint_id: int, user):
    """Same visibility as the rest of the API (citizen: own; officer: department and clearance)."""
    return services.find_complaint(db, complaint_id, user)


def _evidence_out(row: dict) -> dict:
    return {
        "id": row["id"], "complaint_id": row["complaint_id"], "kind": row["kind"],
        "uploader_role": row["uploader_role"], "created_at": row["created_at"],
        "width": row["width"], "height": row["height"], "taken_at": row["taken_at"],
        "has_location": row["gps_lat"] is not None, "camera": row["camera"],
        "image_url": f"/evidence/{row['id']}/image",
    }


def _rows(db, sql: str, **params) -> list[dict]:
    return [dict(r) for r in db.execute(text(sql), params).mappings().all()]


EVIDENCE_COLUMNS = ("id, complaint_id, kind, uploaded_by, uploader_role, sha256, phash, crop_hashes, width, height, "
                    "taken_at, gps_lat, gps_lon, camera, sharpness, brightness, created_at")


@router.post("/complaints/{complaint_id}/evidence", status_code=201)
def upload_evidence(
    db: DatabaseSession,
    user: CurrentUser,
    complaint_id: int = Path(gt=0),
    kind: Literal["before", "after"] = Form(...),
    photo: UploadFile = File(..., description="JPEG, PNG or WebP, up to 8 MB"),
):
    if user.role == "citizen" and kind != "before":
        raise HTTPException(status_code=403, detail="Citizens can add a before photo only.")
    complaint = _visible_complaint(db, complaint_id, user)
    if complaint.status == "Closed":
        raise HTTPException(status_code=409, detail="This complaint is closed.")
    try:
        facts = analyse(photo.file.read(8 * 1024 * 1024 + 1))
    except EvidenceRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    with write_transaction(db):
        row = db.execute(text(f"""
            INSERT INTO field_evidence (complaint_id, kind, uploaded_by, uploader_role, sha256, phash, crop_hashes,
                width, height, taken_at, gps_lat, gps_lon, camera, sharpness, brightness, image)
            VALUES (:cid, :kind, :uid, :role, :sha, :phash, :crops, :w, :h, :taken, :lat, :lon, :camera, :sharp, :bright, :image)
            RETURNING {EVIDENCE_COLUMNS}
        """), {
            "cid": complaint_id, "kind": kind, "uid": user.id, "role": user.role, "sha": facts.sha256,
            "phash": to_signed(facts.phash), "crops": [to_signed(h) for h in facts.crop_hashes],
            "w": facts.width, "h": facts.height, "taken": facts.taken_at, "lat": facts.gps_lat, "lon": facts.gps_lon,
            "camera": facts.camera, "sharp": facts.sharpness, "bright": facts.brightness, "image": facts.sanitized_jpeg,
        }).mappings().one()
        crud.add_audit(db, complaint_id, f"Field evidence added: {kind} photo #{row['id']}", services.actor_name(user))
    return _evidence_out(dict(row))


@router.get("/complaints/{complaint_id}/evidence")
def list_evidence(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    _visible_complaint(db, complaint_id, user)
    photos = _rows(db, f"SELECT {EVIDENCE_COLUMNS} FROM field_evidence WHERE complaint_id = :id ORDER BY created_at, id", id=complaint_id)
    reviews = _rows(db, """
        SELECT id, complaint_id, before_id, after_id, verdict, findings, explanation, explanation_model, status,
               requested_by, reviewer_id, review_note, decided_at, created_at
        FROM evidence_reviews WHERE complaint_id = :id ORDER BY created_at DESC, id DESC""", id=complaint_id)
    if user.role == "citizen":
        # Citizens see the outcome, not the internal findings.
        reviews = [{k: r[k] for k in ("id", "status", "verdict", "created_at", "decided_at")} for r in reviews]
    return {"photos": [_evidence_out(p) for p in photos], "reviews": reviews,
            "label": "Automated checks and AI descriptions are advisory. They cannot prove that a repair happened."}


@router.get("/evidence/{evidence_id}/image", response_class=Response,
            responses={200: {"content": {"image/jpeg": {}}}})
def evidence_image(db: DatabaseSession, user: CurrentUser, evidence_id: int = Path(gt=0)):
    row = db.execute(text("SELECT complaint_id, image FROM field_evidence WHERE id = :id"), {"id": evidence_id}).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    _visible_complaint(db, row["complaint_id"], user)
    return Response(content=bytes(row["image"]), media_type="image/jpeg")  # re-encoded: no EXIF, no GPS


@router.post("/complaints/{complaint_id}/evidence/assess", status_code=201)
def assess_evidence(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    if user.role not in ("officer", "admin"):
        raise HTTPException(status_code=403, detail="Staff access required")
    complaint = _visible_complaint(db, complaint_id, user)
    latest = lambda kind: (_rows(db, f"""SELECT {EVIDENCE_COLUMNS} FROM field_evidence
        WHERE complaint_id = :id AND kind = :kind ORDER BY created_at DESC, id DESC LIMIT 1""", id=complaint_id, kind=kind) or [None])[0]
    after, before = latest("after"), latest("before")
    if after is None:
        raise HTTPException(status_code=409, detail="Upload an after photo first.")
    exclude = [after["id"]] + ([before["id"]] if before else [])
    others = _rows(db, f"SELECT {EVIDENCE_COLUMNS} FROM field_evidence WHERE NOT (id = ANY(:ids))", ids=exclude)

    with observability.trace("evidence-check", trace_name="field-verification", as_type="evaluator",
                             tags=["sara", "evidence"],
                             input={"complaint_id": complaint_id, "after_id": after["id"],
                                    "before_id": before["id"] if before else None, "compared_with": len(others)}) as (root, _info):
        result = assess(after=after, before=before, complaint_created_at=complaint.created_at, others=others)
        codes = {k: [f["code"] for f in v] for k, v in result["findings"].items()}
        observability.record(root, output={"verdict": result["verdict"], **codes})

        explanation, explanation_model = None, None
        decision = policy.get_decision(db, complaint_id)
        if os.getenv("OPENAI_API_KEY") and decision and decision.get("external_ai_allowed"):
            images = {r["id"]: bytes(r["image"]) for r in db.execute(
                text("SELECT id, image FROM field_evidence WHERE id = ANY(:ids)"), {"ids": exclude}).mappings()}
            try:
                with create_client() as client:
                    explanation_model = os.getenv("OPENAI_MODEL", "gpt-6-luna")
                    explanation = describe_change(before_jpeg=images.get(before["id"]) if before else None,
                                                  after_jpeg=images[after["id"]],
                                                  category=complaint.category.name if complaint.category else "civic issue",
                                                  client=client, model=explanation_model)
            except LLMError:
                explanation, explanation_model = None, None

    status = "not_required" if result["verdict"] == "plausible" else "pending"
    with write_transaction(db):
        review = db.execute(text("""
            INSERT INTO evidence_reviews (complaint_id, before_id, after_id, verdict, findings, explanation,
                                          explanation_model, status, requested_by)
            VALUES (:cid, :b, :a, :verdict, CAST(:findings AS JSONB), CAST(:expl AS JSONB), :model, :status, :uid)
            RETURNING id, created_at
        """), {"cid": complaint_id, "b": before["id"] if before else None, "a": after["id"],
               "verdict": result["verdict"], "findings": json.dumps(result["findings"], default=str),
               "expl": json.dumps(explanation) if explanation else None, "model": explanation_model,
               "status": status, "uid": user.id}).mappings().one()
        counts = {k: len(v) for k, v in result["findings"].items()}
        record_ai_event(
            db, complaint_id, agent="evidence-agent", action=f"evidence_{result['verdict']}",
            model=RULES_MODEL + (f" + {explanation_model}" if explanation_model else ""),
            reason_code=result["verdict"].upper(),
            reasoning=(f"{counts['matched']} matched, {counts['suspicious']} suspicious, {counts['uncertain']} uncertain. "
                       + ("Sent to a human reviewer." if status == "pending" else "Advisory only; the citizen still confirms.")),
            details={"review_id": review["id"], **codes},
        )
        if status == "pending":
            enqueue_notification(db, complaint_id, audience="review_queue", template="evidence_review_needed",
                                 payload={"complaint_id": complaint_id, "review_id": review["id"], "verdict": result["verdict"]},
                                 dedupe_key=f"evidence-review-{review['id']}")
    return {"id": review["id"], "complaint_id": complaint_id, "verdict": result["verdict"], "status": status,
            "findings": result["findings"], "explanation": explanation, "explanation_model": explanation_model,
            "created_at": review["created_at"]}


@router.get("/evidence-reviews")
def list_reviews(db: DatabaseSession, user: CurrentUser,
                 status: Literal["pending", "approved", "rejected", "not_required"] | None = "pending",
                 limit: int = Query(default=50, ge=1, le=200)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return _rows(db, """
        SELECT r.id, r.complaint_id, r.verdict, r.status, r.findings, r.requested_by, r.reviewer_id,
               r.review_note, r.created_at, r.decided_at, r.before_id, r.after_id
        FROM evidence_reviews r
        WHERE CAST(:status AS TEXT) IS NULL OR r.status = :status
        ORDER BY r.created_at DESC LIMIT :limit""", status=status, limit=limit)


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    note: str = Field(min_length=5, max_length=1000)


@router.post("/evidence-reviews/{review_id}/decision")
def decide_review(data: ReviewDecision, db: DatabaseSession, user: CurrentUser, review_id: int = Path(gt=0)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    with write_transaction(db):
        review = db.execute(text("""
            SELECT r.id, r.complaint_id, r.status, r.requested_by, e.uploaded_by
            FROM evidence_reviews r JOIN field_evidence e ON e.id = r.after_id
            WHERE r.id = :id FOR UPDATE OF r""") , {"id": review_id}).mappings().one_or_none()
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found")
        if review["status"] != "pending":
            raise HTTPException(status_code=409, detail="This review has already been decided.")
        if user.id in (review["requested_by"], review["uploaded_by"]):
            raise HTTPException(status_code=409, detail="A different person must review this evidence.")
        status = "approved" if data.decision == "approve" else "rejected"
        db.execute(text("""UPDATE evidence_reviews SET status = :s, reviewer_id = :u, review_note = :n,
                           decided_at = CURRENT_TIMESTAMP WHERE id = :id"""),
                   {"s": status, "u": user.id, "n": data.note, "id": review_id})
        crud.add_audit(db, review["complaint_id"], f"Field evidence review #{review_id} {status}: {data.note}"[:500],
                       services.actor_name(user))
    return {"id": review_id, "status": status}
