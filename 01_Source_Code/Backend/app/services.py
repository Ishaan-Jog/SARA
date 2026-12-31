from datetime import datetime, timezone, timedelta
import secrets
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.authorization import authorize, protected
from app.ai.guard import event, inspect_input, restricts, scan
from app import crud
from app.database import write_transaction
from app.models import User, Complaint, Department
from app.policy_updates import active_routing
from app.mappers import to_complaint_response
from app import policy
from app.ai.vector_store import calculate_source_hash, prepare_complaint_text
from app.orchestration import actions, jobs
from app.schemas import (
    CitizenContact, ComplaintResponse,
    ComplaintCreate,
    ComplaintStatus,
    StatusUpdate,
    AuditLogResponse
)

class ServiceError(Exception):

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


OFFICER_TRANSITIONS = {
    "Pending": {"Assigned"},
    "Assigned": {"In Progress"},
    "In Progress": {"Resolved"},
    "Resolved": set(),
    "Reopened": {"In Progress"},
    "Closed": set()
}


def actor_name(user: User) -> str:
    return f"{user.role.upper()}:{user.id}"


def public_actor(actor: str) -> str:
    """Preserve internal audit attribution without exposing citizen IDs in staff feeds."""
    return "CITIZEN" if actor.upper().startswith("CITIZEN:") else actor


def serialize(db, complaint, user):
    hidden = user.role != "citizen" and (
        complaint.restricted or protected(db, complaint.category_id)
        or restricts(" ".join((complaint.title, complaint.description or "", complaint.locality,
                               complaint.taluka, complaint.resolution_note or "")))
    )
    return to_complaint_response(complaint, hidden=hidden)


def attach_admin_contacts(db: Session, user: User, responses: list[ComplaintResponse]):
    """Enrich only the staff HTTP views, never agent results or workflow payloads."""
    if user.role != "admin" or not responses:
        return
    # Read current profile values in one query. Both the stored decision and
    # active identity protections take precedence over the admin display.
    by_id = {item.id: item for item in responses}
    rows = db.execute(text("""
        SELECT c.id AS complaint_id, u.id, u.name, u.phone
        FROM complaints c JOIN users u ON u.id = c.citizen_id
        LEFT JOIN complaint_policy_decisions d ON d.complaint_id = c.id
        WHERE c.id = ANY(:ids) AND u.role = 'citizen'
          AND NOT c.restricted AND NOT coalesce(d.mask_identity, false)
          AND NOT EXISTS (
              SELECT 1 FROM category_policy p WHERE p.category_id = c.category_id
              AND p.mapped AND (p.identity_hiding OR p.sensitive)
          )
    """), {"ids": list(by_id)})
    for row in rows:
        by_id[row.complaint_id].citizen = CitizenContact(id=row.id, name=row.name, phone=row.phone)


def list_complaints(
    db: Session,
    user: User,
    status: ComplaintStatus | None,
    skip: int,
    limit: int
):
    complaints = crud.get_complaints(
        db=db,
        user=user,
        status=status.value if status else None,
        skip=skip,
        limit=limit
    )

    return [
        serialize(db, c, user)
        for c in complaints
    ]


def find_complaint(
    db: Session,
    complaint_id: int,
    user: User,
    lock: bool = False
):
    complaint = crud.get_complaint(
        db, complaint_id, user, lock
    )

    if complaint is None:
        event(db, "RESOURCE_UNAVAILABLE", actor=user.id, action="complaint_access")
        raise ServiceError(
            404,
            "Complaint not found"
        )

    return complaint


def get_complaint(
    db: Session,
    complaint_id: int,
    user: User
):
    complaint = find_complaint(
        db, complaint_id, user
    )

    return serialize(db, complaint, user)


def register_complaint(
    db: Session,
    data: ComplaintCreate,
    user: User,
    *, report_id=None
):
    with write_transaction(db):
        return register_in_transaction(db, data, user, report_id=report_id)


def _next_registration_number(db: Session, year: int) -> str:
    """Atomically allocate the next year-scoped sequential registration number."""
    seq = db.execute(
        text("""
            INSERT INTO registration_counters (year, last_number)
            VALUES (:year, 1)
            ON CONFLICT (year)
            DO UPDATE SET last_number = registration_counters.last_number + 1
            RETURNING last_number
        """),
        {"year": year},
    ).scalar_one()
    return f"SARA-{year}-{seq:06d}"


