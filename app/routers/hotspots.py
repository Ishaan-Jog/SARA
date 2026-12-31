"""Extension 06 routes: recurring hotspots, possible root causes, preventive inspections.

* GET  /hotspots                         staff; computed on request, optional simulated clock
* GET  /complaints/{id}/hotspot          staff; the pattern around one complaint
* POST /hotspots/scan                    admin; turns recurring hotspots into inspection proposals
* GET  /hotspots/inspections             staff; officers see their own department's proposals
* POST /hotspots/inspections/{id}/decision  officer of that department or admin

Inputs are live complaints (restricted ones excluded) and the synthetic history
(rows flagged sensitive or identity-hiding excluded). Outputs carry case IDs,
dates, places and categories only, never complaint text. Nothing here changes a
complaint: a person decides whether to inspect.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app import crud, services
from app.ai.hotspots import LINK_DAYS, LOOKBACK_DAYS, MIN_RETURN_DAYS, SAME_INCIDENT_DAYS, Report, find_hotspots
from app.catalog_sync import PRACTICE_TO_OFFICIAL
from app.database import DatabaseSession, write_transaction
from app.orchestration.actions import enqueue_notification, record_ai_event
from app.security import CurrentUser

router = APIRouter(tags=["Recurring hotspots"])
AGENT = "hotspot-agent"
RULES_MODEL = "deterministic-hotspots-v1"
ALL_KINDS = ("recurring", "persistent_unrepaired", "single_incident")


def _staff(user) -> None:
    if user.role not in ("officer", "admin"):
        raise HTTPException(status_code=403, detail="Staff access required")


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _day_start(d) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def load_reports(db, *, include_history: bool = True) -> list[Report]:
    practice = PRACTICE_TO_OFFICIAL
    live = db.execute(text("""
        SELECT c.id, c.taluka, c.locality, c.pincode, c.status, c.created_at, c.resolved_at,
               cat.code, cat.name AS category_name, cat.external_category_id,
               d.id AS department_id, d.external_department_id
        FROM complaints c
        JOIN categories cat ON cat.id = c.category_id
        JOIN departments d ON d.id = c.department_id
        WHERE NOT c.restricted AND c.status <> 'Rejected'
    """)).mappings().all()
    reports = []
    for r in live:
        category = r["external_category_id"] or practice.get(r["code"]) or r["code"]
        repaired = r["resolved_at"] if r["status"] in ("Resolved", "Closed") else None
        reports.append(Report(
            ref=f"#{r['id']}", source="live", complaint_id=r["id"], category=category,
            category_name=r["category_name"], department=r["external_department_id"] or f"live:{r['department_id']}",
            taluka=r["taluka"], locality=r["locality"], pincode=r["pincode"], status=r["status"],
            reported_at=r["created_at"], repaired_at=repaired))
    if include_history:
        history = db.execute(text("""
            SELECT grievance_id, category_id, subcategory, department_id, broad_location_taluka,
                   broad_location_locality, submission_date, resolution_date, status
            FROM demo_grievances
            WHERE NOT sensitive AND NOT identity_hiding
        """)).mappings().all()
        for h in history:
            repaired = h["resolution_date"] if h["status"] in ("Resolved", "Closed") else None
            reports.append(Report(
                ref=h["grievance_id"], source="history", category=h["category_id"],
                category_name=h["subcategory"], department=h["department_id"],
                taluka=h["broad_location_taluka"], locality=h["broad_location_locality"], status=h["status"],
                reported_at=_day_start(h["submission_date"]),
                repaired_at=_day_start(repaired) if repaired else None))
    return reports


def _user_departments(db, user) -> set[str]:
    if user.role == "admin" or user.department_id is None:
        return set()
    ext = db.scalar(text("SELECT external_department_id FROM departments WHERE id = :d"), {"d": user.department_id})
    return {ext or f"live:{user.department_id}", f"live:{user.department_id}"}


def _visible(hotspots: list[dict], db, user) -> list[dict]:
    if user.role == "admin":
        return hotspots
    mine = _user_departments(db, user)
    return [h for h in hotspots if mine & set(h["departments"])]


def _attach_inspections(db, hotspots: list[dict]) -> None:
    if not hotspots:
        return
    rows = db.execute(text("""
        SELECT DISTINCT ON (hotspot_key) id, hotspot_key, status, proposed_at, reviewed_at
        FROM hotspot_inspections WHERE hotspot_key = ANY(:keys)
        ORDER BY hotspot_key, proposed_at DESC, id DESC
    """), {"keys": [h["key"] for h in hotspots]}).mappings().all()
    latest = {r["hotspot_key"]: dict(r) for r in rows}
    for h in hotspots:
        found = latest.get(h["key"])
        h["inspection"] = ({"id": found["id"], "status": found["status"], "proposed_at": found["proposed_at"],
                            "reviewed_at": found["reviewed_at"]} if found else None)


def _settings(lookback_days: int) -> dict:
    return {"lookback_days": lookback_days, "same_incident_days": SAME_INCIDENT_DAYS,
            "min_return_days": MIN_RETURN_DAYS, "link_days": LINK_DAYS}


@router.get("/hotspots")
def list_hotspots(db: DatabaseSession, user: CurrentUser,
                  as_of: datetime | None = Query(default=None, description="Simulated clock (ISO time)"),
                  lookback_days: int = Query(default=LOOKBACK_DAYS, ge=30, le=1095),
                  include_single: bool = Query(default=False, description="Also show one incident reported many times"),
                  include_unrepaired: bool = Query(default=False, description="Also show repeats with no repair in between"),
                  include_history: bool = True,
                  taluka: str | None = Query(default=None, max_length=100),
                  locality: str | None = Query(default=None, max_length=100)):
    _staff(user)
    now = _as_utc(as_of)
    kinds = ("recurring",) + (("persistent_unrepaired",) if include_unrepaired else ()) + \
            (("single_incident",) if include_single else ())
    found = find_hotspots(load_reports(db, include_history=include_history), as_of=now,
                          lookback_days=lookback_days, include=kinds)
    if taluka:
        found = [h for h in found if h["area"]["taluka"].lower() == taluka.strip().lower()]
    if locality:
        found = [h for h in found if h["area"]["locality"].lower() == locality.strip().lower()]
    found = _visible(found, db, user)
    _attach_inspections(db, found)
    return {"as_of": now, **_settings(lookback_days), "count": len(found), "hotspots": found}


@router.get("/complaints/{complaint_id}/hotspot")
def complaint_hotspot(db: DatabaseSession, user: CurrentUser, complaint_id: int = Path(gt=0),
                      lookback_days: int = Query(default=LOOKBACK_DAYS, ge=30, le=1095),
                      as_of: datetime | None = None, include_history: bool = True):
    _staff(user)
    services.find_complaint(db, complaint_id, user)  # same visibility as the case itself
    now = _as_utc(as_of)
    found = find_hotspots(load_reports(db, include_history=include_history), as_of=now, lookback_days=lookback_days, include=ALL_KINDS)
    ref = f"#{complaint_id}"
    match = next((h for h in found if ref in h["cases"]), None)
    if match:
        _attach_inspections(db, [match])
    return {"complaint_id": complaint_id, "as_of": now, **_settings(lookback_days),
            "classification": match["classification"] if match else "none", "hotspot": match}


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime | None = None
    lookback_days: int = Field(default=LOOKBACK_DAYS, ge=30, le=1095)
    min_confidence: float = Field(default=0.5, ge=0.05, le=0.9)


def _evidence(h: dict) -> list[dict]:
    return [{"number": i["number"], "category": i["category"], "first_reported": i["first_reported"],
             "last_reported": i["last_reported"], "repaired_on": i["repaired_on"], "after_repair": i["after_repair"],
             "follows_incident": i["follows_incident"], "days_after_repair": i["days_after_repair"],
             "cases": [r["ref"] for r in i["reports"]]} for i in h["incidents"]]


def _target_department(db, h: dict) -> int | None:
    for code in h["departments"]:
        if code.startswith("live:"):
            return int(code.split(":", 1)[1])
        found = db.scalar(text("SELECT id FROM departments WHERE external_department_id = :c"), {"c": code})
        if found:
            return found
    return None


def _latest_live_case(h: dict) -> int | None:
    live = [r["complaint_id"] for i in h["incidents"] for r in i["reports"] if r["complaint_id"]]
    return max(live) if live else None


@router.post("/hotspots/scan")
def scan_hotspots(data: ScanRequest, db: DatabaseSession, user: CurrentUser):
    """Propose a preventive inspection for each recurring hotspot. Processing is idempotent:
    the same evidence never produces a second proposal, and an open proposal is refreshed."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    now = _as_utc(data.as_of)
    found = find_hotspots(load_reports(db), as_of=now, lookback_days=data.lookback_days)
    counts = {"recurring": len(found), "proposed": 0, "refreshed": 0, "unchanged": 0, "below_threshold": 0}
    with write_transaction(db):
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('sara_hotspot_scan'))"))
        for h in found:
            if h["confidence"]["score"] < data.min_confidence:
                counts["below_threshold"] += 1
                continue
            evidence = _evidence(h)
            digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
            existing = db.execute(text("""
                SELECT id, status, evidence_hash, confidence, cause FROM hotspot_inspections
                WHERE hotspot_key = :k AND (status = 'proposed' OR evidence_hash = :h)
                ORDER BY (status = 'proposed') DESC LIMIT 1 FOR UPDATE
            """), {"k": h["key"], "h": digest}).mappings().one_or_none()
            values = {"k": h["key"], "taluka": h["area"]["taluka"], "locality": h["area"]["locality"],
                      "codes": [c["code"] for c in h["categories"]], "depts": h["departments"],
                      "dept": _target_department(db, h), "cause": h["hypothesis"]["cause"],
                      "inspection": h["hypothesis"]["inspection"], "conf": h["confidence"]["score"],
                      "level": h["confidence"]["level"], "evidence": json.dumps(evidence), "h": digest,
                      "uncertainty": json.dumps(h["uncertainty"]), "as_of": now}
            if existing is None:
                new_id = db.execute(text("""
                    INSERT INTO hotspot_inspections
                        (hotspot_key, taluka, locality, category_codes, departments, department_id, cause, inspection,
                         confidence, confidence_level, evidence, evidence_hash, uncertainty, as_of)
                    VALUES (:k, :taluka, :locality, :codes, :depts, :dept, :cause, :inspection, :conf, :level,
                            CAST(:evidence AS JSONB), :h, CAST(:uncertainty AS JSONB), :as_of)
                    RETURNING id"""), values).scalar_one()
                counts["proposed"] += 1
                case = _latest_live_case(h)
                if case:
                    record_ai_event(db, case, agent=AGENT, action="preventive_inspection_proposed", model=RULES_MODEL,
                                    confidence=h["confidence"]["score"], reason_code="RECURRING_HOTSPOT",
                                    reasoning=f"{h['explanation']} Possible cause: {h['hypothesis']['cause']}",
                                    details={"inspection_id": new_id, "cases": h["cases"]})
            elif existing["status"] == "proposed" and (
                    existing["evidence_hash"] != digest or float(existing["confidence"]) != h["confidence"]["score"]
                    or existing["cause"] != h["hypothesis"]["cause"]):
                db.execute(text("""
                    UPDATE hotspot_inspections SET category_codes = :codes, departments = :depts,
                        department_id = :dept, cause = :cause, inspection = :inspection, confidence = :conf,
                        confidence_level = :level, evidence = CAST(:evidence AS JSONB), evidence_hash = :h,
                        uncertainty = CAST(:uncertainty AS JSONB), as_of = :as_of, refreshed_at = CURRENT_TIMESTAMP
                    WHERE id = :id"""), {**values, "id": existing["id"]})
                counts["refreshed"] += 1
            else:
                counts["unchanged"] += 1
    return {"as_of": now, **_settings(data.lookback_days), "min_confidence": data.min_confidence, **counts}


