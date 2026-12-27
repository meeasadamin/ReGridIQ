"""One door into ReGridIQ for the command line, the app, the API and the agent's tools.

Everything a page shows, the API returns or the agent quotes comes through these functions,
so the same situation always gets the same numbers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from functools import lru_cache

import pandas as pd

from regridiq.config import get_config, get_settings
from regridiq.data.precon import load_house_profiles
from regridiq.data.surge import load_surge_curve
from regridiq.domain import (
    METHODS,
    PAKISTAN_TIME,
    MethodName,
    Plan,
    Situation,
    Station,
    SurgeForecast,
)
from regridiq.network.station import build_station
from regridiq.planner import course, methods
from regridiq.planner.explain import describe_step
from regridiq.planner.greedy import plan_restoration
from regridiq.simulation.tune import Tuned, load_tuned
from regridiq.surge.predict import SurgeModel, model_forecast
from regridiq.surge.shape import forecast_surge


def make_situation(
    outage_hours: float,
    ambient_c: float,
    hour_of_day: int,
    feeders: Sequence[int] = (),
    pinned_first: Sequence[int] = (),
    *,
    day: date | None = None,
) -> Situation:
    """Turn what the engineer typed into a Situation.

    No feeders listed means all feeders were shed. No pinned feeders listed means the
    priority feeders from configs/network.yaml go first. day defaults to today in Pakistan.
    """
    network = get_config().network
    all_feeders = tuple(range(1, network.feeders.count + 1))
    if not 0 <= hour_of_day <= 23:
        raise ValueError(f"hour_of_day must be 0 to 23, not {hour_of_day}")
    shed = tuple(sorted(set(feeders))) if feeders else all_feeders
    unknown = sorted((set(shed) | set(pinned_first)) - set(all_feeders))
    if unknown:
        raise ValueError(f"No feeder {unknown}: feeders are numbered 1 to {len(all_feeders)}")
    pinned = (
        tuple(pinned_first)
        if pinned_first
        else tuple(f for f in network.feeders.priority if f in shed)
    )
    day = day or datetime.now(PAKISTAN_TIME).date()
    return Situation(
        restore_at=datetime.combine(day, time(hour_of_day), tzinfo=PAKISTAN_TIME),
        outage_min=outage_hours * 60,
        ambient_c=ambient_c,
        shed_feeders=shed,
        pinned_first=pinned,
    )


@lru_cache(maxsize=1)
def get_station() -> Station:
    """The simulated grid station, built once per process (steps 1 and 2)."""
    profiles = load_house_profiles(get_settings().artifacts_dir / "house_profiles.parquet")
    return build_station(get_config().network, profiles)


@lru_cache(maxsize=1)
def tuned() -> Tuned:
    """The tuned fixed delay, lookup table and safety margin (step 3)."""
    return load_tuned(get_settings().artifacts_dir / "tuning.json", get_config().simulation)


@lru_cache(maxsize=1)
def surge_model() -> SurgeModel | None:
    """Step 4's LightGBM model, or None before `regridiq surge train` has saved it."""
    path = get_settings().artifacts_dir / "surge_model.txt"
    return SurgeModel.load(path) if path.exists() else None


def predict_surge(situation: Situation) -> list[SurgeForecast]:
    """The surge each shed feeder will draw when switched on, with the safety margin.

    From step 4's model once it is trained; until then, step 1's measured surge in
    configs/surge.yaml.
    """
    model = surge_model()
    if model is None:
        return forecast_surge(
            situation, get_station(), get_config().surge, margin=tuned().safety_margin
        )
    return model_forecast(situation, model, get_config().surge, margin=tuned().safety_margin)


def make_plan(situation: Situation, method: MethodName = "planner") -> Plan:
    """A restoration plan by one of the four methods."""
    station = get_station()
    match method:
        case "all_at_once":
            return methods.all_at_once(situation, station)
        case "fixed_delay":
            return methods.fixed_delay(situation, station, tuned().fixed_delay_min)
        case "lookup_table":
            return methods.lookup_table(situation, station, tuned().lookup)
        case "planner":
            forecasts = predict_surge(situation)
            return plan_restoration(situation, station, forecasts, get_config().simulation.planner)
    raise ValueError(f"Unknown method {method!r}")


def compare_plans(situation: Situation) -> list[Plan]:
    """The same situation planned by all four methods."""
    return [make_plan(situation, method) for method in METHODS]


def predicted_courses(plans: Sequence[Plan]) -> list[pd.DataFrame]:
    """The shared transformer's load and hot spot under each plan, minute by minute.

    Every switched-on feeder draws the surge the planner plans for (with the margin), so a
    plan by any method is judged on the same forecast as the planner's own. All run to the
    same end, tail_min past the latest switch, so they can be drawn together.
    """
    station = get_station()
    last = max((step.switch_at_min for plan in plans for step in plan.steps), default=0.0)
    until = int(last) + get_config().simulation.tail_min
    return [
        course.predicted_course(plan, station, predict_surge(plan.situation), until_min=until)
        for plan in plans
    ]


def change_plan(plan: Plan, switch_at: Mapping[int, float | None]) -> Plan:
    """The plan with the engineer's own switch times (None: stays off), checked against the
    limits on the same forecast as the planner's."""
    station = get_station()
    changed = methods.with_switch_times(plan, station, switch_at)
    return course.with_predicted_peaks(changed, station, predict_surge(plan.situation))


def explain_step(plan: Plan, order: int) -> str:
    """The plain-English reason for one step of a plan."""
    step = next((s for s in plan.steps if s.order == order), None)
    if step is None:
        raise ValueError(f"The plan has no step {order}")
    return describe_step(step, get_station())


def surge_curve() -> pd.DataFrame:
    """The measured surge curve behind the Surge page (written by step 1)."""
    return load_surge_curve(get_settings().artifacts_dir / "surge_curve.csv")


def results_table() -> pd.DataFrame | None:
    """The comparison on 1,000 test outages (written by step 3), or None before then."""
    path = get_settings().results_dir / "methods_test.csv"
    return pd.read_csv(path) if path.exists() else None
