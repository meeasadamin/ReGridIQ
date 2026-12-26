"""Predict the surge with LightGBM, and the simple average it must beat (build step 4).

The test: error on later months, against the average surge for that outage length. Split
the data by time, never randomly: train on earlier months, test on later ones.

Each row of the events table is one outage at one home (or one simulated feeder of mixed
homes), with the features below and the measured peak multiple in the "peak" column.
"""

from __future__ import annotations

from pathlib import Path
from typing import Self

import numpy as np
import numpy.typing as npt
import pandas as pd

from regridiq.steps import NotBuiltYet

FEATURES: tuple[str, ...] = (
    "outage_min",  # how long the outage lasted
    "hour",  # hour of day when supply came back
    "month",
    "weekday",
    "ambient_c",  # air temperature when supply came back
    "load_before_kw",  # load in the hour before the outage, against the home's normal
)
TARGET = "peak"
TIME_COLUMN = "start"
# compare_with_average's table: one row per model ("bucket average", "LightGBM").
COMPARISON_COLUMNS = ("model", "mae", "events")


def time_split(events: pd.DataFrame, test_from: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Outages that started before test_from to train on, the rest to test on."""
    raise NotBuiltYet(4, "the train/test split by time")


class BucketMean:
    """The simple average to beat: the mean peak for each outage-length bucket."""

    def __init__(self, buckets_h: tuple[float, ...] = (0.5, 1, 2, 4, 8, 12)) -> None:
        self.buckets_h = buckets_h

    def fit(self, events: pd.DataFrame) -> Self:
        raise NotBuiltYet(4, "the bucket-average baseline")

    def predict(self, events: pd.DataFrame) -> npt.NDArray[np.float64]:
        raise NotBuiltYet(4, "the bucket-average baseline")


class SurgeModel:
    """A LightGBM regression of the peak multiple on FEATURES."""

    def fit(self, events: pd.DataFrame) -> Self:
        raise NotBuiltYet(4, "training the LightGBM surge model")

    def predict(self, events: pd.DataFrame) -> npt.NDArray[np.float64]:
        raise NotBuiltYet(4, "predicting with the LightGBM surge model")

    def save(self, path: Path) -> Path:
        """Save to artifacts/surge_model.txt for the app."""
        raise NotBuiltYet(4, "saving the surge model")

    @classmethod
    def load(cls, path: Path) -> Self:
        raise NotBuiltYet(4, "loading the surge model")


def compare_with_average(train: pd.DataFrame, test: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute error on the test months: the bucket average against LightGBM.

    Columns in COMPARISON_COLUMNS; "events" is the number of test events scored.
    """
    raise NotBuiltYet(4, "comparing LightGBM with the simple average")
