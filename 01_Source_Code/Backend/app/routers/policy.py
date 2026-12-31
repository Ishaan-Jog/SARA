"""FastAPI endpoints for Extension 01 — live policy and schema updates."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, File, HTTPException, Path, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from app import crud, services
from app.authorization import authorize
from app.database import DatabaseSession, write_transaction
from app.policy_updates import (
    PolicyValidationError,
    activate_snapshot,
    log_version_event,
    questions_for,
    validate_answers,
    validate_snapshot,
)
from app.followups import mark_followups_answered
from app.security import CurrentUser

router = APIRouter(tags=["Live Policy (Extension 01)"])


class AnswersUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, Any]


def _read_bundle(
    departments: UploadFile,
    categories: UploadFile,
    local_rules: UploadFile,
    fields: UploadFile,
) -> dict[str, bytes]:
    return {
        "departments_bytes": departments.file.read(),
        "categories_bytes": categories.file.read(),
        "local_rules_bytes": local_rules.file.read(),
        "fields_bytes": fields.file.read(),
    }


@router.get("/policy/active")
def get_active_policy(db: DatabaseSession, user: CurrentUser):
    row = db.execute(
        text(
            """
            SELECT version, snapshot_hash, activated_at, summary
            FROM policy_versions WHERE is_active = TRUE
            """
        )
    ).mappings().one_or_none()
    if row is None:
        return {"version": "V1", "source": "baseline_demo_tables", "summary": {}}
    return {**dict(row), "source": "policy_versions"}


@router.get("/policy/versions")
def list_policy_versions(db: DatabaseSession, user: CurrentUser):
    authorize(db, user, "policy")
    versions = [
        dict(r) for r in db.execute(
            text("SELECT version, snapshot_hash, is_active, activated_by, activated_at, summary FROM policy_versions ORDER BY activated_at DESC")
        ).mappings().all()
    ]
    logs = [
        dict(r) for r in db.execute(
            text("SELECT id, version, outcome, actor_id, errors, re_evaluated, created_at FROM policy_version_log ORDER BY id DESC LIMIT 100")
        ).mappings().all()
    ]
    return {"versions": versions, "log": logs}


@router.get("/policy/schema/{category_code}")
def get_category_schema(db: DatabaseSession, user: CurrentUser, category_code: str = Path(min_length=1, max_length=50)):
    active = db.scalar(text("SELECT version FROM policy_versions WHERE is_active = TRUE"))
    if not active:
        return {"version": "V1", "category_code": category_code, "required_fields": [], "evidence_mode": None}
    cat = db.execute(
        text(
            """
            SELECT category_id, responsible_department_id, sla_days, required_fields,
                   evidence_mode, supervisor_hours, senior_hours, sensitive, identity_hiding,
                   auto_resolution_allowed
            FROM policy_categories
            WHERE version = :v AND category_id = :c
            """
        ),
        {"v": active, "c": category_code},
    ).mappings().one_or_none()
    if cat is None:
        raise HTTPException(status_code=404, detail="Category not found in active policy")
    fields = []
    if cat["required_fields"]:
        rows = db.execute(
            text(
                """
                SELECT field_id, prompt, field_type, constraint_spec
                FROM policy_fields
                WHERE version = :v AND field_id = ANY(:ids)
                ORDER BY field_id
                """
            ),
            {"v": active, "ids": cat["required_fields"]},
        ).mappings().all()
        fields = [dict(r) for r in rows]
    return {
        "version": active,
        "category_code": cat["category_id"],
        "responsible_department_id": cat["responsible_department_id"],
        "sla_days": cat["sla_days"],
        "evidence_mode": cat["evidence_mode"],
        "escalation_hours": [cat["supervisor_hours"], cat["senior_hours"]],
        "sensitive": cat["sensitive"],
        "identity_hiding": cat["identity_hiding"],
        "auto_resolution_allowed": cat["auto_resolution_allowed"],
        "required_fields": fields,
    }


@router.post("/policy/versions/{version}/validate")
def validate_policy_version(
    db: DatabaseSession,
    user: CurrentUser,
    version: str = Path(pattern=r"^V[0-9]+$"),
    departments: UploadFile = File(...),
    categories: UploadFile = File(...),
    local_rules: UploadFile = File(...),
    fields: UploadFile = File(...),
):
    authorize(db, user, "policy")
    bundle = _read_bundle(departments, categories, local_rules, fields)
    try:
        snap = validate_snapshot(version, **bundle)
    except PolicyValidationError as exc:
        return JSONResponse(
            status_code=422,
            content={
                "detail": "Policy validation failed. No changes were applied.",
                "version": version,
                "errors": [e.as_dict() for e in exc.errors],
            },
        )
    return {
        "version": snap.version,
        "valid": True,
        "snapshot_hash": snap.snapshot_hash,
        "counts": {
            "departments": len(snap.departments),
            "categories": len(snap.categories),
            "local_rules": len(snap.local_rules),
            "fields": len(snap.fields),
        },
    }


@router.post("/policy/versions/{version}/activate")
def activate_policy_version(
    db: DatabaseSession,
    user: CurrentUser,
    version: str = Path(pattern=r"^V[0-9]+$"),
    departments: UploadFile = File(...),
    categories: UploadFile = File(...),
    local_rules: UploadFile = File(...),
    fields: UploadFile = File(...),
):
    authorize(db, user, "policy")
    bundle = _read_bundle(departments, categories, local_rules, fields)
    try:
        snap = validate_snapshot(version, **bundle)
    except PolicyValidationError as exc:
        active = db.scalar(text("SELECT version FROM policy_versions WHERE is_active = TRUE")) or "V1"
        with write_transaction(db):  # nothing else is written: only the rejection is recorded
            log_version_event(
                db, version=version, outcome="rejected", actor_id=user.id, errors=exc.errors,
            )
        return JSONResponse(
            status_code=422,
            content={
                "detail": f"Policy update rejected; active version {active} remains in effect.",
                "version": version,
                "active_version": active,
                "errors": [e.as_dict() for e in exc.errors],
            },
        )
    with write_transaction(db):
        return activate_snapshot(db, snap, actor_id=user.id)


@router.get("/complaints/{complaint_id}/policy-history")
def complaint_policy_history(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    services.find_complaint(db, complaint_id, user)
    rows = db.execute(
        text(
            """
            SELECT policy_version, previous_dept_id, new_dept_id, previous_deadline,
                   new_deadline, reason_code, missing_fields, created_at
            FROM complaint_policy_history
            WHERE complaint_id = :cid
            ORDER BY created_at, id
            """
        ),
        {"cid": complaint_id},
    ).mappings().all()
    return {"complaint_id": complaint_id, "history": [dict(r) for r in rows]}


@router.get("/complaints/{complaint_id}/questions")
def complaint_questions(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0)):
    """The extra questions the active policy still needs answered for this complaint."""
    complaint = services.find_complaint(db, complaint_id, user)
    pending = list(complaint.missing_fields or []) + [f for f in (complaint.invalid_fields or {}) if f not in (complaint.missing_fields or [])]
    return {
        "complaint_id": complaint.id,
        "policy_version": complaint.policy_version,
        "questions": questions_for(db, complaint.policy_version, pending, complaint.invalid_fields or {}),
        "answers": complaint.answers_json or {},
    }


@router.patch("/complaints/{complaint_id}/answers")
def update_complaint_answers(
    data: AnswersUpdate,
    db: DatabaseSession,
    user: CurrentUser,
    complaint_id: int = Path(gt=0),
):
    authorize(db, user, "register")
    with write_transaction(db):
        complaint = services.find_complaint(db, complaint_id, user, lock=True)
        active = db.scalar(text("SELECT version FROM policy_versions WHERE is_active = TRUE"))
        if not active or complaint.category is None or not complaint.category.external_category_id:
            raise HTTPException(status_code=409, detail="No active dynamic schema for this complaint")

        cat = db.execute(
            text("SELECT required_fields FROM policy_categories WHERE version = :v AND category_id = :c"),
            {"v": active, "c": complaint.category.external_category_id},
        ).mappings().one_or_none()
        if cat is None:
            raise HTTPException(status_code=409, detail="Category not found in active policy")

        field_defs = {
            r["field_id"]: dict(r)
            for r in db.execute(
                text("SELECT field_id, prompt, field_type, constraint_spec FROM policy_fields WHERE version = :v"),
                {"v": active},
            ).mappings().all()
        }

        merged = {**(complaint.answers_json or {}), **data.answers}
        missing, invalid = validate_answers(cat["required_fields"], field_defs, merged)

        db.execute(
            text(
                """
                UPDATE complaints
                SET answers_json = CAST(:answers AS JSONB),
                    missing_fields = :missing,
                    invalid_fields = CAST(:invalid AS JSONB)
                WHERE id = :cid
                """
            ),
            {
                "cid": complaint.id,
                "answers": json.dumps(merged),
                "missing": missing,
                "invalid": json.dumps(invalid),
            },
        )
        ready = not missing and not invalid
        if ready:
            # Answering the questions is the citizen's reply to a "missing information" follow-up.
            mark_followups_answered(db, complaint.id, reason="missing_info")
        crud.add_audit(db, complaint.id, f"Answers updated ({', '.join(sorted(data.answers))}); "
                       + ("all required details given." if ready else f"still missing: {', '.join(missing + list(invalid))}"),
                       services.actor_name(user))
        return {
            "complaint_id": complaint.id,
            "policy_version": active,
            "answers_json": merged,
            "missing_fields": missing,
            "invalid_fields": invalid,
            "ready": not missing and not invalid,
        }