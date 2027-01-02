"""The shared vocabulary: small data objects that every part of ReGridIQ passes around.

Units are in the names, so nobody has to guess: _c is °C, _k a temperature difference in
kelvin, _min minutes, _kva kilovolt-amperes and _pu per unit of a transformer's rating.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

PAKISTAN_TIME = timezone(timedelta(hours=5), "PKT")
"""Pakistan Standard Time, UTC+5. Pakistan has not used daylight saving time since 2009."""

MethodName = Literal["all_at_once", "fixed_delay", "lookup_table", "planner"]
METHODS: tuple[MethodName, ...] = ("all_at_once", "fixed_delay", "lookup_table", "planner")
METHOD_LABELS: dict[MethodName, str] = {
    "all_at_once": "All at once",
    "fixed_delay": "One fixed delay",
    "lookup_table": "Lookup table by outage length and temperature",
    "planner": "Planner with a safety margin",
}

DecisionAction = Literal["approve", "change", "reject"]


class Record(BaseModel):
    """Base for shared objects: they cannot change once made, and unknown fields are errors."""

    model_config = ConfigDict(frozen=True, extra="forbid")


# --- Transformers and the station -------------------------------------------------------


class ThermalParams(Record):
    """IEC 60076-7 thermal constants of one transformer (symbols as in the standard)."""

    top_oil_rise_k: float = Field(gt=0, description="Δθor: top-oil rise over air at rated load")
    winding_gradient_k: float = Field(gt=0, description="gr: winding-to-oil gradient at rated load")
    hot_spot_factor: float = Field(gt=0, description="H")
    oil_time_constant_min: float = Field(gt=0, description="τo")
    winding_time_constant_min: float = Field(gt=0, description="τw")
    k11: float = Field(gt=0)
    k21: float = Field(gt=0)
    k22: float = Field(gt=0)
    oil_exponent_x: float = Field(gt=0, description="x")
    winding_exponent_y: float = Field(gt=0, description="y")
    ambient_surcharge_k: float = Field(0.0, description="Extra air temperature, e.g. indoors")


class Transformer(Record):
    name: str
    kind: Literal["power", "distribution"]
    rated_kva: float = Field(gt=0)
    loss_ratio: float = Field(gt=0, description="R: load losses at rated load / no-load losses")
    thermal: ThermalParams


class Limits(Record):
    """What the shared transformer must not go over."""

    hot_spot_c: float = 120.0
    load_pu: float = 1.5


class LocalTransformer(Record):
    """An 11 kV / 400 V transformer on a feeder. It feels only its own homes."""

    id: str
    rated_kva: float = Field(gt=0)
    peak_utilisation: float = Field(gt=0, description="Normal daily peak load / rating")


class Feeder(Record):
    """An 11 kV feeder with its own on/off switch at the grid station."""

    id: int
    name: str
    customers: int = Field(gt=0)
    peak_kva: float = Field(gt=0, description="Normal daily peak load, no outage")
    hourly_profile: tuple[float, ...] = Field(
        min_length=24, max_length=24, description="Share of the peak at each hour, 0 to 1"
    )
    local_transformers: tuple[LocalTransformer, ...] = ()
    location: tuple[float, float] | None = Field(
        None, description="Map position (lat, lon); illustrative, not a real line"
    )


class Station(Record):
    """One grid-station transformer and the feeders it supplies."""

    name: str
    transformer: Transformer
    limits: Limits
    feeders: tuple[Feeder, ...]

    def feeder(self, feeder_id: int) -> Feeder:
        for feeder in self.feeders:
            if feeder.id == feeder_id:
                return feeder
        raise KeyError(f"{self.name} has no feeder {feeder_id}")


# --- One restoration -------------------------------------------------------------------


class Situation(Record):
    """What the engineer knows when supply can come back."""

    restore_at: datetime
    outage_min: float = Field(gt=0, description="How long the shed feeders were off")
    ambient_c: float = Field(description="Air temperature now")
    shed_feeders: tuple[int, ...] = Field(min_length=1, description="Feeders waiting to come back")
    pinned_first: tuple[int, ...] = Field((), description="Feeders that must go first, in order")

    @model_validator(mode="after")
    def _check_feeders(self) -> Self:
        if len(set(self.shed_feeders)) != len(self.shed_feeders):
            raise ValueError("shed_feeders lists a feeder twice")
        not_shed = [f for f in self.pinned_first if f not in self.shed_feeders]
        if not_shed:
            raise ValueError(f"pinned_first names feeders that were not shed: {not_shed}")
        return self

    @property
    def outage_h(self) -> float:
        return self.outage_min / 60

    def clock(self, minute: float) -> str:
        """The time of day minute minutes after restore_at, to the nearest minute: "21:52",
        or "02:26 next day" once it is past midnight."""
        at = self.restore_at + timedelta(minutes=round(minute))
        return f"{at:%H:%M}" + (" next day" if at.date() > self.restore_at.date() else "")


class SurgeForecast(Record):
    """The predicted surge on one feeder when it is switched back on."""

    feeder_id: int
    peak: float = Field(ge=1.0, description="Predicted peak load / normal load")
    peak_with_margin: float = Field(ge=1.0, description="The peak the planner plans for")
    hold_min: float = Field(ge=0, description="How long the peak lasts")
    fade_min: float = Field(gt=0, description="How long it then takes to fade back to normal")


class StepReason(Record):
    """The numbers behind one switching step. The code fills these in; the words come later."""

    waited_min: float = Field(ge=0, description="Minutes since the previous switch")
    held_back_by: Literal["nothing", "hot_spot", "load"] = "nothing"
    predicted_peak_hot_spot_c: float
    predicted_peak_load_pu: float
    hot_spot_headroom_c: float = Field(description="Limit minus predicted peak")
    load_headroom_pu: float = Field(description="Limit minus predicted peak")


class PlanStep(Record):
    order: int = Field(ge=1)
    feeder_id: int
    switch_at_min: float = Field(ge=0, description="Minutes after restore_at")
    reason: StepReason | None = None
    local_transformers_to_check: tuple[str, ...] = ()


class Plan(Record):
    """A restoration plan: which feeder to switch on when, and why."""

    method: MethodName
    situation: Situation
    steps: tuple[PlanStep, ...]
    safe_plan_found: bool = Field(
        True, description="False if no order and timing keeps within the limits"
    )
    mean_customer_wait_min: float | None = Field(
        ge=0, description="Over every customer shed. None while a feeder is left off"
    )
    predicted_peak_hot_spot_c: float | None = None
    predicted_peak_load_pu: float | None = None
    note: str = ""

    @property
    def left_off(self) -> tuple[int, ...]:
        """The shed feeders this plan does not switch on: left for the engineer to decide."""
        switched = {step.feeder_id for step in self.steps}
        return tuple(f for f in self.situation.shed_feeders if f not in switched)


class Outcome(Record):
    """What happened when a plan met the simulated true surge."""

    method: MethodName
    mean_customer_wait_min: float
    peak_hot_spot_c: float
    peak_load_pu: float
    went_over_limit: bool
