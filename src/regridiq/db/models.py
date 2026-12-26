"""The database tables: saved plans, and what the engineer decided about each."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base class for the tables."""


class PlanRecord(Base):
    """A restoration plan, exactly as it was shown to the engineer."""

    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    method: Mapped[str] = mapped_column(String(20))
    outage_min: Mapped[float]
    ambient_c: Mapped[float]
    safe_plan_found: Mapped[bool]
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)

    decisions: Mapped[list[DecisionRecord]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="DecisionRecord.id"
    )


class DecisionRecord(Base):
    """The engineer approved, changed or rejected a plan."""

    __tablename__ = "decisions"
    __table_args__ = (
        CheckConstraint("action IN ('approve', 'change', 'reject')", name="decision_action"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    action: Mapped[str] = mapped_column(String(10))
    engineer: Mapped[str] = mapped_column(String(80))
    note: Mapped[str] = mapped_column(Text, default="")
    changed_plan: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    plan: Mapped[PlanRecord] = relationship(back_populates="decisions")
