"""Predict the surge with LightGBM, and the simple average it must beat (build step 4).

The test: error on later months, against the average surge for that outage length. Split
the data by time, never randomly: train on earlier months, test on later ones.

Each row of the events table is one shared outage: the homes that lost supply together in
one load shedding, read together like a small feeder (data.surge.shared_outage_events),
with the features below and the measured peak multiple in the "peak" column.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Self

import lightgbm as lgb
import numpy as np
import numpy.typing as npt
import pandas as pd

from regridiq.domain import SurgeForecast
from regridiq.surge.shape import add_margin

if TYPE_CHECKING:
    from regridiq.config import SurgeConfig
    from regridiq.domain import Situation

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


FloatArray = npt.NDArray[np.float64]


def time_split(events: pd.DataFrame, test_from: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Outages that started before test_from to train on, the rest to test on."""
    starts = events[TIME_COLUMN]
    cut = pd.Timestamp(test_from, tz=starts.dt.tz)
    later = starts >= cut
    return events[~later], events[later]


class BucketMean:
    """The simple average to beat: the mean peak for each outage-length bucket."""

    def __init__(self, buckets_h: tuple[float, ...] = (0.5, 1, 2, 4, 8, 12)) -> None:
        self.buckets_h = buckets_h
        self.means: FloatArray = np.array([])
        self.overall = float("nan")

    def fit(self, events: pd.DataFrame) -> Self:
        bucket = self._bucket(events)
        peaks = events[TARGET].to_numpy(dtype=float)
        self.overall = float(peaks.mean())
        # A bucket with no training outage takes the mean of them all.
        self.means = np.array(
            [
                peaks[bucket == b].mean() if (bucket == b).any() else self.overall
                for b in range(len(self.buckets_h) - 1)
            ]
        )
        return self

    def predict(self, events: pd.DataFrame) -> FloatArray:
        return self.means[self._bucket(events)]

    def _bucket(self, events: pd.DataFrame) -> npt.NDArray[np.intp]:
        """Which bucket each outage falls in: (low, high] hours, the first one also taking
        its low edge. Outages outside the edges go to the nearest bucket."""
        edges = np.asarray(self.buckets_h, dtype=float)[1:-1] * 60
        minutes = events["outage_min"].to_numpy(dtype=float)
        return np.searchsorted(edges, minutes, side="left")


class SurgeModel:
    """A LightGBM regression of the peak multiple on FEATURES."""

    def __init__(self, booster: lgb.Booster | None = None) -> None:
        self.booster = booster

    def fit(self, events: pd.DataFrame) -> Self:
        # Picked by hand, not searched. The error is scored as a mean absolute error, so the
        # model fits one ("l1"). A few hundred outages: small trees, at least 20 outages in a
        # leaf, and each tree sees 80% of the rows and features. A first look also tried
        # squared error on the test months, which did worse (docs/DATA.md).
        model = lgb.LGBMRegressor(
            objective="l1",
            n_estimators=300,
            learning_rate=0.03,
            num_leaves=7,
            min_child_samples=20,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            random_state=0,
            deterministic=True,
            force_row_wise=True,
            verbose=-1,
        )
        model.fit(events[list(FEATURES)], events[TARGET])
        self.booster = model.booster_
        return self

    def predict(self, events: pd.DataFrame) -> FloatArray:
        if self.booster is None:
            raise RuntimeError("Fit or load the surge model before predicting")
        return np.asarray(self.booster.predict(events[list(FEATURES)]), dtype=float)

    def save(self, path: Path) -> Path:
        """Save to artifacts/surge_model.txt for the app."""
        if self.booster is None:
            raise RuntimeError("Fit the surge model before saving it")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.booster.save_model(str(path))
        return path

    @classmethod
    def load(cls, path: Path) -> Self:
        return cls(lgb.Booster(model_file=str(path)))


