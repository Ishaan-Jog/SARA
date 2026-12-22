from fastapi import FastAPI, HTTPException
from .schemas import ComplaintResponse, ComplaintStatus, ComplaintUpdate, Department, ComplaintCreate
from datetime import datetime

complaints: list[ComplaintResponse] = []
app = FastAPI()

@app.get("/")
async def read_root():
    return {"message": "Welcome to MiniSARA!"}

@app.get("/health")
async def read_health():
    return {
        "status": "running",
        "version": "1.0.0"
    }

@app.get("/stats")
async def read_stats():
    total_complaints = len(complaints)
    pending_complaints = len([c for c in complaints if c["status"].lower() == "pending"])
    resolved_complaints = len([c for c in complaints if c["status"].lower() == "resolved"])

    return {
        "total_complaints": total_complaints,
        "pending_complaints": pending_complaints,
        "resolved_complaints": resolved_complaints
    }

@app.get("/search")
async def search_complaints(keyword: str):
    return [
        c for c in complaints
        if keyword.lower() in c["title"].lower()
    ]

@app.get("/about")
async def about():
    return {
        "name": "MiniSARA",
        "version": "1.0.0",
        "author": "Ishaan Jog"
    }

@app.get("/departments")
async def read_departments():
    return ["Electrical", "Road", "Water", "Sanitation", "Other"]

@app.get("/complaints", response_model=list[ComplaintResponse])
async def get_complaints(
        status: ComplaintStatus | None = None,
        department: Department | None = None
):
    result = complaints

    if status is not None:
        result = [
            c for c in result
            if c.status == status
        ]

    if department is not None:
        result = [
            c for c in result
            if c.department == department
        ]

    return result

@app.get("/complaints/{complaint_id}", response_model=ComplaintResponse)
async def read_complaint(complaint_id: int):
    for c in complaints:
        if c.complaint_id == complaint_id:
            return c
    raise HTTPException(
        status_code = 404,
        detail = f"Complaint with id {complaint_id} not found"
    )

@app.get("/departments/{dept_id}/complaints")
async def read_department_complaints(dept_id: int, status: str = "Pending"):
    return {
        "dept_id": dept_id,
        "status": status
    }

@app.post("/complaints", response_model=ComplaintResponse, status_code=201)
async def create_complaint(complaint: ComplaintCreate):
    comp_id = max((c.complaint_id for c in complaints), default = 0) + 1
    for i in range(comp_id):
        if i not in [c.complaint_id for c in complaints]:
            comp_id = i
            break

    new_complaint = ComplaintResponse(
        complaint_id=comp_id,
        **complaint.model_dump(),
        status = ComplaintStatus.PENDING,
        created_at = datetime.now()
    )

    complaints.append(new_complaint)
    return new_complaint

@app.patch("/complaints/{complaint_id}", response_model=ComplaintResponse)
async def update_complaint(complaint_id: int, update: ComplaintUpdate):
    for index, c in enumerate(complaints):
        if c.complaint_id == complaint_id:
            updated_data = update.model_dump(exclude_unset=True)
            merged_data = {
                **c.model_dump(),
                **updated_data
            }
            updated_complaint = ComplaintResponse.model_validate(merged_data)
            complaints[index] = updated_complaint
            return updated_complaint

    raise HTTPException(404, "Complaint not found")
