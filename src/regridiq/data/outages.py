"""Find the load-shedding outages in the PRECON readings (build step 1).

An outage shows up as a gap: minutes with no reading. Not every gap is an outage: a meter
can fault, or a house can be empty. The plan's backup: start from the published outage
analysis scripts (data/raw/outage_scripts, LGPL, read but do not copy) and ignore gaps with
no clear pattern. Patterns worth checking in step 1:

* load shedding in Lahore runs to a schedule, so outages tend to start near the hour and
  last whole hours;
* homes on the same feeder lose supply together, so many homes with a gap at the same
  time is a strong sign of an outage.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from regridiq.steps import NotBuiltYet

GAP_COLUMNS = ("start", "end", "minutes")
OUTAGE_COLUMNS = ("house", "start", "end", "minutes")


@dataclass(frozen=True)
class OutageRules:
    """Which gaps count as outages. Step 1 settles these values from the data."""

    min_minutes: int = 30  # shorter gaps are treated as meter hiccups
    max_minutes: int = 12 * 60  # longer gaps are treated as meter faults or empty homes


def find_gaps(usage: pd.Series) -> pd.DataFrame:
    """Runs of missing minutes in one house's readings.

    One row per gap with the columns in GAP_COLUMNS: start is the first missing minute, end
    the first minute with a reading again (when supply came back), minutes the difference.
    A gap that runs to the end of the data has no end, so it is left out.
    """
    raise NotBuiltYet(1, "finding gaps in the readings")


def find_outages(houses: pd.DataFrame, rules: OutageRules | None = None) -> pd.DataFrame:
    """The gaps that look like load shedding, for every house (one column per house).

    One row per outage with the columns in OUTAGE_COLUMNS.
    """
    raise NotBuiltYet(1, "deciding which gaps are outages")
