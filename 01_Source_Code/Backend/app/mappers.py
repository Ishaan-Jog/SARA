from app.ai.guard import plain
from app.models import Complaint
from app.schemas import ComplaintResponse, Location

def to_complaint_response(complaint: Complaint, *, hidden=False) -> ComplaintResponse:
    return ComplaintResponse(
        id=complaint.id,
        registration_number=complaint.registration_number,
        title="Protected report" if hidden else plain(complaint.title),
        # The citizen's words exactly as typed (React escapes them on screen). Masking
        # is for AI inputs and public views, not for the owner or the officer.
        description="Restricted content" if hidden else complaint.description,

        category_code=(
            complaint.category.code
            if complaint.category is not None
            else None
        ),

        department=complaint.department.name,

        location=Location(
            locality="Private" if hidden else plain(complaint.locality),
            taluka="Private" if hidden else plain(complaint.taluka),
            pincode=None if hidden else complaint.pincode
        ),

        urgency=complaint.urgency,
        status=complaint.status,
        created_at=complaint.created_at,
        sla_deadline=complaint.sla_deadline,
        resolved_at=complaint.resolved_at,
        escalated_at=complaint.escalated_at,
        resolution_note=None if hidden else plain(complaint.resolution_note),
        policy_version=complaint.policy_version,
        missing_fields=list(complaint.missing_fields or []),
        answers={} if hidden else dict(complaint.answers_json or {}),
        ai_formatted_description=None if hidden else (complaint.ai_metadata or {}).get("ai_formatted_description"),
    )