def register_in_transaction(
    db: Session, data: ComplaintCreate, user: User, *, report_id=None
):
    """Caller owns commit so draft locks survive until the idempotency key is linked."""
    authorize(db, user, "register")
    review = False
    if report_id is not None:
        report = db.execute(text("""
            SELECT complaint_id, requires_review, created_at FROM intake_reports
            WHERE id=:id AND citizen_id=:actor FOR UPDATE
        """), {"id": report_id, "actor": user.id}).mappings().one_or_none()
        if not report:
            event(db, "RESOURCE_UNAVAILABLE", actor=user.id, action="confirm")
            raise ServiceError(404, "Preview unavailable")
        if report["complaint_id"]:
            return get_complaint(db, report["complaint_id"], user)
        if datetime.now(timezone.utc) - report["created_at"] > timedelta(hours=24):
            raise ServiceError(409, "Preview expired. Please review again.")
        review = report["requires_review"]
    report_text = " ".join([
        data.title, data.description, data.location.locality, data.location.taluka
    ])
    assessment = inspect_input(db, user.id, report_text, "register")
    category = crud.get_category_by_code(
        db, data.category_code
    )

    if category is None:
        raise ServiceError(
            422,
            "Invalid complaint category"
        )

    now = datetime.now(timezone.utc)
    # Extension 01: the ACTIVE policy version decides department, deadline and the
    # extra questions for new complaints, without a restart.
    routing = active_routing(db, category.external_category_id, data.location.taluka)
    department = (db.get(Department, routing["department_id"]) if routing else None) or category.department
    sla = timedelta(days=routing["sla_days"]) if routing else timedelta(hours=category.sla_hours)

    # Only sensitive/identity-hidden categories and risky report text are restricted.
    # A preview requiring review belongs in HUMAN_REVIEW, not the restricted queue.
    restricted = protected(db, category.id, lock=True) or restricts(report_text)
    if restricted:
        event(db, "RESTRICTED_REPORT", actor=user.id, action="register",
              decision="REQUIRE_HUMAN_REVIEW")
    ai_meta = {}
    if data.ai_formatted_description and data.ai_formatted_description.strip() != data.description.strip():
        ai_meta["ai_formatted_description"] = data.ai_formatted_description.strip()

    complaint = Complaint(
        registration_number=_next_registration_number(db, now.year),
        restricted=restricted,
        title=data.title,
        description=data.description,
        ai_metadata=ai_meta,

        citizen_id=user.id,

        category=category,
        department=department,

        locality=data.location.locality,
        taluka=data.location.taluka,
        pincode=data.location.pincode,

        urgency=data.urgency,
        status="Pending" if restricted else "Assigned",
        created_at=now,

        sla_deadline=now + sla,
        policy_version=routing["version"] if routing else None,
        missing_fields=routing["required_fields"] if routing else [],
    )

    crud.add_complaint(db, complaint)
    if report_id is not None:
        db.execute(text("UPDATE intake_reports SET complaint_id=:cid WHERE id=:id"),
                   {"id": report_id, "cid": complaint.id})

    crud.add_audit(
        db,
        complaint.id,
        "Complaint registered",
        actor_name(user)
    )

    crud.add_audit(
        db,
        complaint.id,
        "Restricted review" if restricted else f"Automatically assigned to {department.name}",
        "SYSTEM"
    )

    # Deterministic policy decision + durable analysis job, in the same
    # transaction: a saved complaint always has both. An Extension 02
    # restriction counts as a sensitivity signal, so restricted reports
    # never reach external AI.
    decision = policy.decide_for_complaint(
        db,
        complaint,
        confidence=data.intake_confidence,
        model_sensitive_hint=data.intake_sensitive_hint or restricted or assessment.requires_review
    )

    if routing:
        crud.add_audit(
            db, complaint.id,
            f"Policy {routing['version']}: {'local rule for ' + complaint.taluka if routing['local_rule'] else 'category rule'}, "
            f"{routing['sla_days']} days" + (f", needs {', '.join(routing['required_fields'])}" if routing["required_fields"] else ""),
            "SYSTEM:policy",
        )
    review_reason = None
    if routing and routing["require_review"]:
        review_reason = "LOCAL_RULE_REQUIRE_REVIEW"
    elif review:
        review_reason = "INTAKE_REQUIRES_REVIEW"
    if review_reason and decision.queue == "ROUTINE":
        rule_text = (
            "Active local rule requires human review for this category and taluka."
            if review_reason == "LOCAL_RULE_REQUIRE_REVIEW"
            else policy.RULES[review_reason]
        )
        decision = policy.PolicyDecision(
            queue="HUMAN_REVIEW",
            reason_code=review_reason,
            rule_text=rule_text,
            mask_identity=False,
            external_ai_allowed=False,
            ai_may_propose_resolution=False,
            policy_version=routing["version"] if routing else policy.POLICY_VERSION,
        )
        policy.save_decision(db, complaint.id, decision, category.external_category_id)

    crud.add_audit(
        db,
        complaint.id,
        f"Policy: {decision.queue} ({decision.reason_code})",
        "SYSTEM:policy"
    )

    jobs.enqueue_run(
        db,
        complaint.id,
        calculate_source_hash(
            prepare_complaint_text(complaint.title, complaint.description)
        )
    )

    response = serialize(db, complaint, user)

    return response


