from app.models import Complaint
from app.schemas import ComplaintResponse, Location

def to_complaint_response(complaint: Complaint) -> ComplaintResponse:
    return ComplaintResponse(
        id=complaint.id,
        title=complaint.title,
        description=complaint.description,

        category_code=(
            complaint.category.code
            if complaint.category is not None
            else None
        ),

        department=complaint.department.name,

        location=Location(
            locality=complaint.locality,
            taluka=complaint.taluka,
            pincode=complaint.pincode
        ),

        urgency=complaint.urgency,
        status=complaint.status,
        created_at=complaint.created_at,
        sla_deadline=complaint.sla_deadline,
        resolved_at=complaint.resolved_at,
        escalated_at=complaint.escalated_at,
        resolution_note=complaint.resolution_note
    )
