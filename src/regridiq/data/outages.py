"""Find the load-shedding outages in the PRECON readings (build step 1).

After load_house, a minute with no reading is NaN, so an outage is a gap: a run of NaN
minutes. Not every gap is an outage, because a meter or its Wi-Fi can fail while the power
stays on. So a gap counts as an outage only when it has a plausible length and at least
three homes lose supply within the same 15 minutes ("rule A" in docs/DATA.md): load
shedding switches off many homes at once, a faulty meter only its own.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

from regridiq.data.runs import true_runs

GAP_COLUMNS = ("start", "end", "minutes")
OUTAGE_COLUMNS = ("house", "start", "end", "minutes")


@dataclass(frozen=True)
class OutageRules:
    """Which gaps count as outages. Settled in step 1 from the data (docs/DATA.md)."""

    min_minutes: int = 30  # shorter gaps are treated as meter hiccups
    max_minutes: int = 12 * 60  # longer gaps are treated as meter faults or empty homes
    min_homes: int = 3  # at least this many homes must lose supply together,
    within_min: int = 15  # their gaps starting within this many minutes


def find_gaps(usage: pd.Series) -> pd.DataFrame:
    """Runs of missing minutes in one house's readings (one row per minute).

    One row per gap with the columns in GAP_COLUMNS: start is the first missing minute, end
    the first minute with a reading again (when supply came back), minutes the difference.
    A gap at the very start or end of the data is only half seen, so it is left out.
    """
    starts, ends = true_runs(usage.isna().to_numpy())
    seen_whole = (starts > 0) & (ends < len(usage))
    starts, ends = starts[seen_whole], ends[seen_whole]
    return pd.DataFrame(
        {"start": usage.index[starts], "end": usage.index[ends], "minutes": ends - starts}
    )


def find_outages(houses: pd.DataFrame, rules: OutageRules | None = None) -> pd.DataFrame:
    """The gaps that look like load shedding, for every house (one column per house).

    One row per outage with the columns in OUTAGE_COLUMNS, in order of start.
    """
    rules = rules or OutageRules()
    gaps = pd.concat(
        [find_gaps(houses[house]).assign(house=house) for house in houses.columns],
        ignore_index=True,
    )
    plausible = gaps[gaps["minutes"].between(rules.min_minutes, rules.max_minutes)]
    plausible = plausible.sort_values(["start", "house"], ignore_index=True)
    together = _lost_supply_together(plausible, rules.min_homes, rules.within_min)
    return plausible[together].reset_index(drop=True)[list(OUTAGE_COLUMNS)]


def _lost_supply_together(
    gaps: pd.DataFrame, min_homes: int, within_min: int
) -> npt.NDArray[np.bool_]:
    """For each gap (sorted by start): does it start in a window of within_min minutes in
    which at least min_homes homes lose supply?

    Slide the window along the starts, putting its left edge on each start in turn. Whenever
    the window holds gaps from min_homes or more homes, all of them count.
    """
    starts = pd.DatetimeIndex(gaps["start"])
    homes = gaps["house"].to_numpy()
    window = pd.Timedelta(minutes=within_min)
    together = np.zeros(len(gaps), dtype=bool)
    for first in range(len(gaps)):
        after_window = starts.searchsorted(starts[first] + window, side="right")
        if len(set(homes[first:after_window])) >= min_homes:
            together[first:after_window] = True
    return together
