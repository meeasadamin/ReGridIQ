"""The three simpler methods, and what all methods share (build step 3).

* All at once: every shed feeder at minute 0.
* One fixed delay: the same wait between every two feeders (tuned; the plan's was 15 min).
* Lookup table: a wait that depends on the outage length and the temperature (tuned).

All methods switch feeders in the same order, so the comparison is about timing alone:
pinned feeders first, in the order given, then the rest by customers, most first.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from regridiq.domain import Plan, PlanStep, Situation, Station
from regridiq.steps import NotBuiltYet


@dataclass(frozen=True)
class LookupTable:
    """One wait per (outage length, temperature) cell, tuned in step 3.

    The edges come from configs/simulation.yaml (lookup_bins); waits_min has one row per
    outage-length cell (len(outage_edges_h) + 1) and one column per temperature cell.
    """

    outage_edges_h: tuple[float, ...]
    ambient_edges_c: tuple[float, ...]
    waits_min: tuple[tuple[float, ...], ...]

    def wait_for(self, outage_h: float, ambient_c: float) -> float:
        raise NotBuiltYet(3, "looking up the wait in the table")


def switching_order(situation: Situation, station: Station) -> list[int]:
    """Pinned feeders first, in the order given, then the rest by customers, most first."""
    raise NotBuiltYet(3, "the switching order")


def mean_customer_wait(station: Station, steps: Sequence[PlanStep]) -> float:
    """The average customer's wait in minutes: each feeder's switch time, weighted by customers."""
    raise NotBuiltYet(3, "the average customer wait")


def all_at_once(situation: Situation, station: Station) -> Plan:
    raise NotBuiltYet(3, "the all-at-once method")


def fixed_delay(situation: Situation, station: Station, delay_min: float) -> Plan:
    raise NotBuiltYet(3, "the fixed-delay method")


def lookup_table(situation: Situation, station: Station, table: LookupTable) -> Plan:
    raise NotBuiltYet(3, "the lookup-table method")
