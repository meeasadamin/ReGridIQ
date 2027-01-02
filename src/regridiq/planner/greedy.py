"""The planner: switch on the next feeder as soon as both limits stay safe (build step 3).

At each decision minute, try switching on the next feeder in the order. Simulate the shared
transformer horizon_min ahead with every feeder switched so far drawing its predicted surge
plus the safety margin. If the hot spot stays at or under its limit and the load at or
under its limit, switch now; otherwise wait decision_step_min and try again. After a wait
longer than horizon_min, the minutes the previous switch's simulation did not reach must be
safe too, so a plan called safe is safe from its first switch to horizon_min past its last.

If a feeder is still not safe after max_wait_min, stop and return the plan so far with
safe_plan_found=False: the engineer must decide (for example at 45 °C, when even the normal
load can push the hot spot past 120 °C).

Each step records its reason (StepReason): how long it waited, which limit held it back,
and the predicted peaks with the margin left. The explanations are built from those numbers.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from regridiq.config import PlannerSettings, get_config
from regridiq.domain import (
    Limits,
    Plan,
    PlanStep,
    Situation,
    Station,
    StepReason,
    SurgeForecast,
)
from regridiq.network.station import (
    local_transformers_to_check,
    normal_load_kva,
    state_at_restore,
)
from regridiq.physics.thermal import BoolArray, FloatArray, ThermalState, simulate
from regridiq.planner.methods import plan_wait, switching_order
from regridiq.surge.shape import surge_multiplier


def plan_restoration(
    situation: Situation,
    station: Station,
    forecasts: Sequence[SurgeForecast],
    settings: PlannerSettings,
    *,
    start: ThermalState | None = None,
) -> Plan:
    """The restoration plan for one situation.

    start: the transformer's state when supply can come back; None means
    network.station.state_at_restore with the warm-up from configs/simulation.yaml.
    """
    if start is None:
        start = state_at_restore(station, situation, warmup_h=get_config().simulation.warmup_h)
    forecast_for = {forecast.feeder_id: forecast for forecast in forecasts}
    limits, transformer = station.limits, station.transformer
    step, horizon = settings.decision_step_min, settings.horizon_min
    times_to_try = step * np.arange(settings.max_wait_min // step + 1.0)  # 0, 1, ... 720 min

    # Minute by minute from the moment supply can come back, long enough for any plan.
    order = switching_order(situation, station)
    minutes = len(order) * settings.max_wait_min + horizon
    clock = np.arange(minutes)
    normal = {
        feeder.id: row
        for feeder, row in zip(
            station.feeders, normal_load_kva(station, situation.restore_at, minutes), strict=True
        )
    }
    # The load we are committed to: the feeders that stayed on, then each one switched back.
    committed_kva = sum(
        (normal[f.id] for f in station.feeders if f.id not in situation.shed_feeders),
        start=np.zeros(minutes),
    )

    steps: list[PlanStep] = []
    state, previous = start, 0  # the state at the previous switch, and its minute
    note = ""
    for feeder_id in order:
        forecast = forecast_for[feeder_id]

        # Most feeders are safe straight away, so try now first; only if that fails, try
        # every time up to max_wait_min later, all in one batch.
        for options in (np.array([previous], dtype=np.float64), previous + times_to_try):
            peak_hot_spot, peak_load = _predicted_peaks(
                options,
                previous,
                state,
                committed_kva,
                normal[feeder_id],
                forecast,
                station,
                situation.ambient_c,
                horizon,
            )
            safe = _within(peak_hot_spot, peak_load, limits)
            if safe.any():
                break
        if not safe.any():
            note = (
                f"Feeder {feeder_id} is not safe to switch on within "
                f"{settings.max_wait_min / 60:g} hours of the previous switch: the engineer "
                "must decide."
            )
            break

        first = int(np.argmax(safe))  # the first safe time
        switch_at = int(options[first])
        held_back_by = (
            "nothing"
            if first == 0
            else "hot_spot"
            if peak_hot_spot[first - 1] > limits.hot_spot_c
            else "load"
        )
        steps.append(
            PlanStep(
                order=len(steps) + 1,
                feeder_id=feeder_id,
                switch_at_min=switch_at,
                reason=StepReason(
                    waited_min=switch_at - previous,
                    held_back_by=held_back_by,
                    predicted_peak_hot_spot_c=float(peak_hot_spot[first]),
                    predicted_peak_load_pu=float(peak_load[first]),
                    hot_spot_headroom_c=limits.hot_spot_c - float(peak_hot_spot[first]),
                    load_headroom_pu=limits.load_pu - float(peak_load[first]),
                ),
                local_transformers_to_check=local_transformers_to_check(
                    station, situation, forecast
                ),
            )
        )

        # Commit: this feeder now draws its surge from switch_at on. Move the state up to
        # this switch, ready for the next feeder.
        since_switch = clock - switch_at
        committed_kva = committed_kva + np.where(
            since_switch >= 0, normal[feeder_id], 0.0
        ) * surge_multiplier(
            since_switch, forecast.peak_with_margin, forecast.hold_min, forecast.fade_min
        )
        if switch_at > previous:
            state = simulate(
                committed_kva[previous:switch_at] / transformer.rated_kva,
                situation.ambient_c,
                transformer,
                start=state,
            ).end
        previous = switch_at

    reasons = [s.reason for s in steps if s.reason is not None]
    return Plan(
        method="planner",
        situation=situation,
        steps=tuple(steps),
        safe_plan_found=not note,
        mean_customer_wait_min=plan_wait(situation, station, steps),
        predicted_peak_hot_spot_c=max((r.predicted_peak_hot_spot_c for r in reasons), default=None),
        predicted_peak_load_pu=max((r.predicted_peak_load_pu for r in reasons), default=None),
        note=note,
    )


def _predicted_peaks(
    options: FloatArray,
    previous: int,
    state: ThermalState,
    committed_kva: FloatArray,
    feeder_kva: FloatArray,
    forecast: SurgeForecast,
    station: Station,
    ambient_c: float,
    horizon: int,
) -> tuple[FloatArray, FloatArray]:
    """The peak hot spot and load if this feeder is switched on at each of the options.

    One row per option, simulated from the previous switch (where state is) to horizon
    minutes past that option's switch. Each is judged on those horizon minutes, and on any
    before its switch that the previous one was not judged on: more than horizon minutes
    after it, when the load already on can still go over a limit.
    """
    clock = np.arange(previous, int(options[-1]) + horizon)
    since = clock - options[:, None]  # minutes since this feeder came back, one row per option
    surge_kva = np.where(since >= 0, feeder_kva[clock], 0.0) * surge_multiplier(
        since, forecast.peak_with_margin, forecast.hold_min, forecast.fade_min
    )
    load_pu = (committed_kva[clock] + surge_kva) / station.transformer.rated_kva
    hot_spot = simulate(load_pu, ambient_c, station.transformer, start=state).hot_spot_c
    judged = (since < horizon) & ((since >= 0) | (clock >= previous + horizon))
    return _peak(hot_spot, judged), _peak(load_pu, judged)


def _within(peak_hot_spot: FloatArray, peak_load: FloatArray, limits: Limits) -> BoolArray:
    return (peak_hot_spot <= limits.hot_spot_c) & (peak_load <= limits.load_pu)


def _peak(values: FloatArray, where: BoolArray) -> FloatArray:
    """The highest value in each row, counting only the minutes marked in where."""
    return np.where(where, values, -np.inf).max(axis=-1)
