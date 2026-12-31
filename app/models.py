from __future__ import annotations
from datetime import datetime

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    Integer,
    Integer, String, Text, DateTime,
    Boolean, ForeignKey, Identity,
    func, text, CheckConstraint, CHAR
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
    )
    name: Mapped[str] = mapped_column(
        String(100), unique=True
    )
    sla_hours: Mapped[int] = mapped_column(Integer)

    external_department_id: Mapped[str | None] = mapped_column(
        Text, unique=True
    )

    complaints: Mapped[list[Complaint]] = relationship(
        back_populates="department",
        passive_deletes="all"
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
    )

    username: Mapped[str] = mapped_column(
        String(100), unique=True
    )

    name: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(16))
    email: Mapped[str | None] = mapped_column(String(254))
    preferred_language: Mapped[str] = mapped_column(String(2), server_default=text("'en'"))

    password_hash: Mapped[str] = mapped_column(Text)

    role: Mapped[str] = mapped_column(
        String(20),
        server_default=text("'citizen'")
    )

    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id")
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("true")
    )

    restricted_clearance: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("false")
    )


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
    )

    code: Mapped[str] = mapped_column(
        String(50), unique=True
    )

    name: Mapped[str] = mapped_column(String(100))

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id")
    )

    sla_hours: Mapped[int] = mapped_column(Integer)

    external_category_id: Mapped[str | None] = mapped_column(Text)

    department: Mapped[Department] = relationship()


class Complaint(Base):
    restricted: Mapped[bool] = mapped_column(default=False)
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
    )

    registration_number: Mapped[str] = mapped_column(
        Text, unique=True, nullable=False, index=True
    )

    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id")
    )

    citizen_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id")
    )

    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id")
    )

    locality: Mapped[str] = mapped_column(String(100))
    taluka: Mapped[str] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(6))

    urgency: Mapped[int] = mapped_column(
        Integer, server_default=text("3")
    )

    status: Mapped[str] = mapped_column(
        String(30),
        server_default=text("'Pending'")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    sla_deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    resolution_note: Mapped[str | None] = mapped_column(Text)

    policy_version: Mapped[str | None] = mapped_column(Text)
    answers_json: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    missing_fields: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    invalid_fields: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    ai_metadata: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    department: Mapped[Department] = relationship(
        back_populates="complaints"
    )

    category: Mapped[Category | None] = relationship()

    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="complaint",
        passive_deletes="all"
    )


class RegistrationCounter(Base):
    __tablename__ = "registration_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
    )

    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id")
    )

    action: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(100))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    complaint: Mapped[Complaint] = relationship(
        back_populates="audit_logs"
    )


class ComplaintEmbedding(Base):
    __tablename__ = "complaint_embeddings"

    __table_args__ = (
        CheckConstraint(
            "embedding_model = 'text-embedding-3-small'",
            name="ck_embedding_model"
        ),
        CheckConstraint(
            "vector_norm(embedding) > 0",
            name="ck_embedding_nonzero"
        ),
    )

    complaint_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "complaints.id",
            ondelete="CASCADE",
            name="fk_embedding_complaint"
        ),
        primary_key=True
    )

    embedding: Mapped[list[float]] = mapped_column(
        VECTOR(1536),
        nullable=False
    )

    embedding_model: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    source_hash: Mapped[str] = mapped_column(
        CHAR(64),
        nullable=False
    )

    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
