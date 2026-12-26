"""Lahore air temperature by hour (build step 1).

From Open-Meteo's historical weather API (data/raw/weather). Its CSV starts with two lines
about the place, then a blank line, then the table itself, with the columns "time" and
"temperature_2m (°C)". The REWD-P weather files are a second source to compare against.
"""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from regridiq.domain import PAKISTAN_TIME

TIME_COLUMN = "time"
TEMPERATURE_COLUMN = "temperature_2m (°C)"


def load_lahore_temperature(path: Path) -> pd.Series:
    """Hourly air temperature in °C, indexed by hour in Pakistan time.

    The place's line includes utc_offset_seconds, the offset the times are written in, so a
    file downloaded in another time zone is still read right.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    place = dict(zip(lines[0].split(","), lines[1].split(","), strict=True))
    written_in = timezone(timedelta(seconds=int(place["utc_offset_seconds"])))
    table_start = lines.index(f"{TIME_COLUMN},{TEMPERATURE_COLUMN}")
    table = pd.read_csv(io.StringIO("\n".join(lines[table_start:])))
    times = pd.DatetimeIndex(pd.to_datetime(table[TIME_COLUMN], format="%Y-%m-%dT%H:%M"))
    return pd.Series(
        table[TEMPERATURE_COLUMN].to_numpy(dtype=float),
        index=times.tz_localize(written_in).tz_convert(PAKISTAN_TIME),
        name="temperature_c",
    )


def temperature_at(temperatures: pd.Series, when: datetime) -> float:
    """The temperature at a moment, interpolated between the hourly readings."""
    moment = pd.Timestamp(when)
    if moment.tzinfo is None:
        raise ValueError(f"{when} has no time zone; give it in Pakistan time")
    first, last = temperatures.index[0], temperatures.index[-1]
    if not first <= moment <= last:
        raise ValueError(f"no temperature readings at {moment}: they run from {first} to {last}")
    hour = pd.Timedelta(hours=1)
    hours_in = np.asarray((temperatures.index - first) / hour, dtype=float)
    return float(np.interp((moment - first) / hour, hours_in, temperatures.to_numpy(dtype=float)))
