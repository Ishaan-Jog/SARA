from __future__ import annotations
from datetime import datetime
from sqlalchemy import (
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    Identity,
    func,
    text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base

class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(
        Integer,
        Identity(always=True),
        primary_key=True
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True
    )

    sla_hours: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    complaints: Mapped[list[Complaint]] = relationship(
        back_populates="department",
        passive_deletes="all"
    )


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(
        Integer,
        Identity(always=True),
        primary_key=True
    )

    title: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id"),
        nullable=False
    )

    locality: Mapped[str] = mapped_column(String(100))
    taluka: Mapped[str] = mapped_column(String(100))

    pincode: Mapped[str | None] = mapped_column(
        String(6),
        nullable=True
    )

    urgency: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("3")
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default=text("'Pending'")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    department: Mapped[Department] = relationship(
        back_populates="complaints"
    )

    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="complaint",
        passive_deletes="all"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(
        Integer,
        Identity(always=True),
        primary_key=True
    )

    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"),
        nullable=False
    )

    action: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    actor: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    complaint: Mapped[Complaint] = relationship(
        back_populates="audit_logs"
    )