def require_evidence_cleared(db: Session, complaint_id: int):
    """Extension 04: repair evidence that is waiting for, or failed, human review
    blocks resolution. No evidence at all keeps the earlier behaviour."""
    latest = db.execute(text(
        "SELECT status FROM evidence_reviews WHERE complaint_id = :id ORDER BY created_at DESC, id DESC LIMIT 1"
    ), {"id": complaint_id}).scalar()
    if latest == "pending":
        raise ServiceError(409, "Repair evidence is waiting for human review.")
    if latest == "rejected":
        raise ServiceError(409, "Repair evidence was rejected. Upload new photos and check them again.")


def change_status(
    db: Session,
    complaint_id: int,
    data: StatusUpdate,
    user: User
):
    authorize(db, user, "status")

    with write_transaction(db):

        complaint = find_complaint(
            db, complaint_id, user, lock=True
        )

        current = protected(db, complaint.category_id, lock=True)
        authorize(db, user, "status", restricted=current or complaint.restricted)
        if data.resolution_note:
            inspect_input(db, user.id, data.resolution_note, "resolution")  # logged
            if restricts(data.resolution_note):
                complaint.restricted = True
        previous = complaint.status
        target = data.status.value
        from app.tasks import has_incomplete_required_tasks

        if target in ("Resolved", "Closed") and has_incomplete_required_tasks(db, complaint.id):
            raise ServiceError(
                409,
                "Cannot resolve or close complaint while required department tasks are still incomplete.",
            )

        allowed = OFFICER_TRANSITIONS.get(
            previous, set()
        )

        if target not in allowed:
            event(db, "INVALID_TRANSITION", actor=user.id, complaint=complaint.id, action="status")
            raise ServiceError(
                409,
                f"Invalid transition: {previous} -> {target}"
            )

        if target == "Resolved":
            require_evidence_cleared(db, complaint.id)

        complaint.status = target

        if target == "Resolved":
            complaint.resolved_at = datetime.now(timezone.utc)
            complaint.resolution_note = data.resolution_note

        crud.add_audit(
            db,
            complaint.id,
            f"Status: {previous} -> {target}",
            actor_name(user)
        )

        db.flush()
        response = serialize(db, complaint, user)

    return response


