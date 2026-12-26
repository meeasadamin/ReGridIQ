"""Lahore air temperature by hour (build step 1).

From Open-Meteo's historical weather API (data/raw/weather). Its CSV starts with a few lines
about the location before the table itself, which has the columns "time" and
"temperature_2m (°C)". The REWD-P weather files are a second source to compare against.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from regridiq.steps import NotBuiltYet


def load_lahore_temperature(path: Path) -> pd.Series:
    """Hourly air temperature in °C, indexed by hour in Pakistan time."""
    raise NotBuiltYet(1, "reading the Lahore temperature history")


def temperature_at(temperatures: pd.Series, when: datetime) -> float:
    """The temperature at a moment, interpolated between the hourly readings."""
    raise NotBuiltYet(1, "looking up the temperature at a moment")
