from __future__ import annotations
from datetime import datetime
from sqlalchemy import (
    Integer, String, Text, DateTime,
    Boolean, ForeignKey, Identity,
    func, text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base

class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
    )
    name: Mapped[str] = mapped_column(
        String(100), unique=True
    )
    sla_hours: Mapped[int] = mapped_column(Integer)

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

    department: Mapped[Department] = relationship()


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(
        Integer, Identity(always=True), primary_key=True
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

    department: Mapped[Department] = relationship(
        back_populates="complaints"
    )

    category: Mapped[Category | None] = relationship()

    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="complaint",
        passive_deletes="all"
    )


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
