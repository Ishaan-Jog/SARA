from fastapi import FastAPI, Request, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from app.ai.guard import event
from app.routers.security import router as security_router
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    SQLAlchemyError
)
from app.database import DatabaseSession
from app.services import ServiceError
from app.routers import (
    complaints,
    auth,
    catalog,
    intake,
    assistant,
    duplicates,
    sla,
    orchestration,
    policy,
    drafts,
    evidence,
    hotspots,
    public_status,
)
from dotenv import load_dotenv
import os

from app.tasks import has_incomplete_required_tasks
from app.routers import tasks as tasks_router
from app.routers import escalations

import logging

logger = logging.getLogger(__name__)

load_dotenv()
VERSION = os.environ["VERSION"]

def audit_context(request: Request, db: DatabaseSession):
    request.state.audit_db = db


app = FastAPI(
    dependencies=[Depends(audit_context)],
    title="SARA",
    description="Role-based Grievance Management API",
    version=VERSION
)

# Browsers may call the API only from these origins (the frontend dev servers).
# Auth uses a bearer token, not cookies, so credentials stay off.
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip() and origin.strip() != "*"
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"]
)

app.include_router(security_router)
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(complaints.router)
app.include_router(intake.router)
app.include_router(assistant.router)
app.include_router(duplicates.router)
app.include_router(sla.router)
app.include_router(orchestration.router)
app.include_router(policy.router)
app.include_router(tasks_router.router)
app.include_router(escalations.router)
app.include_router(drafts.router)
app.include_router(evidence.router)
app.include_router(hotspots.router)
app.include_router(public_status.router)

@app.get("/")
def home():
    return {
        "message": "Welcome to SARA!"
    }


@app.get("/health")
def health(db: DatabaseSession):
    db.execute(text("SELECT 1"))

    return {
        "status": "running",
        "database": "connected",
        "version": VERSION
    }


@app.exception_handler(ServiceError)
async def service_error_handler(
    request: Request,
    exc: ServiceError
):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail}
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(
    request: Request,
    exc: IntegrityError
):
    return JSONResponse(
        status_code=409,
        content={
            "detail": "Duplicate record or constraint violation"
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
    logger.exception(
        "Database error on %s %s",
        request.method,
        request.url.path,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal database error"
        }
    )

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Default validation errors can echo passwords, injected keys and entire bodies.
    db = getattr(request.state, "audit_db", None)
    if db is not None and request.method in {"POST", "PATCH", "PUT"}:
        await run_in_threadpool(event, db, "INVALID_REQUEST", actor=getattr(request.state, "actor", None))
    return JSONResponse(status_code=422, content={"detail": "Check the submitted fields."})


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
