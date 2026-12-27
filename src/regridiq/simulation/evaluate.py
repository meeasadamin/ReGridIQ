"""Play plans against the true surge and compare the methods (build step 3).

The two numbers in the comparison, as the plan defines them:

* went over a limit: the share of outages in which the shared transformer's hot spot went
  over 120 °C or its load over 1.5 times its rating, at any minute;
* average customer wait: minutes from when supply could return until a customer's feeder is
  switched on, averaged over all customers on the shed feeders.

When the planner finds no safe plan, the engineer must decide. To score it anyway, the
feeders it left are switched the cautious way: each max_wait_min after the one before.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from regridiq.config import ModelConfig, SimulationConfig, SurgeConfig
from regridiq.domain import METHOD_LABELS, METHODS, Outcome, Plan, PlanStep, Station
from regridiq.network.station import normal_load_kva, state_at_restore
from regridiq.physics.thermal import FloatArray, ThermalState, simulate
from regridiq.planner.greedy import plan_restoration
from regridiq.planner.methods import (
    all_at_once,
    fixed_delay,
    lookup_table,
    mean_customer_wait,
    switching_order,
)
from regridiq.simulation.scenarios import Scenario, forecasts
from regridiq.surge.shape import surge_multiplier

if TYPE_CHECKING:  # tune.py imports this module, so only the type checker reads tune here
    from regridiq.simulation.tune import Tuned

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
    *,
    start: ThermalState | None = None,
) -> Outcome:
    """Switch feeders as the plan says, with the true surge, and see what happens.

    start: the transformer's state when supply can come back; None means state_at_restore.
    """
    if start is None:
        start = state_at_restore(station, scenario.situation, warmup_h=simulation.warmup_h)
    steps = finished_steps(plan, station, simulation.planner.max_wait_min)
    switch_at = np.array([[step.switch_at_min for step in steps]])
    hot_spot, load = true_peaks(
        scenario, station, surge, [step.feeder_id for step in steps], switch_at, start, simulation
    )
    return Outcome(
        method=plan.method,
        mean_customer_wait_min=mean_customer_wait(station, steps),
        peak_hot_spot_c=float(hot_spot[0]),
        peak_load_pu=float(load[0]),
        went_over_limit=bool(
            hot_spot[0] > station.limits.hot_spot_c or load[0] > station.limits.load_pu
        ),
    )


def finished_steps(plan: Plan, station: Station, max_wait_min: float) -> list[PlanStep]:
    """Every shed feeder's step. A plan that stopped at "no safe plan" is finished the
    cautious way: each feeder it left follows max_wait_min after the one before.
    """
    steps = list(plan.steps)
    switched = {step.feeder_id for step in steps}
    last = steps[-1].switch_at_min if steps else 0.0
    for feeder_id in switching_order(plan.situation, station):
        if feeder_id not in switched:
            last += max_wait_min
            steps.append(PlanStep(order=len(steps) + 1, feeder_id=feeder_id, switch_at_min=last))
    return steps


def true_peaks(
    scenario: Scenario,
    station: Station,
    surge: SurgeConfig,
    feeder_ids: Sequence[int],
    switch_at: FloatArray,
    start: ThermalState,
    simulation: SimulationConfig,
) -> tuple[FloatArray, FloatArray]:
    """The highest hot spot and load, with the true surge, for each row of switching times.

    switch_at has one row per way of switching and one column per feeder in feeder_ids, so
    tuning can try many delays in one call. Each row runs until tail_min after its last
    switch, so late peaks count.
    """
    situation = scenario.situation
    minutes = int(switch_at.max()) + simulation.tail_min + 1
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
        start=np.zeros((len(switch_at), minutes)),
    )
    for column, feeder_id in enumerate(feeder_ids):
        since = clock - switch_at[:, column : column + 1]  # minutes since it came back
        load_kva = load_kva + np.where(since >= 0, normal[feeder_id], 0.0) * surge_multiplier(
            since, scenario.true_peaks[feeder_id], surge.hold_min, surge.fade_min
        )
    # A row whose last switch is earlier stops counting tail_min after it.
    counts = clock <= switch_at.max(axis=1, keepdims=True) + simulation.tail_min
    load_pu = load_kva / station.transformer.rated_kva
    hot_spot = simulate(load_pu, situation.ambient_c, station.transformer, start=start).hot_spot_c
    return (
        np.where(counts, hot_spot, -np.inf).max(axis=1),
        np.where(counts, load_pu, -np.inf).max(axis=1),
    )


def planner_plan(
    scenario: Scenario, station: Station, config: ModelConfig, margin: float, start: ThermalState
) -> Plan:
    """The planner's plan for this scenario, from the noisy forecasts plus the margin."""
    return plan_restoration(
        scenario.situation,
        station,
        forecasts(scenario, config.surge, margin=margin),
        config.simulation.planner,
        start=start,
    )


