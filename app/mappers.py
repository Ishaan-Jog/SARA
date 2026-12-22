from models import Complaint
from schemas import Location, ComplaintResponse

def to_complaint_response(complaint: Complaint) -> ComplaintResponse:
    return ComplaintResponse(
        complaint_id = complaint.id,
        title = complaint.title,
        description = complaint.description,
        department = complaint.department,
        location = Location(
            locality = complaint.locality,
            taluka = complaint.taluka,
            pincode = complaint.pincode
        ),
        urgency = complaint.urgency,
        status = complaint.status,
        created_at = complaint.created_at
    )