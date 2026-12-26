"""Measure the real surge after outages on the Lahore homes (build step 1).

The surge is the load after supply comes back, divided by the load the same home would
normally draw at that time of day. One home is noisy, so the curve uses a ratio of sums:
the total load after restoration over the total normal load, across all the outages in a
bucket. That is what a feeder full of homes would see.

Step 1's checkpoint reads the peak of this curve after long outages:
about 1.5 times or more: model normal stations; less: model busier stations (75-88% loaded).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from regridiq.steps import NotBuiltYet

OUTAGE_BUCKETS_H = (0.5, 1, 2, 4, 8, 12)  # bucket edges in hours: 0.5-1 h, 1-2 h, ...
EVENT_COLUMNS = ("house", "outage_start", "outage_min", "minute", "load_kw", "normal_kw")
CURVE_COLUMNS = ("outage_bucket", "minute", "ratio", "outages")


def surge_after_outages(
    houses: pd.DataFrame,
    outages: pd.DataFrame,
    *,
    window_min: int = 120,
    baseline_days: int = 7,
) -> pd.DataFrame:
    """Load and normal load, minute by minute, after each outage.

    Normal load is the same home's median load at the same minute of the day over the
    baseline_days before and after, leaving out minutes with no reading. One row per outage
    and minute after restoration, with the columns in EVENT_COLUMNS.
    """
    raise NotBuiltYet(1, "measuring the load after each outage")


def surge_curve(events: pd.DataFrame, buckets_h: tuple[float, ...] = OUTAGE_BUCKETS_H) -> pd.DataFrame:
    """The surge curve: ratio of summed load to summed normal load, per bucket and minute.

    Columns in CURVE_COLUMNS; "outages" counts the outages behind each point.
    """
    raise NotBuiltYet(1, "averaging the surge curve")


def peak_ratio(curve: pd.DataFrame) -> pd.Series:
    """The highest ratio in each outage-length bucket: the number step 1's checkpoint reads."""
    raise NotBuiltYet(1, "reading the surge peak")


def plot_surge_chart(houses: pd.DataFrame, outages: pd.DataFrame, path: Path) -> Path:
    """The step 1 chart: load before and after outages, against normal load.

    Saved to results/surge_chart.png and shown on the app's Surge page.
    """
    raise NotBuiltYet(1, "the chart of load before and after outages")


def load_surge_curve(path: Path) -> pd.DataFrame:
    """Read artifacts/surge_curve.csv back, for the app."""
    raise NotBuiltYet(1, "loading the saved surge curve")
