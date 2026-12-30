"""Extension 01 — Live versioned policy & schema updates (V2-V4).

Validates a complete 4-CSV replacement bundle in memory before touching the DB:
  - department_directory.csv
  - grievance_category_master.csv
  - local_rules.csv
  - fields.csv

Never partially applies an update, never mutates demo_grievances (V1 history),
and never duplicates work orders on repeated activation of the same snapshot.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import crud, policy
from app.orchestration import actions

REQUIRED_DEPT_COLS = {
    "department_id", "department_name", "service_scope", "jurisdiction_type",
    "jurisdiction_mapping", "contact_email_demo", "contact_channel",
    "mock_webhook_id", "is_real_contact", "notes",
}
REQUIRED_CATEGORY_COLS = {
    "category_id", "category", "subcategory", "responsible_department_id",
    "responsible_department", "default_assignee", "sla_days", "sensitive",
    "identity_hiding", "default_priority", "auto_resolution_allowed",
    "policy_note", "required_fields",
}
REQUIRED_LOCAL_RULE_COLS = {
    "category_id", "taluka", "department_id", "sla_days", "require_review",
}
REQUIRED_FIELD_COLS = {"field_id", "prompt", "type", "constraint"}

VALID_PRIORITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
VALID_FIELD_TYPES = {"text", "integer", "boolean", "enum"}
VALID_EVIDENCE_MODES = {"before_after", "officer_note"}
INT_RANGE_RE = re.compile(r"^(\d+)\.\.(\d+)$")
ESCALATION_RE = re.compile(r"^(\d+)\|(\d+)$")
DEFAULT_SUPERVISOR_HOURS = 24
DEFAULT_SENIOR_HOURS = 12


@dataclass(frozen=True)
class PolicyError:
    file: str
    row: int
    key: str
    code: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "row": self.row,
            "key": self.key,
            "code": self.code,
            "message": self.message,
        }


@dataclass
class ParsedSnapshot:
    version: str
    snapshot_hash: str
    departments: list[dict[str, Any]] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)
    categories: list[dict[str, Any]] = field(default_factory=list)
    local_rules: list[dict[str, Any]] = field(default_factory=list)


class PolicyValidationError(ValueError):
    def __init__(self, version: str, errors: list[PolicyError]):
        self.version = version
        self.errors = errors
        super().__init__(f"Policy snapshot {version} failed validation with {len(errors)} error(s)")


def _parse_bool(raw: str | None) -> bool | None:
    val = (raw or "").strip()
    if val == "True":
        return True
    if val == "False":
        return False
    return None


def _parse_positive_int(raw: str | None) -> int | None:
    val = (raw or "").strip()
    if not val.isdigit():
        return None
    n = int(val)
    return n if n > 0 else None


def _read_csv_rows(raw_bytes: bytes, filename: str, required_cols: set[str],
                   errors: list[PolicyError]) -> list[tuple[int, dict[str, str]]]:
    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        errors.append(PolicyError(filename, 1, "", "INVALID_ENCODING", "File must be UTF-8 encoded."))
        return []
    reader = csv.DictReader(io.StringIO(decoded))
    headers = set(reader.fieldnames or [])
    missing = sorted(required_cols - headers)
    if missing:
        errors.append(PolicyError(
            filename, 1, "", "MISSING_COLUMNS",
            f"Missing required column(s): {', '.join(missing)}",
        ))
        return []
    return [(idx, {k: (v or "").strip() for k, v in row.items()})
            for idx, row in enumerate(reader, start=2)]


def compute_snapshot_hash(
    departments_bytes: bytes,
    categories_bytes: bytes,
    local_rules_bytes: bytes,
    fields_bytes: bytes,
) -> str:
    h = hashlib.sha256()
    for label, blob in (
        (b"departments", departments_bytes),
        (b"categories", categories_bytes),
        (b"local_rules", local_rules_bytes),
        (b"fields", fields_bytes),
    ):
        h.update(label + b"\x00" + hashlib.sha256(blob).digest() + b"\x00")
    return h.hexdigest()


def validate_snapshot(
    version: str,
    *,
    departments_bytes: bytes,
    categories_bytes: bytes,
    local_rules_bytes: bytes,
    fields_bytes: bytes,
) -> ParsedSnapshot:
    """Validate all 4 CSVs together. Raises PolicyValidationError if any check fails."""
    errors: list[PolicyError] = []
    dept_rows = _read_csv_rows(departments_bytes, "department_directory.csv", REQUIRED_DEPT_COLS, errors)
    field_rows = _read_csv_rows(fields_bytes, "fields.csv", REQUIRED_FIELD_COLS, errors)
    cat_rows = _read_csv_rows(categories_bytes, "grievance_category_master.csv", REQUIRED_CATEGORY_COLS, errors)
    rule_rows = _read_csv_rows(local_rules_bytes, "local_rules.csv", REQUIRED_LOCAL_RULE_COLS, errors)

    snap = ParsedSnapshot(
        version=version,
        snapshot_hash=compute_snapshot_hash(
            departments_bytes, categories_bytes, local_rules_bytes, fields_bytes
        ),
    )

    # 1. Departments
    dept_ids: set[str] = set()
    for line_no, r in dept_rows:
        did = r["department_id"]
        if not did:
            errors.append(PolicyError("department_directory.csv", line_no, "", "EMPTY_ID", "department_id is required."))
            continue
        if did in dept_ids:
            errors.append(PolicyError("department_directory.csv", line_no, did, "DUPLICATE_ID", f"Duplicate department_id '{did}'."))
            continue
        is_real = _parse_bool(r["is_real_contact"])
        if is_real is not False:
            errors.append(PolicyError("department_directory.csv", line_no, did, "REAL_CONTACT_FORBIDDEN", "is_real_contact must be False."))
            continue
        dept_ids.add(did)
        snap.departments.append({**r, "is_real_contact": False})

    # 2. Dynamic fields
    field_ids: set[str] = set()
    for line_no, r in field_rows:
        fid = r["field_id"]
        ftype = r["type"]
        spec = r["constraint"]
        if not fid:
            errors.append(PolicyError("fields.csv", line_no, "", "EMPTY_ID", "field_id is required."))
            continue
        if fid in field_ids:
            errors.append(PolicyError("fields.csv", line_no, fid, "DUPLICATE_ID", f"Duplicate field_id '{fid}'."))
            continue
        if ftype not in VALID_FIELD_TYPES:
            errors.append(PolicyError("fields.csv", line_no, fid, "INVALID_FIELD_TYPE", f"Unsupported type '{ftype}'."))
            continue
        if ftype == "integer":
            m = INT_RANGE_RE.match(spec)
            if not m or int(m.group(1)) > int(m.group(2)):
                errors.append(PolicyError("fields.csv", line_no, fid, "INVALID_CONSTRAINT", f"Integer constraint '{spec}' must be a..b with a <= b."))
                continue
        elif ftype == "enum":
            choices = [c.strip() for c in spec.split("|") if c.strip()]
            if not choices or len(choices) != len(set(choices)):
                errors.append(PolicyError("fields.csv", line_no, fid, "INVALID_CONSTRAINT", f"Enum constraint '{spec}' must list unique non-empty choices separated by '|'."))
                continue
        elif spec:
            errors.append(PolicyError("fields.csv", line_no, fid, "UNEXPECTED_CONSTRAINT", f"Type '{ftype}' must have an empty constraint."))
            continue
        field_ids.add(fid)
        snap.fields.append({
            "field_id": fid,
            "prompt": r["prompt"],
            "field_type": ftype,
            "constraint_spec": spec,
        })

    # 3. Categories
    cat_ids: set[str] = set()
    for line_no, r in cat_rows:
        cid = r["category_id"]
        if not cid:
            errors.append(PolicyError("grievance_category_master.csv", line_no, "", "EMPTY_ID", "category_id is required."))
            continue
        if cid in cat_ids:
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "DUPLICATE_ID", f"Duplicate category_id '{cid}'."))
            continue
        cat_ids.add(cid)

        row_ok = True
        did = r["responsible_department_id"]
        if did not in dept_ids:
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "UNKNOWN_DEPARTMENT", f"Department '{did}' does not exist in department_directory.csv."))
            row_ok = False

        sla_days = _parse_positive_int(r["sla_days"])
        if sla_days is None:
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "INVALID_SLA", f"sla_days '{r['sla_days']}' must be a positive integer."))
            row_ok = False

        sensitive = _parse_bool(r["sensitive"])
        identity_hiding = _parse_bool(r["identity_hiding"])
        auto_res = _parse_bool(r["auto_resolution_allowed"])
        if None in (sensitive, identity_hiding, auto_res):
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "INVALID_BOOLEAN", "sensitive, identity_hiding, and auto_resolution_allowed must be True or False."))
            row_ok = False
        elif (sensitive or identity_hiding) and auto_res:
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "UNSAFE_CLOSURE", "Protected category (sensitive or identity_hiding) cannot set auto_resolution_allowed=True."))
            row_ok = False

        prio = r["default_priority"].upper()
        if prio not in VALID_PRIORITIES:
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "INVALID_PRIORITY", f"default_priority '{r['default_priority']}' is invalid."))
            row_ok = False

        req_fields = [f.strip() for f in r["required_fields"].split("|") if f.strip()]
        for fid in req_fields:
            if fid not in field_ids:
                errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "UNKNOWN_FIELD", f"Required field '{fid}' does not exist in fields.csv."))
                row_ok = False

        ev_mode = r.get("evidence_mode") or None
        if ev_mode is not None and ev_mode not in VALID_EVIDENCE_MODES:
            errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "INVALID_EVIDENCE_MODE", f"evidence_mode '{ev_mode}' must be before_after or officer_note."))
            row_ok = False

        sup_h, sen_h = DEFAULT_SUPERVISOR_HOURS, DEFAULT_SENIOR_HOURS
        esc_raw = r.get("escalation_hours", "")
        if esc_raw:
            m = ESCALATION_RE.match(esc_raw)
            if not m or int(m.group(1)) <= 0 or int(m.group(2)) <= 0:
                errors.append(PolicyError("grievance_category_master.csv", line_no, cid, "INVALID_ESCALATION_HOURS", f"escalation_hours '{esc_raw}' must be positive integers 'supervisor|senior'."))
                row_ok = False
            else:
                sup_h, sen_h = int(m.group(1)), int(m.group(2))

        if row_ok:
            snap.categories.append({
                "category_id": cid,
                "category": r["category"],
                "subcategory": r["subcategory"],
                "responsible_department_id": did,
                "responsible_department": r["responsible_department"],
                "default_assignee": r["default_assignee"],
                "sla_days": sla_days,
                "sensitive": sensitive,
                "identity_hiding": identity_hiding,
                "default_priority": prio,
                "auto_resolution_allowed": auto_res,
                "policy_note": r["policy_note"],
                "required_fields": req_fields,
                "evidence_mode": ev_mode,
                "supervisor_hours": sup_h,
                "senior_hours": sen_h,
            })

    # 4. Local rules
    rule_keys: set[tuple[str, str]] = set()
    for line_no, r in rule_rows:
        cid, taluka, did = r["category_id"], r["taluka"], r["department_id"]
        rk = (cid, taluka)
        if not cid or not taluka:
            errors.append(PolicyError("local_rules.csv", line_no, f"{cid}:{taluka}", "EMPTY_KEY", "category_id and taluka are required."))
            continue
        if rk in rule_keys:
            errors.append(PolicyError("local_rules.csv", line_no, f"{cid}:{taluka}", "DUPLICATE_RULE", f"Duplicate local rule for ({cid}, {taluka})."))
            continue
        rule_keys.add(rk)
        if cid not in cat_ids:
            errors.append(PolicyError("local_rules.csv", line_no, f"{cid}:{taluka}", "UNKNOWN_CATEGORY", f"Category '{cid}' does not exist in grievance_category_master.csv."))
            continue
        if did not in dept_ids:
            errors.append(PolicyError("local_rules.csv", line_no, f"{cid}:{taluka}", "UNKNOWN_DEPARTMENT", f"Department '{did}' does not exist in department_directory.csv."))
            continue
        sla_days = _parse_positive_int(r["sla_days"])
        if sla_days is None:
            errors.append(PolicyError("local_rules.csv", line_no, f"{cid}:{taluka}", "INVALID_SLA", f"sla_days '{r['sla_days']}' must be a positive integer."))
            continue
        req_review = _parse_bool(r["require_review"])
        if req_review is None:
            errors.append(PolicyError("local_rules.csv", line_no, f"{cid}:{taluka}", "INVALID_BOOLEAN", "require_review must be True or False."))
            continue
        snap.local_rules.append({
            "category_id": cid,
            "taluka": taluka,
            "department_id": did,
            "sla_days": sla_days,
            "require_review": req_review,
        })

    if errors:
        raise PolicyValidationError(version, errors)
    return snap


def _taluka_key(value: str | None) -> str:
    return " ".join((value or "").lower().split())


# ---------------------------------------------------------------- answer validation

def validate_answer_value(field_def: dict[str, Any], value: Any) -> str | None:
    """Validate one dynamic field answer against an active policy_fields row."""
    ftype = field_def["field_type"]
    spec = field_def["constraint_spec"]
    if ftype == "text":
        if not isinstance(value, str) or not value.strip():
            return "Must be non-empty text."
    elif ftype == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return "Must be a whole number."
        lo, hi = map(int, spec.split(".."))
        if not (lo <= value <= hi):
            return f"Must be between {lo} and {hi}."
    elif ftype == "boolean":
        if not isinstance(value, bool):
            return "Must be true or false."
    elif ftype == "enum":
        choices = [c for c in spec.split("|") if c]
        if not isinstance(value, str) or value not in choices:
            return f"Must be one of: {', '.join(choices)}."
    return None


def validate_answers(
    required_fields: list[str],
    field_defs: dict[str, dict[str, Any]],
    answers: dict[str, Any] | None,
) -> tuple[list[str], dict[str, str]]:
    """Return (missing_fields, invalid_fields) for a complaint."""
    data = answers or {}
    missing: list[str] = []
    invalid: dict[str, str] = {}
    for fid in required_fields:
        if fid not in data or data[fid] is None or (isinstance(data[fid], str) and not data[fid].strip()):
            missing.append(fid)
            continue
        fdef = field_defs.get(fid)
        if fdef is not None:
            err = validate_answer_value(fdef, data[fid])
            if err:
                invalid[fid] = err
    return missing, invalid


# ---------------------------------------------------------------- DB logging & activation

def log_version_event(
    db: Session,
    *,
    version: str,
    outcome: str,
    actor_id: int | None,
    snapshot_hash: str | None = None,
    errors: list[PolicyError] | None = None,
    re_evaluated: int = 0,
) -> None:
    """Record an activation, a repeat or a rejection in the caller's transaction, so the log
    matches what was committed (an activation that fails leaves no "activated" entry)."""
    db.execute(
        text(
            """
            INSERT INTO policy_version_log
                (version, snapshot_hash, outcome, actor_id, errors, re_evaluated)
            VALUES (:version, :hash, :outcome, :actor, CAST(:errors AS JSONB), :re_evaluated)
            """
        ),
        {
            "version": version,
            "hash": snapshot_hash,
            "outcome": outcome,
            "actor": actor_id,
            "errors": json.dumps([e.as_dict() for e in (errors or [])]),
            "re_evaluated": re_evaluated,
        },
    )


def _sync_live_catalog(db: Session, snap: ParsedSnapshot) -> None:
    """Keep live departments & categories tables aligned with the active policy version."""
    min_sla_by_dept: dict[str, int] = {}
    for c in snap.categories:
        d = c["responsible_department_id"]
        min_sla_by_dept[d] = min(min_sla_by_dept.get(d, c["sla_days"]), c["sla_days"])

    for d in snap.departments:
        db.execute(
            text(
                """
                INSERT INTO departments (name, sla_hours, external_department_id)
                VALUES (:name, :sla_hours, :ext_id)
                ON CONFLICT (external_department_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    sla_hours = EXCLUDED.sla_hours
                """
            ),
            {
                "name": d["department_name"],
                "sla_hours": min_sla_by_dept.get(d["department_id"], 3) * 24,
                "ext_id": d["department_id"],
            },
        )

    dept_id_map = {
        r.external_department_id: r.id
        for r in db.execute(text(
            "SELECT id, external_department_id FROM departments WHERE external_department_id IS NOT NULL"
        ))
    }

    for c in snap.categories:
        db.execute(
            text(
                """
                INSERT INTO categories (code, name, department_id, sla_hours, external_category_id)
                VALUES (:code, :name, :dept_id, :sla_hours, :ext_id)
                ON CONFLICT (code) DO UPDATE SET
                    name = EXCLUDED.name,
                    department_id = EXCLUDED.department_id,
                    sla_hours = EXCLUDED.sla_hours,
                    external_category_id = EXCLUDED.external_category_id
                """
            ),
            {
                "code": c["category_id"],
                "name": f"{c['category']} / {c['subcategory']}"[:100],
                "dept_id": dept_id_map[c["responsible_department_id"]],
                "sla_hours": c["sla_days"] * 24,
                "ext_id": c["category_id"],
            },
        )


def activate_snapshot(db: Session, snap: ParsedSnapshot, actor_id: int) -> dict[str, Any]:
    """Atomically store, activate, sync catalog, and re-evaluate open complaints.

    Caller commits via write_transaction(db).
    """
    existing = db.execute(
        text("SELECT version, snapshot_hash, is_active FROM policy_versions WHERE version = :v"),
        {"v": snap.version},
    ).mappings().one_or_none()

    if existing and existing["snapshot_hash"] == snap.snapshot_hash and existing["is_active"]:
        log_version_event(
            db, version=snap.version, outcome="noop_idempotent",
            actor_id=actor_id, snapshot_hash=snap.snapshot_hash,
        )
        return {
            "version": snap.version,
            "status": "noop_idempotent",
            "re_evaluated": 0,
            "work_orders_queued": 0,
            "missing_field_cases": 0,
        }

    # Deactivate prior active version and upsert version row
    db.execute(text("UPDATE policy_versions SET is_active = FALSE WHERE is_active = TRUE"))
    summary = {
        "departments": len(snap.departments),
        "categories": len(snap.categories),
        "local_rules": len(snap.local_rules),
        "fields": len(snap.fields),
    }
    db.execute(
        text(
            """
            INSERT INTO policy_versions (version, snapshot_hash, is_active, activated_by, summary)
            VALUES (:v, :h, TRUE, :actor, CAST(:summary AS JSONB))
            ON CONFLICT (version) DO UPDATE SET
                snapshot_hash = EXCLUDED.snapshot_hash,
                is_active = TRUE,
                activated_by = EXCLUDED.activated_by,
                activated_at = CURRENT_TIMESTAMP,
                summary = EXCLUDED.summary
            """
        ),
        {"v": snap.version, "h": snap.snapshot_hash, "actor": actor_id, "summary": json.dumps(summary)},
    )

    # Replace snapshot rows for this version
    for tbl in ("policy_local_rules", "policy_categories", "policy_fields", "policy_departments"):
        db.execute(text(f"DELETE FROM {tbl} WHERE version = :v"), {"v": snap.version})

    for d in snap.departments:
        db.execute(
            text(
                """
                INSERT INTO policy_departments
                    (version, department_id, department_name, service_scope, jurisdiction_type,
                     jurisdiction_mapping, contact_email_demo, contact_channel, mock_webhook_id,
                     is_real_contact, notes)
                VALUES
                    (:version, :department_id, :department_name, :service_scope, :jurisdiction_type,
                     :jurisdiction_mapping, :contact_email_demo, :contact_channel, :mock_webhook_id,
                     :is_real_contact, :notes)
                """
            ),
            {"version": snap.version, **d},
        )
    for f in snap.fields:
        db.execute(
            text(
                """
                INSERT INTO policy_fields (version, field_id, prompt, field_type, constraint_spec)
                VALUES (:version, :field_id, :prompt, :field_type, :constraint_spec)
                """
            ),
            {"version": snap.version, **f},
        )
    for c in snap.categories:
        db.execute(
            text(
                """
                INSERT INTO policy_categories
                    (version, category_id, category, subcategory, responsible_department_id,
                     responsible_department, default_assignee, sla_days, sensitive, identity_hiding,
                     default_priority, auto_resolution_allowed, policy_note, required_fields,
                     evidence_mode, supervisor_hours, senior_hours)
                VALUES
                    (:version, :category_id, :category, :subcategory, :responsible_department_id,
                     :responsible_department, :default_assignee, :sla_days, :sensitive, :identity_hiding,
                     :default_priority, :auto_resolution_allowed, :policy_note, :required_fields,
                     :evidence_mode, :supervisor_hours, :senior_hours)
                """
            ),
            {"version": snap.version, **c},
        )
    for lr in snap.local_rules:
        db.execute(
            text(
                """
                INSERT INTO policy_local_rules
                    (version, category_id, taluka, department_id, sla_days, require_review)
                VALUES (:version, :category_id, :taluka, :department_id, :sla_days, :require_review)
                """
            ),
            {"version": snap.version, **lr},
        )

    _sync_live_catalog(db, snap)

    # Build fast in-memory lookup maps for open-case re-evaluation
    dept_pk_by_ext = {
        r.external_department_id: r.id
        for r in db.execute(text(
            "SELECT id, external_department_id FROM departments WHERE external_department_id IS NOT NULL"
        ))
    }
    cat_map = {c["category_id"]: c for c in snap.categories}
    rule_map = {(lr["category_id"], _taluka_key(lr["taluka"])): lr for lr in snap.local_rules}
    field_defs = {f["field_id"]: f for f in snap.fields}

    open_cases = db.execute(
        text(
            """
            SELECT c.id, c.department_id, c.taluka, c.created_at, c.sla_deadline,
                   c.answers_json, c.restricted, cat.external_category_id
            FROM complaints c
            JOIN categories cat ON cat.id = c.category_id
            WHERE c.status NOT IN ('Resolved', 'Closed', 'Rejected')
              AND cat.external_category_id IS NOT NULL
            ORDER BY c.id
            FOR UPDATE OF c
            """
        )
    ).mappings().all()

    re_evaluated = 0
    work_orders_queued = 0
    missing_field_cases = 0

    for case in open_cases:
        ext_cid = case["external_category_id"]
        cat_rule = cat_map.get(ext_cid)
        if cat_rule is None:
            continue

        local = rule_map.get((ext_cid, _taluka_key(case["taluka"])))
        effective_ext_dept = local["department_id"] if local else cat_rule["responsible_department_id"]
        effective_sla_days = local["sla_days"] if local else cat_rule["sla_days"]
        extra_review = bool(local["require_review"]) if local else False

        new_dept_id = dept_pk_by_ext[effective_ext_dept]
        new_deadline = case["created_at"] + timedelta(days=effective_sla_days)
        missing, invalid = validate_answers(cat_rule["required_fields"], field_defs, case["answers_json"])
        if missing or invalid:
            missing_field_cases += 1

        protected_case = bool(cat_rule["sensitive"] or cat_rule["identity_hiding"] or case["restricted"])
        reason = "LOCAL_RULE_UPDATE" if local else "POLICY_VERSION_UPDATE"
        if extra_review and not protected_case:
            reason = "LOCAL_RULE_REQUIRE_REVIEW"

        db.execute(
            text(
                """
                UPDATE complaints
                SET department_id = :dept_id,
                    sla_deadline = :deadline,
                    policy_version = :version,
                    missing_fields = :missing,
                    invalid_fields = CAST(:invalid AS JSONB),
                    -- One way: a case that becomes protected stays restricted (same rule as new complaints).
                    restricted = restricted OR :now_protected
                WHERE id = :id
                """
            ),
            {
                "id": case["id"],
                "dept_id": new_dept_id,
                "deadline": new_deadline,
                "version": snap.version,
                "missing": missing,
                "invalid": json.dumps(invalid),
                "now_protected": bool(cat_rule["sensitive"] or cat_rule["identity_hiding"]
                                      or not cat_rule["auto_resolution_allowed"]),
            },
        )

        # Upsert policy decision honoring master protections (local require_review=False never clears them)
        if protected_case:
            decision = policy.PolicyDecision(
                queue="RESTRICTED_REVIEW",
                reason_code="SENSITIVE_CATEGORY" if cat_rule["sensitive"] else "IDENTITY_HIDING",
                rule_text=policy.RULES["SENSITIVE_CATEGORY" if cat_rule["sensitive"] else "IDENTITY_HIDING"],
                mask_identity=bool(cat_rule["identity_hiding"]),
                external_ai_allowed=False,
                ai_may_propose_resolution=False,
                policy_version=snap.version,
            )
        elif extra_review:
            decision = policy.PolicyDecision(
                queue="HUMAN_REVIEW",
                reason_code="LOCAL_RULE_REQUIRE_REVIEW",
                rule_text="Active local rule requires human review for this category and taluka.",
                mask_identity=False,
                external_ai_allowed=False,
                ai_may_propose_resolution=False,
                policy_version=snap.version,
            )
        else:
            decision = policy.PolicyDecision(
                queue="ROUTINE",
                reason_code="ELIGIBLE_ROUTINE" if cat_rule["auto_resolution_allowed"] else "NOT_AUTO_RESOLUTION_ELIGIBLE",
                rule_text=policy.RULES["ELIGIBLE_ROUTINE" if cat_rule["auto_resolution_allowed"] else "NOT_AUTO_RESOLUTION_ELIGIBLE"],
                mask_identity=False,
                external_ai_allowed=True,
                ai_may_propose_resolution=bool(cat_rule["auto_resolution_allowed"]),
                policy_version=snap.version,
            )
        policy.save_decision(db, case["id"], decision, ext_cid)

        db.execute(
            text(
                """
                INSERT INTO complaint_policy_history
                    (complaint_id, policy_version, previous_dept_id, new_dept_id,
                     previous_deadline, new_deadline, reason_code, missing_fields)
                VALUES
                    (:cid, :version, :prev_dept, :new_dept, :prev_dl, :new_dl, :reason, :missing)
                """
            ),
            {
                "cid": case["id"],
                "version": snap.version,
                "prev_dept": case["department_id"],
                "new_dept": new_dept_id,
                "prev_dl": case["sla_deadline"],
                "new_dl": new_deadline,
                "reason": reason,
                "missing": missing,
            },
        )
        crud.add_audit(
            db, case["id"],
            f"Policy {snap.version} applied: dept_id={new_dept_id}, sla={effective_sla_days}d",
            "SYSTEM:policy",
        )

        # Idempotent work order only when routing or deadline actually changed
        if case["department_id"] != new_dept_id or case["sla_deadline"] != new_deadline:
            webhook_id = actions.department_webhook_id(db, new_dept_id, effective_ext_dept)
            queued = actions.enqueue_webhook(
                db, case["id"],
                mock_webhook_id=webhook_id,
                event="work_order.policy_updated",
                payload={
                    "complaint_id": case["id"],
                    "policy_version": snap.version,
                    "sla_deadline": new_deadline.isoformat(),
                    "missing_fields": missing,
                },
                dedupe_key=f"policy_update:{snap.version}:{case['id']}",
            )
            if queued:
                work_orders_queued += 1

        re_evaluated += 1

    log_version_event(
        db, version=snap.version, outcome="activated", actor_id=actor_id,
        snapshot_hash=snap.snapshot_hash, re_evaluated=re_evaluated,
    )
    return {
        "version": snap.version,
        "status": "activated",
        "re_evaluated": re_evaluated,
        "work_orders_queued": work_orders_queued,
        "missing_field_cases": missing_field_cases,
    }

# ---------------------------------------------------------------- new complaints

def active_routing(db: Session, external_category_id: str | None, taluka: str | None) -> dict[str, Any] | None:
    """How the ACTIVE policy routes a new complaint: department, deadline in days, required
    questions and whether a local rule asks for human review. None when no version is active
    (V1 baseline) or the category is not in it, so creation keeps the catalog defaults."""
    if not external_category_id:
        return None
    version = db.scalar(text("SELECT version FROM policy_versions WHERE is_active = TRUE"))
    if not version:
        return None
    cat = db.execute(text("""
        SELECT responsible_department_id, sla_days, required_fields
        FROM policy_categories WHERE version = :v AND category_id = :c"""),
        {"v": version, "c": external_category_id}).mappings().one_or_none()
    if cat is None:
        return None
    rule = None
    for r in db.execute(text("""
            SELECT taluka, department_id, sla_days, require_review
            FROM policy_local_rules WHERE version = :v AND category_id = :c"""),
            {"v": version, "c": external_category_id}).mappings().all():
        if _taluka_key(r["taluka"]) == _taluka_key(taluka):
            rule = r
            break
    ext_dept = rule["department_id"] if rule else cat["responsible_department_id"]
    dept_id = db.scalar(text("SELECT id FROM departments WHERE external_department_id = :d"), {"d": ext_dept})
    if dept_id is None:
        return None
    return {
        "version": version,
        "department_id": dept_id,
        "external_department_id": ext_dept,
        "sla_days": rule["sla_days"] if rule else cat["sla_days"],
        "required_fields": list(cat["required_fields"] or []),
        "require_review": bool(rule["require_review"]) if rule else False,
        "local_rule": rule is not None,
    }


def questions_for(db: Session, version: str | None, field_ids: list[str],
                  invalid: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Prompts and answer rules for the given fields in a policy version."""
    if not version or not field_ids:
        return []
    rows = db.execute(text("""
        SELECT field_id, prompt, field_type, constraint_spec FROM policy_fields
        WHERE version = :v AND field_id = ANY(:ids)"""), {"v": version, "ids": field_ids}).mappings().all()
    by_id = {r["field_id"]: dict(r) for r in rows}
    out = []
    for fid in field_ids:
        if fid in by_id:
            q = by_id[fid]
            if q["field_type"] == "enum":
                q["choices"] = [c for c in q["constraint_spec"].split("|") if c]
            elif q["field_type"] == "integer":
                lo, hi = q["constraint_spec"].split("..")
                q["min"], q["max"] = int(lo), int(hi)
            q["error"] = (invalid or {}).get(fid)
            out.append(q)
    return out
