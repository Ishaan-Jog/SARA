from typing import Annotated
from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    Query,
    Path,
    Request
)
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    SQLAlchemyError
)
import crud
from database import get_db
from mappers import to_complaint_response
from schemas import (
    ComplaintCreate,
    ComplaintUpdate,
    ComplaintResponse,
    ComplaintStatus,
    DepartmentResponse,
    AuditLogResponse
)
from dotenv import load_dotenv
import os

load_dotenv()
VERSION = os.environ["VERSION"]

app = FastAPI(
    title="MiniSARA",
    description="Persistent Grievance Management API",
    version=VERSION
)

DatabaseSession = Annotated[Session, Depends(get_db)]

ComplaintID = Annotated[int, Path(gt=0)]


@app.get("/")
def home():
    return {"message": "Welcome to MiniSARA"}


@app.get("/health")
def health(db: DatabaseSession):
    db.execute(text("SELECT 1"))

    return {
        "status": "running",
        "database": "connected",
        "version": VERSION
    }


@app.get(
    "/departments",
    response_model=list[DepartmentResponse]
)
def get_departments(db: DatabaseSession):
    departments = crud.get_departments(db)

    return [
        DepartmentResponse.model_validate(d)
        for d in departments
    ]


@app.get(
    "/complaints",
    response_model=list[ComplaintResponse]
)
def get_complaints(
    db: DatabaseSession,
    status: ComplaintStatus | None = None,
    department: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100)
):
    complaints = crud.get_complaints(
        db=db,
        status=status,
        department=department,
        skip=skip,
        limit=limit
    )

    return [
        to_complaint_response(c)
        for c in complaints
    ]


@app.get(
    "/complaints/{complaint_id}",
    response_model=ComplaintResponse
)
def get_complaint(
    complaint_id: ComplaintID,
    db: DatabaseSession
):
    complaint = crud.get_complaint_by_id(
        db, complaint_id
    )

    if complaint is None:
        raise HTTPException(
            status_code=404,
            detail="Complaint not found"
        )

    return to_complaint_response(complaint)


@app.post(
    "/complaints",
    response_model=ComplaintResponse,
    status_code=201
)
def create_complaint(
    data: ComplaintCreate,
    db: DatabaseSession
):
    try:
        with db.begin():
            complaint = crud.create_complaint(
                db, data
            )

            response = to_complaint_response(
                complaint
            )

    except crud.DepartmentNotFound as e:
        raise HTTPException(
            status_code=422,
            detail=str(e)
        ) from e

    return response


@app.patch(
    "/complaints/{complaint_id}",
    response_model=ComplaintResponse
)
def update_complaint(
    complaint_id: ComplaintID,
    data: ComplaintUpdate,
    db: DatabaseSession
):
    try:
        with db.begin():
            complaint = crud.update_complaint(
                db, complaint_id, data
            )

            response = to_complaint_response(
                complaint
            )

    except crud.ComplaintNotFound as e:
        raise HTTPException(
            status_code=404,
            detail=str(e)
        ) from e

    return response


@app.get(
    "/complaints/{complaint_id}/audit-logs",
    response_model=list[AuditLogResponse]
)
def get_audit_logs(
    complaint_id: ComplaintID,
    db: DatabaseSession
):
    complaint = crud.get_complaint(
        db, complaint_id
    )

    if complaint is None:
        raise HTTPException(
            status_code=404,
            detail="Complaint not found"
        )

    logs = crud.get_audit_logs(
        db, complaint_id
    )

    return [
        AuditLogResponse.model_validate(log)
        for log in logs
    ]


@app.exception_handler(IntegrityError)
async def integrity_error_handler(
    request: Request,
    exc: IntegrityError
):
    return JSONResponse(
        status_code=409,
        content={
            "detail": "Database constraint violation"
        }
    )


@app.exception_handler(OperationalError)
async def operational_error_handler(
    request: Request,
    exc: OperationalError
):
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database temporarily unavailable"
        }
    )


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(
    request: Request,
    exc: SQLAlchemyError
):
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An internal database error occurred"
        }
    )
