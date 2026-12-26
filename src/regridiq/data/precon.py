"""Read the PRECON Lahore homes (build step 1).

PRECON has about a year of minute-by-minute electricity use from 41 Lahore homes (houses
1-34 and 36-42; House31.csv is in two archives, identically). The times are Pakistan time.

The published files have no missing minutes: an outage was filled in by repeating the last
reading until supply returned. So load shedding shows up as flat stretches, which this
module turns back into gaps (NaN). docs/DATA.md has what the files hold.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from regridiq.data.runs import true_runs
from regridiq.domain import PAKISTAN_TIME

# Checked against the real files on 26 Dec 2026.
TIME_COLUMN = "Date_Time"
USAGE_COLUMN = "Usage_kW"
# A reading repeated unchanged in this many following minutes or more was copied forward to
# fill a gap. Shorter repeats are common in real readings (docs/DATA.md).
COPIED_FROM_MINUTES = 5
HOT_MONTHS = (5, 6, 7, 8, 9)  # May to September


def find_house_files(precon_dir: Path) -> dict[str, Path]:
    """Map "House 1" ... "House 42" (no House 35) to their CSV files under data/raw/precon.

    Each archive unpacks into its own folder. House31.csv is in two of them with the same
    contents, so each house is taken once.
    """
    files: dict[str, Path] = {}
    for path in sorted(precon_dir.glob("*/House*.csv")):
        match = re.fullmatch(r"House(\d+)", path.stem)
        if match:
            files.setdefault(f"House {int(match[1])}", path)
    return dict(sorted(files.items(), key=lambda item: int(item[0].removeprefix("House "))))


def load_house(path: Path) -> pd.Series:
    """One house as kW per minute, on a complete minute index in Pakistan time.

    Minutes with no reading are NaN: rows missing from the file, and readings copied forward
    over an outage. So outages are easy to find.
    """
    table = pd.read_csv(path, usecols=[TIME_COLUMN, USAGE_COLUMN])
    times = pd.DatetimeIndex(pd.to_datetime(table[TIME_COLUMN], format="%Y-%m-%d %H:%M:%S"))
    usage = pd.Series(
        table[USAGE_COLUMN].to_numpy(dtype=float), index=times.tz_localize(PAKISTAN_TIME)
    )
    every_minute = pd.date_range(usage.index.min(), usage.index.max(), freq="min")
    return _blank_copied_readings(usage.reindex(every_minute))


def _blank_copied_readings(usage: pd.Series) -> pd.Series:
    """Set to NaN the readings that were copied forward to fill a gap.

    A non-zero reading repeated unchanged in COPIED_FROM_MINUTES or more following minutes:
    the copies become NaN, the first reading is real and stays. Zeros stay too, because a
    meter that is switched off really reads 0.
    """
    values = usage.to_numpy(dtype=float, copy=True)
    same_as_before = np.zeros(len(values), dtype=bool)
    same_as_before[1:] = (values[1:] == values[:-1]) & (values[1:] != 0)
    for start, end in zip(*true_runs(same_as_before), strict=True):
        if end - start >= COPIED_FROM_MINUTES:
            values[start:end] = np.nan
    return pd.Series(values, index=usage.index)


def load_metadata(path: Path) -> pd.DataFrame:
    """metadata.csv, one row per house ("House 1" ...), with tidy column names.

    Names become lower case with single underscores. That also fixes the raw header's typo
    with a space in it: "No_of _Water_Pumps" becomes "no_of_water_pumps".
    """
    table = pd.read_csv(path)
    table.columns = [re.sub(r"[\s_]+", "_", name.strip()).lower() for name in table.columns]
    return table.rename(columns={"website_name": "house"}).set_index("house")


def load_all(precon_dir: Path) -> pd.DataFrame:
    """All houses side by side: one column per house, one row per minute (NaN in gaps).

    The homes start and stop on different days, so a home's column is NaN outside its own
    dates. The readings have four digits, so float32 holds them and halves the memory.
    Step 1 saves this to data/interim/precon.parquet so it is read from the archives only once.
    """
    files = find_house_files(precon_dir)
    if not files:
        raise FileNotFoundError(
            f"No PRECON house files under {precon_dir}: run `regridiq data download`"
        )
    return pd.DataFrame(
        {house: load_house(path).astype("float32") for house, path in files.items()}
    )


def house_profiles(houses: pd.DataFrame, months: tuple[int, ...] = HOT_MONTHS) -> pd.DataFrame:
    """The typical day of each house: mean kW for each hour 0-23, over the hot months.

    24 rows, one column per house. The station builder (step 2) mixes these to make feeders.
    Step 1 saves it to artifacts/house_profiles.parquet, which the app needs.
    """
    hot = houses[houses.index.month.isin(months)]
    profiles = hot.groupby(hot.index.hour).mean()
    profiles.index.name = "hour"
    return profiles


def load_house_profiles(path: Path) -> pd.DataFrame:
    """Read artifacts/house_profiles.parquet back."""
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: run `regridiq data prepare` (build step 1)")
    return pd.read_parquet(path)
