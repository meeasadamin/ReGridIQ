"""What the API accepts and returns, beyond the shared objects in domain.py."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from regridiq.domain import DecisionAction, MethodName, Plan


class SituationIn(BaseModel):
    """A situation as a person types it."""

    model_config = ConfigDict(extra="forbid")

    outage_hours: float = Field(gt=0, le=24)
    ambient_c: float = Field(ge=-10, le=55)
    hour_of_day: int = Field(ge=0, le=23, description="Hour supply returns, Pakistan time")
    feeders: list[int] = Field(default_factory=list, description="Shed feeders; empty means all")
    pinned_first: list[int] = Field(default_factory=list, description="Feeders to switch on first")


class PlanRequest(SituationIn):
    method: MethodName = "planner"


class SavedPlan(BaseModel):
    id: int
    plan: Plan


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: DecisionAction
    engineer: str = Field(min_length=1, max_length=80)
    note: str = Field("", max_length=2000)
    changed_plan: Plan | None = Field(None, description="Required with action 'change'")


class DecisionOut(BaseModel):
    id: int
    plan_id: int
    action: DecisionAction