def reopen_complaint(
    db: Session,
    complaint_id: int,
    user: User
):
    authorize(db, user, "reopen")

    with write_transaction(db):

        complaint = find_complaint(
            db, complaint_id, user, lock=True
        )

        if complaint.status != "Resolved":
            raise ServiceError(
                409,
                "Only resolved complaints can be reopened"
            )

        if protected(db, complaint.category_id, lock=True):
            complaint.restricted = True
        complaint.status = "Reopened"
        complaint.resolved_at = None
        complaint.escalated_at = None

        from app import escalations
        from sqlalchemy import text as sa_text

        reopen_row = db.execute(
            sa_text(
                "UPDATE complaints SET reopen_count = reopen_count + 1 "
                "WHERE id = :cid RETURNING reopen_count"
            ),
            {"cid": complaint.id},
        ).first()
        reopen_num = reopen_row[0] if reopen_row else 1

        escalations.apply_escalation(
            db,
            complaint,
            trigger_type="dispute",
            trigger_key=f"dispute:{complaint.id}:{reopen_num}",
            reason="Citizen disputed the resolution",
            actor=actor_name(user),
        )

        crud.add_audit(
            db,
            complaint.id,
            "Resolution disputed; complaint reopened",
            actor_name(user)
        )

        notify_department(db, complaint, "work_order.reopened", "Citizen disputed the resolution")
        answer_followups(db, complaint.id, "confirm_resolution")

        db.flush()
        response = serialize(db, complaint, user)

    return response


def confirm_resolution(
    db: Session,
    complaint_id: int,
    user: User
):
    """Citizen confirms a resolution. Closure always needs this human step."""
    authorize(db, user, "confirm")

    with write_transaction(db):

        complaint = find_complaint(
            db, complaint_id, user, lock=True
        )

        if complaint.status != "Resolved":
            raise ServiceError(
                409,
                "Only resolved complaints can be confirmed"
            )

        complaint.status = "Closed"

        crud.add_audit(
            db,
            complaint.id,
            "Resolution confirmed by citizen; complaint closed",
            actor_name(user)
        )

        notify_department(db, complaint, "work_order.closed", "Citizen confirmed the resolution")
        answer_followups(db, complaint.id, "confirm_resolution")

        db.flush()
        response = serialize(db, complaint, user)

    return response


def answer_followups(db: Session, complaint_id: int, reason: str) -> int:
    """Extension 05: a real reply from the citizen (confirming or disputing a resolution)
    answers the matching follow-up. Silence never does."""
    return db.execute(text("""
        UPDATE citizen_followups SET status = 'answered', updated_at = CURRENT_TIMESTAMP
        WHERE complaint_id = :c AND reason = :r AND status IN ('waiting', 'reminded', 'escalated_human')
    """), {"c": complaint_id, "r": reason}).rowcount or 0


def notify_department(db: Session, complaint: Complaint, event: str, reason: str):
    """Queue a mock work-order webhook and a department-queue notification."""
    rules = (
        policy.load_category_rules(db, complaint.category_id)
        if complaint.category_id else None
    )
    stamp = datetime.now(timezone.utc).isoformat()

    actions.enqueue_webhook(
        db,
        complaint.id,
        mock_webhook_id=actions.department_webhook_id(
            db, complaint.department_id,
            rules.external_department_id if rules else None
        ),
        event=event,
        payload={"complaint_id": complaint.id, "reason": reason},
        dedupe_key=f"{event}:{complaint.id}:{stamp}"
    )

    actions.enqueue_notification(
        db,
        complaint.id,
        audience="department_queue",
        template=event,
        payload={"complaint_id": complaint.id, "reason": reason},
        dedupe_key=f"notify:{event}:{complaint.id}:{stamp}"
    )


def escalate_overdue(
    db: Session,
    user: User
):
    authorize(db, user, "escalate")

    with write_transaction(db):

        now = datetime.now(timezone.utc)

        overdue = crud.get_overdue_complaints(
            db, now
        )

        escalated_ids = []

        for complaint in overdue:
            if protected(db, complaint.category_id, lock=True):
                complaint.restricted = True
            complaint.escalated_at = now
            escalated_ids.append(complaint.id)

            crud.add_audit(
                db,
                complaint.id,
                "Escalated: SLA deadline exceeded",
                f"SYSTEM:{user.id}"
            )

    return {
        "escalated_count": len(escalated_ids),
        "complaint_ids": escalated_ids
    }


def get_audit_history(
    db: Session,
    complaint_id: int,
    user: User
):
    authorize(db, user, "status")

    find_complaint(db, complaint_id, user)

    logs = crud.get_audit_logs(
        db, complaint_id
    )

    result = [AuditLogResponse.model_validate(log) for log in logs]
    for item in result:
        item.actor = public_actor(item.actor)
    return result