INSPECTION_COLUMNS = """i.id, i.hotspot_key, i.taluka, i.locality, i.category_codes, i.departments, i.department_id,
    d.name AS department_name, i.cause, i.inspection, i.confidence, i.confidence_level, i.evidence, i.uncertainty,
    i.status, i.as_of, i.proposed_at, i.refreshed_at, i.reviewed_by, i.reviewed_at, i.review_note"""


def _inspection_out(row) -> dict:
    out = dict(row)
    out["confidence"] = float(out["confidence"])
    return out


@router.get("/hotspots/inspections")
def list_inspections(db: DatabaseSession, user: CurrentUser,
                     status: Literal["proposed", "approved", "rejected"] | None = "proposed",
                     limit: int = Query(default=50, ge=1, le=200)):
    _staff(user)
    mine = sorted(_user_departments(db, user))
    rows = db.execute(text(f"""
        SELECT {INSPECTION_COLUMNS}
        FROM hotspot_inspections i LEFT JOIN departments d ON d.id = i.department_id
        WHERE (CAST(:status AS TEXT) IS NULL OR i.status = :status)
          AND (:admin OR i.department_id = :dept OR i.departments && CAST(:mine AS TEXT[]))
        ORDER BY i.confidence DESC, i.proposed_at DESC LIMIT :limit
    """), {"status": status, "admin": user.role == "admin", "dept": user.department_id, "mine": mine,
           "limit": limit}).mappings().all()
    return [_inspection_out(r) for r in rows]


class InspectionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    note: str = Field(min_length=5, max_length=1000)


@router.post("/hotspots/inspections/{inspection_id}/decision")
def decide_inspection(data: InspectionDecision, db: DatabaseSession, user: CurrentUser,
                      inspection_id: int = Path(gt=0)):
    """The department asked to inspect (or an admin) decides. Approval schedules nothing by
    itself: it queues a note for that department's queue."""
    _staff(user)
    with write_transaction(db):
        row = db.execute(text(f"""
            SELECT {INSPECTION_COLUMNS} FROM hotspot_inspections i
            LEFT JOIN departments d ON d.id = i.department_id
            WHERE i.id = :id FOR UPDATE OF i"""), {"id": inspection_id}).mappings().one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Inspection proposal not found")
        if user.role != "admin" and row["department_id"] != user.department_id:
            raise HTTPException(status_code=403, detail="Only the department asked to inspect, or an admin, decides.")
        if row["status"] != "proposed":
            raise HTTPException(status_code=409, detail="This proposal has already been decided.")
        status = "approved" if data.decision == "approve" else "rejected"
        db.execute(text("""UPDATE hotspot_inspections SET status = :s, reviewed_by = :u, review_note = :n,
                           reviewed_at = CURRENT_TIMESTAMP WHERE id = :id"""),
                   {"s": status, "u": user.id, "n": data.note, "id": inspection_id})
        live_cases = sorted({int(c[1:]) for inc in row["evidence"] for c in inc["cases"] if c.startswith("#")})
        if live_cases:
            latest = live_cases[-1]
            crud.add_audit(db, latest, f"Preventive inspection #{inspection_id} for {row['locality']}, "
                                       f"{row['taluka']} {status}: {data.note}"[:500], services.actor_name(user))
            if status == "approved":
                enqueue_notification(db, latest, audience="department_queue", template="preventive_inspection_approved",
                                     payload={"inspection_id": inspection_id, "taluka": row["taluka"],
                                              "locality": row["locality"], "categories": row["category_codes"],
                                              "department_id": row["department_id"]},
                                     dedupe_key=f"hotspot-inspection-{inspection_id}")
    return {"id": inspection_id, "status": status}



