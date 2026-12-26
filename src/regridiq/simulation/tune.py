"""Tune the methods on one set of outages, and run the sensitivity cases (build step 3).

The plan: the fixed delay, the lookup table and the safety margin are tuned on 1,000
outages, then every method is tested on 1,000 new ones. Each is tuned to the smallest wait
(or margin) that keeps "went over a limit" at or under breach_rate_max (2%).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from regridiq.config import ModelConfig, SimulationConfig
from regridiq.domain import Station
from regridiq.planner.methods import LookupTable
from regridiq.simulation.scenarios import Scenario
from regridiq.steps import NotBuiltYet


@dataclass(frozen=True)
class Tuned:
    """The tuned settings, saved to artifacts/tuning.json."""

    fixed_delay_min: float
    lookup: LookupTable
    safety_margin: float


def load_tuned(path: Path, simulation: SimulationConfig) -> Tuned:
    """Read artifacts/tuning.json; before tuning has run, use the config's starting values."""
    raise NotBuiltYet(3, "loading the tuned settings")


def save_tuned(tuned: Tuned, path: Path) -> Path:
    raise NotBuiltYet(3, "saving the tuned settings")


def tune(scenarios: Sequence[Scenario], station: Station, config: ModelConfig) -> Tuned:
    """Tune the fixed delay, each lookup-table cell and the planner's margin."""
    raise NotBuiltYet(3, "tuning the methods")


def run_sensitivity(config: ModelConfig, station: Station, tuned: Tuned) -> pd.DataFrame:
    """Every case in configs/simulation.yaml "sensitivity": the fixed delay's wait, and the
    planner's wait and share over a limit. Publish every row, good or bad.
    """
    raise NotBuiltYet(3, "the sensitivity cases")
