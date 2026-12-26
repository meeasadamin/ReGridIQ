"""Random but repeatable outages to test the methods on (build step 3).

Each scenario is one situation plus the truth the methods cannot see: the surge each feeder
really draws. The forecast is the truth blurred by prediction_error, so the safety margin
has something to protect against.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from regridiq.config import SimulationConfig, SurgeConfig
from regridiq.domain import Situation, Station
from regridiq.steps import NotBuiltYet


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
    raise NotBuiltYet(3, "sampling simulated outages")
