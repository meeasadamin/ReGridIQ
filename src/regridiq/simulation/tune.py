"""Tune the methods on one set of outages, and run the sensitivity cases (build step 3).

The plan: the fixed delay, the lookup table and the safety margin are tuned on 1,000
outages, then every method is tested on 1,000 new ones. Each is tuned to the smallest wait
(or margin) that keeps "went over a limit" at or under breach_rate_max (2%).
"""

from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from regridiq.config import ModelConfig, SimulationConfig
from regridiq.domain import Station
from regridiq.network.station import state_at_restore
from regridiq.physics.thermal import BoolArray, FloatArray, ThermalState
from regridiq.planner.methods import LookupTable, switching_order
from regridiq.simulation.evaluate import planner_plan, play, run_methods, summarise, true_peaks
from regridiq.simulation.scenarios import Scenario, sample_scenarios, with_forecast_bias

DELAYS_TO_TRY = np.arange(0.0, 121.0)  # minutes between feeders: 0, 1, ... 120
MARGINS_TO_TRY = np.round(np.arange(0.0, 2.01, 0.1), 1)  # 0, 0.1, ... 2.0


@dataclass(frozen=True)
class Tuned:
    """The tuned settings, saved to artifacts/tuning.json."""

    fixed_delay_min: float
    lookup: LookupTable
    safety_margin: float


def load_tuned(path: Path, simulation: SimulationConfig) -> Tuned:
    """Read artifacts/tuning.json; before tuning has run, use the config's starting values."""
    if not path.exists():
        bins = simulation.lookup_bins
        rows, columns = len(bins.outage_h) + 1, len(bins.ambient_c) + 1
        return Tuned(
            fixed_delay_min=simulation.fixed_delay_min,
            lookup=LookupTable(
                outage_edges_h=bins.outage_h,
                ambient_edges_c=bins.ambient_c,
                waits_min=((simulation.fixed_delay_min,) * columns,) * rows,
            ),
            safety_margin=simulation.planner.safety_margin,
        )
    saved = json.loads(path.read_text(encoding="utf-8"))
    lookup = saved["lookup"]
    return Tuned(
        fixed_delay_min=float(saved["fixed_delay_min"]),
        lookup=LookupTable(
            outage_edges_h=tuple(float(edge) for edge in lookup["outage_edges_h"]),
            ambient_edges_c=tuple(float(edge) for edge in lookup["ambient_edges_c"]),
            waits_min=tuple(tuple(float(w) for w in row) for row in lookup["waits_min"]),
        ),
        safety_margin=float(saved["safety_margin"]),
    )