@router.get("/hotspots/map-points")
def map_points(db: DatabaseSession, user: CurrentUser, include_history: bool = True,
               lookback_days: int = Query(default=365, ge=1, le=3650)):
    """Every complaint, counted per place, for the admin impact map heat layer.

    Counts only: no names, contacts or complaint text. Restricted and sensitive cases
    add to the counts but never to the category labels.
    """
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    places: dict[tuple[str, str], dict] = {}

    def add(taluka, locality, status, category, private, source):
        taluka = (taluka or "").strip() or "Unknown"
        locality = (locality or "").strip() or taluka
        key = (taluka.casefold(), locality.casefold())
        p = places.setdefault(key, {"taluka": taluka, "locality": locality, "total": 0, "open": 0,
                                    "live": 0, "history": 0, "categories": {}})
        p["total"] += 1
        p[source] += 1
        if status not in ("Resolved", "Closed", "resolved", "closed"):
            p["open"] += 1
        if category and not private:
            p["categories"][category] = p["categories"].get(category, 0) + 1

    for r in db.execute(text("""
        SELECT c.taluka, c.locality, c.status, cat.name AS category,
               (c.restricted OR coalesce(p.sensitive, false) OR coalesce(p.identity_hiding, false)) AS private
        FROM complaints c
        LEFT JOIN categories cat ON cat.id = c.category_id
        LEFT JOIN category_policy p ON p.category_id = c.category_id
        WHERE c.created_at >= now() - make_interval(days => :days)"""), {"days": lookback_days}).mappings():
        add(r["taluka"], r["locality"], r["status"], r["category"], r["private"], "live")
    if include_history:
        for r in db.execute(text("""
            SELECT broad_location_taluka AS taluka, broad_location_locality AS locality, status,
                   category, (sensitive OR identity_hiding) AS private
            FROM demo_grievances""")).mappings():
            add(r["taluka"], r["locality"], r["status"], r["category"], r["private"], "history")
    out = []
    for p in places.values():
        top = sorted(p["categories"].items(), key=lambda kv: -kv[1])[:3]
        out.append({**p, "categories": [{"name": n, "count": c} for n, c in top]})
    out.sort(key=lambda p: -p["total"])
    return {"places": out, "total": sum(p["total"] for p in out), "include_history": include_history}