def compare_with_average(train: pd.DataFrame, test: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute error on the test months: the bucket average against LightGBM.

    Columns in COMPARISON_COLUMNS; "events" is the number of test events scored.
    """
    peaks = test[TARGET].to_numpy(dtype=float)
    rows = [
        (name, float(np.abs(model.fit(train).predict(test) - peaks).mean()), len(test))
        for name, model in (("bucket average", BucketMean()), ("LightGBM", SurgeModel()))
    ]
    return pd.DataFrame(rows, columns=list(COMPARISON_COLUMNS))


class Lead(NamedTuple):
    """How much lower LightGBM's mean absolute error is than the average's, and how sure."""

    gain: float  # the average's error minus LightGBM's, on the test outages
    low: float  # 90% of resamples fall between low and high
    high: float
    share_won: float  # the share of resamples in which LightGBM's error is lower


def lead_over_average(
    peaks: npt.ArrayLike,
    average: npt.ArrayLike,
    model: npt.ArrayLike,
    *,
    resamples: int = 10_000,
    seed: int = 0,
) -> Lead:
    """LightGBM's lead, resampling the test outages with replacement: a few lucky outages
    could make a small lead, and resampling shows how much it moves."""
    peaks = np.asarray(peaks, dtype=float)
    gains = np.abs(np.asarray(average, dtype=float) - peaks) - np.abs(
        np.asarray(model, dtype=float) - peaks
    )
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(gains), size=(resamples, len(gains)))
    resampled = gains[picks].mean(axis=1)
    low, high = np.quantile(resampled, [0.05, 0.95])
    return Lead(
        gain=float(gains.mean()),
        low=float(low),
        high=float(high),
        share_won=float((resampled > 0).mean()),
    )


class ForecastError(NamedTuple):
    """How far off the forecasts are, as a share of the surge's excess (peak - 1): the
    spread that configs/simulation.yaml calls prediction_error."""

    small_groups: float  # on the test outages themselves, 3 to 19 homes each
    feeder: float  # left over on a feeder of feeder_homes homes


def forecast_errors(
    peaks: npt.ArrayLike,
    predicted: npt.ArrayLike,
    homes: npt.ArrayLike,
    *,
    feeder_homes: int,
) -> ForecastError:
    """The root mean squared error over the mean excess, for the test outages as they are
    and for a whole feeder.

    Part of each error is one home's noise, which shrinks as homes are added; part is the
    surge itself, which does not. A straight line through the squared errors against
    1 / homes splits the two: squared error = common + per_home / homes. A feeder of
    feeder_homes homes keeps common + per_home / feeder_homes. A common part below 0 (from
    noise) counts as 0.
    """
    peaks = np.asarray(peaks, dtype=float)
    squared = (np.asarray(predicted, dtype=float) - peaks) ** 2
    inverse = 1 / np.asarray(homes, dtype=float)
    design = np.column_stack([np.ones_like(inverse), inverse])
    common, per_home = np.linalg.lstsq(design, squared, rcond=None)[0]
    excess = float(np.mean(peaks - 1))
    return ForecastError(
        small_groups=float(np.sqrt(squared.mean())) / excess,
        feeder=float(np.sqrt(max(common, 0.0) + max(per_home, 0.0) / feeder_homes)) / excess,
    )


def situation_features(situation: Situation) -> pd.DataFrame:
    """The model's features for one situation. The load before the outage is not known in
    the app, so it is taken as normal (1.0)."""
    back = situation.restore_at
    row = {
        "outage_min": situation.outage_min,
        "hour": back.hour,
        "month": back.month,
        "weekday": back.weekday(),
        "ambient_c": situation.ambient_c,
        "load_before_kw": 1.0,
    }
    return pd.DataFrame([row], columns=list(FEATURES))


def model_forecast(
    situation: Situation, model: SurgeModel, surge: SurgeConfig, *, margin: float
) -> list[SurgeForecast]:
    """A forecast for every shed feeder from the model, plus the margin, with step 1's
    shape. The features describe the situation, not the feeder, so every shed feeder gets the
    same forecast. A peak below normal load counts as normal: no surge, never a dip.
    """
    peak = max(float(model.predict(situation_features(situation))[0]), 1.0)
    return [
        SurgeForecast(
            feeder_id=feeder_id,
            peak=peak,
            peak_with_margin=add_margin(peak, margin),
            hold_min=surge.hold_min,
            fade_min=surge.fade_min,
        )
        for feeder_id in situation.shed_feeders
    ]
