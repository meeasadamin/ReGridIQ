"""Random but repeatable outages to test the methods on (build step 3).

Each scenario is one situation plus the truth the methods cannot see: the surge each feeder
really draws. The forecast is the truth blurred by prediction_error, so the safety margin
has something to protect against.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from regridiq.config import SimulationConfig, SurgeConfig
from regridiq.data.precon import HOT_MONTHS
from regridiq.domain import PAKISTAN_TIME, Situation, Station, SurgeForecast
from regridiq.surge.shape import add_margin, expected_peak

# Without the Lahore history: any minute from May to September, the season the simulator
# models (the homes' daily profiles are from those months).
SEASON_START = datetime(2026, 5, 1, tzinfo=PAKISTAN_TIME)
SEASON_MINUTES = 153 * 24 * 60


@dataclass(frozen=True)
class Scenario:
    situation: Situation
    true_peaks: Mapping[int, float]  # the peak multiple each shed feeder really draws
    predicted_peaks: Mapping[int, float]  # what the forecast said, before the margin


def sample_scenarios(
    n: int,
    *,
    seed: int,
    station: Station,
    surge: SurgeConfig,
    simulation: SimulationConfig,
    temperatures: pd.Series | None = None,
) -> list[Scenario]:
    """n scenarios. The same seed always gives the same scenarios.

    Outage length, number of shed feeders and air temperature come from the ranges in
    configs/simulation.yaml (temperature and time of day from the Lahore history when given).
    Each feeder's true peak varies around surge.expected_peak within peak_after_long_outage.
    """
    rng = np.random.default_rng(seed)
    feeder_ids = [feeder.id for feeder in station.feeders]
    # peak_after_long_outage [1.22, 1.66] is 0.5 to 1.5 times the typical excess of 0.44, so
    # each feeder's excess is the typical one times a factor between those two.
    low, high = surge.peak_after_long_outage
    typical = (low + high) / 2 - 1
    spread = ((low - 1) / typical, (high - 1) / typical)
    hot_hours = None
    if temperatures is not None:
        hot_hours = temperatures[temperatures.index.month.isin(HOT_MONTHS)]

    scenarios = []
    for _ in range(n):
        outage_min = round(rng.uniform(*simulation.outage_h) * 60)
        count = min(
            int(rng.integers(simulation.shed_feeders[0], simulation.shed_feeders[1] + 1)),
            len(feeder_ids),
        )
        shed = tuple(sorted(int(f) for f in rng.choice(feeder_ids, size=count, replace=False)))
        if hot_hours is None:
            restore_at = SEASON_START + timedelta(minutes=int(rng.integers(SEASON_MINUTES)))
            ambient_c = float(rng.uniform(*simulation.ambient_c))
        else:  # a real hour: hot afternoons and cooler nights, as they came
            hour = int(rng.integers(len(hot_hours)))
            restore_at = hot_hours.index[hour].to_pydatetime() + timedelta(
                minutes=int(rng.integers(60))
            )
            ambient_c = float(hot_hours.iloc[hour])
        situation = Situation(
            restore_at=restore_at, outage_min=outage_min, ambient_c=ambient_c, shed_feeders=shed
        )
        excess = (expected_peak(outage_min, ambient_c, surge) - 1) * rng.uniform(
            *spread, size=count
        )
        error = 1 + simulation.prediction_error * rng.standard_normal(count)
        predicted = np.maximum(excess * error, 0.0)  # a forecast never goes below normal load
        scenarios.append(
            Scenario(
                situation=situation,
                true_peaks={f: 1 + float(e) for f, e in zip(shed, excess, strict=True)},
                predicted_peaks={f: 1 + float(e) for f, e in zip(shed, predicted, strict=True)},
            )
        )
    return scenarios


def with_forecast_bias(scenario: Scenario, bias: float) -> Scenario:
    """The same scenario with every forecast peak moved by bias (negative: too low), as step
    4's model was too low on 2019. Never below normal load; the truth stays."""
    return replace(
        scenario,
        predicted_peaks={f: max(p + bias, 1.0) for f, p in scenario.predicted_peaks.items()},
    )


def forecasts(scenario: Scenario, surge: SurgeConfig, *, margin: float) -> list[SurgeForecast]:
    """What the planner sees in this scenario: each feeder's predicted peak plus the margin,
    and the measured hold and fade.
    """
    return [
        SurgeForecast(
            feeder_id=feeder_id,
            peak=peak,
            peak_with_margin=add_margin(peak, margin),
            hold_min=surge.hold_min,
            fade_min=surge.fade_min,
        )
        for feeder_id, peak in scenario.predicted_peaks.items()
    ]
