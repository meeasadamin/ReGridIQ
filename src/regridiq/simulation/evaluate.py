"""Play plans against the true surge and compare the methods (build step 3).

The two numbers in the comparison, as the plan defines them:

* went over a limit: the share of outages in which the shared transformer's hot spot went
  over 120 °C or its load over 1.5 times its rating, at any minute;
* average customer wait: minutes from when supply could return until a customer's feeder is
  switched on, averaged over all customers on the shed feeders.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from regridiq.config import ModelConfig, SimulationConfig, SurgeConfig
from regridiq.domain import Outcome, Plan, Station
from regridiq.simulation.scenarios import Scenario
from regridiq.simulation.tune import Tuned
from regridiq.steps import NotBuiltYet

RESULT_COLUMNS = (
    "scenario",
    "method",
    "mean_customer_wait_min",
    "peak_hot_spot_c",
    "peak_load_pu",
    "went_over_limit",
)
# The summary: one row per method. over_limit_share is "went over a limit" (0 to 1).
SUMMARY_COLUMNS = ("method", "outages", "over_limit_share", "mean_customer_wait_min")


def play(
    plan: Plan,
    scenario: Scenario,
    station: Station,
    surge: SurgeConfig,
    simulation: SimulationConfig,
) -> Outcome:
    """Switch feeders as the plan says, with the true surge, and see what happens."""
    raise NotBuiltYet(3, "playing a plan against the true surge")


def run_methods(
    scenarios: Sequence[Scenario], station: Station, config: ModelConfig, tuned: Tuned
) -> pd.DataFrame:
    """Every method on every scenario: one row per (scenario, method), RESULT_COLUMNS."""
    raise NotBuiltYet(3, "running every method on every scenario")


def summarise(results: pd.DataFrame) -> pd.DataFrame:
    """One row per method, in METHODS order, with the columns in SUMMARY_COLUMNS."""
    raise NotBuiltYet(3, "summarising the comparison")


def write_table(summary: pd.DataFrame, path: Path) -> Path:
    """Save the summary as CSV and as a Markdown table next to it, for the README."""
    raise NotBuiltYet(3, "writing the results table")
