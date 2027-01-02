"""The three simpler methods, and what all methods share (build step 3).

* All at once: every shed feeder at minute 0.
* One fixed delay: the same wait between every two feeders (tuned; the plan's was 15 min).
* Lookup table: a wait that depends on the outage length and the temperature (tuned).

All methods switch feeders in the same order, so the comparison is about timing alone:
pinned feeders first, in the order given, then the rest by customers, most first.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from regridiq.domain import MethodName, Plan, PlanStep, Situation, Station


@dataclass(frozen=True)
class LookupTable:
    """One wait per (outage length, temperature) cell, tuned in step 3.

    The edges come from configs/simulation.yaml (lookup_bins); waits_min has one row per
    outage-length cell (len(outage_edges_h) + 1) and one column per temperature cell.
    """

    outage_edges_h: tuple[float, ...]
    ambient_edges_c: tuple[float, ...]
    waits_min: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        rows, columns = len(self.outage_edges_h) + 1, len(self.ambient_edges_c) + 1
        if len(self.waits_min) != rows or any(len(row) != columns for row in self.waits_min):
            raise ValueError(f"waits_min must be {rows} rows of {columns} waits")

    def wait_for(self, outage_h: float, ambient_c: float) -> float:
        """The wait in the cell this outage falls in. An edge starts a cell: 2 h is in 2-4 h."""
        row = bisect_right(self.outage_edges_h, outage_h)
        column = bisect_right(self.ambient_edges_c, ambient_c)
        return self.waits_min[row][column]


def switching_order(situation: Situation, station: Station) -> list[int]:
    """Pinned feeders first, in the order given, then the rest by customers, most first."""
    rest = [f for f in situation.shed_feeders if f not in situation.pinned_first]
    # sorted() keeps the given order among feeders with the same number of customers.
    rest = sorted(rest, key=lambda feeder_id: -station.feeder(feeder_id).customers)
    return [*situation.pinned_first, *rest]


def mean_customer_wait(station: Station, steps: Sequence[PlanStep]) -> float:
    """The average customer's wait in minutes: each feeder's switch time, weighted by customers."""
    customers = [station.feeder(step.feeder_id).customers for step in steps]
    waited = sum(n * step.switch_at_min for n, step in zip(customers, steps, strict=True))
    return waited / sum(customers)


def plan_wait(situation: Situation, station: Station, steps: Sequence[PlanStep]) -> float | None:
    """mean_customer_wait over every customer shed, or None while a shed feeder is left off.

    Its customers are still waiting, for nobody knows how long. An average over the others
    would make a plan that gives up look quicker than one that brings everybody back.
    """
    if set(situation.shed_feeders) - {step.feeder_id for step in steps}:
        return None
    return mean_customer_wait(station, steps)


def all_at_once(situation: Situation, station: Station) -> Plan:
    return _evenly_spaced("all_at_once", situation, station, 0.0)


def fixed_delay(situation: Situation, station: Station, delay_min: float) -> Plan:
    return _evenly_spaced("fixed_delay", situation, station, delay_min)


def lookup_table(situation: Situation, station: Station, table: LookupTable) -> Plan:
    wait = table.wait_for(situation.outage_h, situation.ambient_c)
    return _evenly_spaced("lookup_table", situation, station, wait)


def with_switch_times(plan: Plan, station: Station, switch_at: Mapping[int, float | None]) -> Plan:
    """The plan with the engineer's own switch times (minutes after supply can return).

    A feeder whose time is None stays off. Steps follow the new times; feeders at the same
    minute keep the switching order. The planner's reasons no longer apply, so they go, as
    do its predicted peaks (planner.course.with_predicted_peaks fills them in again).
    """
    order = switching_order(plan.situation, station)
    rank = {feeder_id: i for i, feeder_id in enumerate(order)}
    old = {step.feeder_id: step for step in plan.steps}
    timed = sorted(
        ((time, feeder_id) for feeder_id, time in switch_at.items() if time is not None),
        key=lambda pair: (pair[0], rank.get(pair[1], len(order))),
    )
    steps = tuple(
        PlanStep(
            order=i + 1,
            feeder_id=feeder_id,
            switch_at_min=time,
            local_transformers_to_check=(
                old[feeder_id].local_transformers_to_check if feeder_id in old else ()
            ),
        )
        for i, (time, feeder_id) in enumerate(timed)
    )
    return plan.model_copy(
        update={
            "steps": steps,
            "mean_customer_wait_min": plan_wait(plan.situation, station, steps),
            "predicted_peak_hot_spot_c": None,
            "predicted_peak_load_pu": None,
            "note": "Switch times changed by the engineer.",
        }
    )


def _evenly_spaced(
    method: MethodName, situation: Situation, station: Station, wait_min: float
) -> Plan:
    """The simple methods differ only in the wait: the same wait between every two feeders."""
    steps = tuple(
        PlanStep(order=i + 1, feeder_id=feeder_id, switch_at_min=i * wait_min)
        for i, feeder_id in enumerate(switching_order(situation, station))
    )
    return Plan(
        method=method,
        situation=situation,
        steps=steps,
        mean_customer_wait_min=mean_customer_wait(station, steps),
    )