def save_tuned(tuned: Tuned, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = {
        "fixed_delay_min": tuned.fixed_delay_min,
        "lookup": {
            "outage_edges_h": list(tuned.lookup.outage_edges_h),
            "ambient_edges_c": list(tuned.lookup.ambient_edges_c),
            "waits_min": [list(row) for row in tuned.lookup.waits_min],
        },
        "safety_margin": tuned.safety_margin,
    }
    path.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    return path


def tune(scenarios: Sequence[Scenario], station: Station, config: ModelConfig) -> Tuned:
    """Tune the fixed delay, each lookup-table cell and the planner's margin."""
    simulation = config.simulation
    target = simulation.breach_rate_max
    starts = [
        state_at_restore(station, s.situation, warmup_h=simulation.warmup_h) for s in scenarios
    ]

    # One table answers both simple methods: did outage i go over a limit with delay j?
    over = np.array(
        [
            _over_limit_by_delay(scenario, start, station, config)
            for scenario, start in zip(scenarios, starts, strict=True)
        ]
    )
    fixed_delay_min = _smallest_meeting(DELAYS_TO_TRY, over.mean(axis=0), target)

    # Each lookup-table cell: the same choice, on the outages that fall in that cell. A cell
    # with no tuning outages keeps the fixed delay.
    bins = simulation.lookup_bins
    cell_of = [
        (
            bisect_right(bins.outage_h, s.situation.outage_h),
            bisect_right(bins.ambient_c, s.situation.ambient_c),
        )
        for s in scenarios
    ]
    waits = []
    for row in range(len(bins.outage_h) + 1):
        row_waits = []
        for column in range(len(bins.ambient_c) + 1):
            in_cell = np.array([cell == (row, column) for cell in cell_of])
            row_waits.append(
                _smallest_meeting(DELAYS_TO_TRY, over[in_cell].mean(axis=0), target)
                if in_cell.any()
                else fixed_delay_min
            )
        waits.append(tuple(row_waits))
    lookup = LookupTable(
        outage_edges_h=bins.outage_h, ambient_edges_c=bins.ambient_c, waits_min=tuple(waits)
    )

    safety_margin = tune_margin(scenarios, station, config, starts=starts)
    return Tuned(fixed_delay_min=fixed_delay_min, lookup=lookup, safety_margin=safety_margin)


def tune_margin(
    scenarios: Sequence[Scenario],
    station: Station,
    config: ModelConfig,
    *,
    starts: Sequence[ThermalState] | None = None,
) -> float:
    """The planner's margin: try 0, 0.1, ... and keep the first that meets the target.

    Only the planner uses the forecasts, so a different forecast error needs only this.
    """
    simulation = config.simulation
    target = simulation.breach_rate_max
    if starts is None:
        starts = [
            state_at_restore(station, s.situation, warmup_h=simulation.warmup_h) for s in scenarios
        ]
    rates = []
    for margin in MARGINS_TO_TRY:
        went_over = [
            play(
                planner_plan(scenario, station, config, float(margin), start),
                scenario,
                station,
                config.surge,
                simulation,
                start=start,
            ).went_over_limit
            for scenario, start in zip(scenarios, starts, strict=True)
        ]
        rates.append(float(np.mean(went_over)))
        if rates[-1] <= target:
            break
    return _smallest_meeting(MARGINS_TO_TRY[: len(rates)], np.array(rates), target)


def run_sensitivity(
    config: ModelConfig,
    station: Station,
    tuned: Tuned,
    *,
    temperatures: pd.Series | None = None,
) -> pd.DataFrame:
    """Every case in configs/simulation.yaml "sensitivity": the fixed delay's wait, and the
    planner's wait and share over a limit. Publish every row, good or bad.

    The settings stay as tuned on the measured surge, and the forecasts stay as before: only
    the truth changes (a bigger, smaller or slower surge, a worse or biased forecast, a less
    loaded station). One row per (case, method): "case" and the SUMMARY_COLUMNS.
    """
    summaries = []
    for case in config.simulation.sensitivity:
        simulation = config.simulation
        if case.prediction_error is not None:
            simulation = simulation.model_copy(update={"prediction_error": case.prediction_error})
        true_surge = config.surge
        if case.fade_min is not None:
            true_surge = true_surge.model_copy(update={"fade_min": case.fade_min})
        case_station = station
        if case.station_peak_pu is not None:
            case_station = loaded_to(station, case.station_peak_pu)
        scenarios = [
            with_forecast_bias(
                replace(
                    scenario,
                    true_peaks={
                        f: 1 + (peak - 1) * case.surge_scale
                        for f, peak in scenario.true_peaks.items()
                    },
                ),
                case.forecast_bias,
            )
            for scenario in sample_scenarios(
                simulation.outages_per_set,
                seed=simulation.seed_test,
                station=case_station,
                surge=config.surge,
                simulation=simulation,
                temperatures=temperatures,
            )
        ]
        summary = summarise(run_methods(scenarios, case_station, config, tuned, surge=true_surge))
        summary.insert(0, "case", case.name)
        summaries.append(summary)
    return pd.concat(summaries, ignore_index=True)


def loaded_to(station: Station, peak_pu: float) -> Station:
    """The same feeders, scaled so the station's busiest hour is peak_pu of its rating."""
    hourly_kva = sum(np.array(f.hourly_profile) * f.peak_kva for f in station.feeders)
    scale = peak_pu * station.transformer.rated_kva / float(np.max(hourly_kva))
    return station.model_copy(
        update={
            "feeders": tuple(
                f.model_copy(update={"peak_kva": f.peak_kva * scale}) for f in station.feeders
            )
        }
    )


def _over_limit_by_delay(
    scenario: Scenario, start: ThermalState, station: Station, config: ModelConfig
) -> BoolArray:
    """For each delay in DELAYS_TO_TRY: did this outage go over a limit, with that delay
    between every two feeders and the true surge? All delays in one batched simulation.
    """
    order = switching_order(scenario.situation, station)
    switch_at = DELAYS_TO_TRY[:, None] * np.arange(len(order))[None, :]
    hot_spot, load = true_peaks(
        scenario, station, config.surge, order, switch_at, start, config.simulation
    )
    return (hot_spot > station.limits.hot_spot_c) | (load > station.limits.load_pu)


def _smallest_meeting(values: FloatArray, rates: FloatArray, target: float) -> float:
    """The smallest value whose rate is at or under the target; if none is, the one with the
    lowest rate (the smallest of those, if several tie).
    """
    meeting = np.flatnonzero(rates <= target)
    return float(values[meeting[0]] if meeting.size else values[np.argmin(rates)])