def run_methods(
    scenarios: Sequence[Scenario],
    station: Station,
    config: ModelConfig,
    tuned: Tuned,
    *,
    surge: SurgeConfig | None = None,
) -> pd.DataFrame:
    """Every method on every scenario: one row per (scenario, method), RESULT_COLUMNS, plus
    no_safe_plan (True when the planner gave up and its plan was finished the cautious way).

    surge: the true surge, if it differs from the one the forecasts assume (config.surge).
    """
    true_surge = config.surge if surge is None else surge
    rows = []
    for number, scenario in enumerate(scenarios):
        situation = scenario.situation
        start = state_at_restore(station, situation, warmup_h=config.simulation.warmup_h)
        plans = (
            all_at_once(situation, station),
            fixed_delay(situation, station, tuned.fixed_delay_min),
            lookup_table(situation, station, tuned.lookup),
            planner_plan(scenario, station, config, tuned.safety_margin, start),
        )
        for plan in plans:
            outcome = play(plan, scenario, station, true_surge, config.simulation, start=start)
            rows.append(
                (
                    number,
                    outcome.method,
                    outcome.mean_customer_wait_min,
                    outcome.peak_hot_spot_c,
                    outcome.peak_load_pu,
                    outcome.went_over_limit,
                    not plan.safe_plan_found,
                )
            )
    return pd.DataFrame(rows, columns=[*RESULT_COLUMNS, "no_safe_plan"])


def summarise(results: pd.DataFrame) -> pd.DataFrame:
    """One row per method, in METHODS order, with the columns in SUMMARY_COLUMNS."""
    by_method = results.groupby("method")
    rows = [
        (
            method,
            len(outcomes),
            float(outcomes["went_over_limit"].mean()),
            float(outcomes["mean_customer_wait_min"].mean()),
        )
        for method in METHODS
        if method in by_method.groups
        for outcomes in [by_method.get_group(method)]
    ]
    return pd.DataFrame(rows, columns=list(SUMMARY_COLUMNS))


def write_table(summary: pd.DataFrame, path: Path, *, note: str = "") -> Path:
    """Save the summary as CSV and as a Markdown table next to it, for the README. A note,
    if given, goes under the Markdown table.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(path, index=False)
    markdown = markdown_table(summary) + (f"\n{note}\n" if note else "")
    path.with_suffix(".md").write_text(markdown, encoding="utf-8")
    return path


def markdown_table(summary: pd.DataFrame) -> str:
    """The summary as a Markdown table. A leading "case" column, if there is one, is kept."""
    has_case = "case" in summary.columns
    header = [f"Method ({_outages(summary)} outages)", "Over a limit", "Average wait"]
    if has_case:
        header.insert(0, "Case")
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for row in summary.to_dict("records"):
        cells = [
            METHOD_LABELS[row["method"]],
            f"{100 * row['over_limit_share']:.1f}%",
            f"{row['mean_customer_wait_min']:.1f} min",
        ]
        if has_case:
            cells.insert(0, str(row["case"]))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _outages(summary: pd.DataFrame) -> str:
    counts = summary["outages"].unique()
    return f"{int(counts[0]):,}" if len(counts) == 1 else "varies"
