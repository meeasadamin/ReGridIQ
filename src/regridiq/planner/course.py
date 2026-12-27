"""The transformer's predicted course under a plan, minute by minute (build step 5).

The what-if page draws it. Each switched-on feeder draws its forecast surge with the safety
margin, the same load the planner checks its limits against, so the course peaks where the
plan's steps said it would. Feeders a plan leaves off ("no safe plan") stay off.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from regridiq.config import get_config
from regridiq.domain import Plan, Station, SurgeForecast
from regridiq.network.station import normal_load_kva, state_at_restore
from regridiq.physics.thermal import ThermalState, simulate
from regridiq.surge.shape import surge_multiplier

COURSE_COLUMNS = ("minute", "load_pu", "hot_spot_c")


def predicted_course(
    plan: Plan,
    station: Station,
    forecasts: Sequence[SurgeForecast],
    *,
    after_min: int | None = None,
    until_min: int = 0,
    start: ThermalState | None = None,
) -> pd.DataFrame:
    """The shared transformer's load (times rated) and hot spot (°C) at each minute.

    Minute 0 is when supply can come back. It runs until after_min past the last switch
    (default: tail_min from configs/simulation.yaml), or until until_min if that is later,
    so courses can be drawn together. start: the transformer's state at minute 0; None
    means state_at_restore with the configured warm-up, as the planner uses.
    """
    simulation = get_config().simulation
    situation = plan.situation
    if after_min is None:
        after_min = simulation.tail_min
    if start is None:
        start = state_at_restore(station, situation, warmup_h=simulation.warmup_h)
    forecast_for = {forecast.feeder_id: forecast for forecast in forecasts}

    last = max((step.switch_at_min for step in plan.steps), default=0.0)
    minutes = max(int(last) + after_min, until_min)
    clock = np.arange(minutes)
    normal = dict(
        zip(
            [f.id for f in station.feeders],
            normal_load_kva(station, situation.restore_at, minutes),
            strict=True,
        )
    )
    load_kva = sum(
        (normal[f.id] for f in station.feeders if f.id not in situation.shed_feeders),
        start=np.zeros(minutes),
    )
    for step in plan.steps:
        forecast = forecast_for[step.feeder_id]
        since = clock - step.switch_at_min  # minutes since this feeder came back
        load_kva = load_kva + np.where(since >= 0, normal[step.feeder_id], 0.0) * surge_multiplier(
            since, forecast.peak_with_margin, forecast.hold_min, forecast.fade_min
        )
    load_pu = load_kva / station.transformer.rated_kva
    hot_spot = simulate(load_pu, situation.ambient_c, station.transformer, start=start).hot_spot_c
    return pd.DataFrame({"minute": clock, "load_pu": load_pu, "hot_spot_c": hot_spot})


def with_predicted_peaks(
    plan: Plan,
    station: Station,
    forecasts: Sequence[SurgeForecast],
    *,
    start: ThermalState | None = None,
) -> Plan:
    """The plan with its highest predicted hot spot and load taken from its course.

    safe_plan_found says whether every shed feeder is switched on and both stay within their
    limits: how a plan the engineer changed is checked before it is saved.
    """
    course = predicted_course(plan, station, forecasts, start=start)
    hot_spot, load = float(course["hot_spot_c"].max()), float(course["load_pu"].max())
    every_feeder = {step.feeder_id for step in plan.steps} >= set(plan.situation.shed_feeders)
    limits = station.limits
    return plan.model_copy(
        update={
            "predicted_peak_hot_spot_c": hot_spot,
            "predicted_peak_load_pu": load,
            "safe_plan_found": every_feeder
            and hot_spot <= limits.hot_spot_c
            and load <= limits.load_pu,
        }
    )
