from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    SQLAlchemyError
)
from app.database import DatabaseSession
from app.services import ServiceError
from app.routers import complaints, auth, catalog, intake, assistant, duplicates, sla, orchestration
from dotenv import load_dotenv
import os

load_dotenv()
VERSION = os.environ["VERSION"]

app = FastAPI(
    title="SARA",
    description="Role-based Grievance Management API",
    version=VERSION
)

app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(complaints.router)
app.include_router(intake.router)
app.include_router(assistant.router)
app.include_router(duplicates.router)
app.include_router(sla.router)
app.include_router(orchestration.router)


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
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal database error"
        }
    )
