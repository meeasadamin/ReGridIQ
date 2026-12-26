"""Read the PRECON Lahore homes (build step 1).

PRECON has one year of minute-by-minute electricity use from 42 Lahore homes. The meters
switch off during an outage, so load shedding shows up as gaps in the readings.

Nobody has opened the files yet. Before writing this module, open one house file and the
metadata and check: the column names, the time zone, the units (kW?), and whether the
archives really hold houses 1-42 (the last two archive names overlap at house 31).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from regridiq.steps import NotBuiltYet

# To check on day 1 against a real file.
TIME_COLUMN = "Date_Time"
USAGE_COLUMN = "Usage_kW"


def find_house_files(precon_dir: Path) -> dict[str, Path]:
    """Map "House 1" ... "House 42" to their CSV files under data/raw/precon."""
    raise NotBuiltYet(1, "finding the PRECON house files")


def load_house(path: Path) -> pd.Series:
    """One house as kW per minute, on a complete minute index in Pakistan time.

    Minutes with no reading (the gaps) are NaN, so outages are easy to find.
    """
    raise NotBuiltYet(1, "reading a PRECON house file")


def load_metadata(path: Path) -> pd.DataFrame:
    """metadata.csv, one row per house, with tidy column names.

    The raw header has a typo with a space in it: "No_of _Water_Pumps".
    """
    raise NotBuiltYet(1, "reading the PRECON metadata")


def load_all(precon_dir: Path) -> pd.DataFrame:
    """All houses side by side: one column per house, one row per minute (NaN in gaps).

    Step 1 saves this to data/interim/precon.parquet so it is read from the archives only once.
    """
    raise NotBuiltYet(1, "reading all PRECON houses")


def house_profiles(houses: pd.DataFrame, months: tuple[int, ...] = (5, 6, 7, 8, 9)) -> pd.DataFrame:
    """The typical day of each house: mean kW for each hour 0-23, over the hot months.

    24 rows, one column per house. The station builder (step 2) mixes these to make feeders.
    Step 1 saves it to artifacts/house_profiles.parquet, which the app needs.
    """
    raise NotBuiltYet(1, "the typical daily profile of each house")


def load_house_profiles(path: Path) -> pd.DataFrame:
    """Read artifacts/house_profiles.parquet back."""
    raise NotBuiltYet(1, "loading the saved house profiles")
