"""Save plans and decisions, and read the history back."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from regridiq.db.models import DecisionRecord, PlanRecord
from regridiq.domain import DecisionAction, Plan


class HistoryEntry(BaseModel):
    """One saved plan and the latest decision about it."""

    model_config = ConfigDict(frozen=True)

    plan_id: int
    created_at: datetime
    method: str
    outage_min: float
    ambient_c: float
    safe_plan_found: bool
    decision: DecisionAction | None = None
    engineer: str | None = None
    note: str | None = None
    decided_at: datetime | None = None


def save_plan(session: Session, plan: Plan) -> int:
    """Save a plan and return its id."""
    record = PlanRecord(
        method=plan.method,
        outage_min=plan.situation.outage_min,
        ambient_c=plan.situation.ambient_c,
        safe_plan_found=plan.safe_plan_found,
        plan=plan.model_dump(mode="json"),
    )
    session.add(record)
    session.commit()
    return record.id


def get_plan(session: Session, plan_id: int) -> Plan | None:
    record = session.get(PlanRecord, plan_id)
    return None if record is None else Plan.model_validate(record.plan)


def record_decision(
    session: Session,
    plan_id: int,
    action: DecisionAction,
    *,
    engineer: str,
    note: str = "",
    changed_plan: Plan | None = None,
) -> int:
    """Save what the engineer decided about a plan and return the decision's id.

    A "change" must come with the changed plan; approve and reject must not.
    """
    if session.get(PlanRecord, plan_id) is None:
        raise LookupError(f"No saved plan with id {plan_id}")
    if (action == "change") != (changed_plan is not None):
        raise ValueError("Send the changed plan with a change, and only with a change")
    record = DecisionRecord(
        plan_id=plan_id,
        action=action,
        engineer=engineer.strip(),
        note=note.strip(),
        changed_plan=None if changed_plan is None else changed_plan.model_dump(mode="json"),
    )
    session.add(record)
    session.commit()
    return record.id


def list_history(session: Session, limit: int = 50) -> list[HistoryEntry]:
    """The newest plans first, each with its latest decision (if any)."""
    records = session.scalars(
        select(PlanRecord)
        .options(selectinload(PlanRecord.decisions))
        .order_by(PlanRecord.id.desc())
        .limit(limit)
    ).all()
    entries = []
    for record in records:
        latest = record.decisions[-1] if record.decisions else None
        entries.append(
            HistoryEntry(
                plan_id=record.id,
                created_at=record.created_at,
                method=record.method,
                outage_min=record.outage_min,
                ambient_c=record.ambient_c,
                safe_plan_found=record.safe_plan_found,
                decision=_action(latest),
                engineer=None if latest is None else latest.engineer,
                note=None if latest is None else latest.note,
                decided_at=None if latest is None else latest.created_at,
            )
        )
    return entries


def _action(decision: DecisionRecord | None) -> DecisionAction | None:
    if decision is None:
        return None
    match decision.action:
        case "approve" | "change" | "reject" as action:
            return action
    raise ValueError(f"Unknown decision {decision.action!r} in the database")
