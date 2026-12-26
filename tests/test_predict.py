"""Surge prediction with LightGBM (build step 4). Done when: beats a simple average on later months.

The made-up events below have a surge that grows with the outage length and with the heat.
The bucket average sees only the outage length, so LightGBM should beat it.
"""

import numpy as np
import pandas as pd
import pytest

from regridiq.surge.predict import (
    COMPARISON_COLUMNS,
    FEATURES,
    TARGET,
    TIME_COLUMN,
    BucketMean,
    SurgeModel,
    compare_with_average,
    time_split,
)

pytestmark = pytest.mark.pending(step=4)


@pytest.fixture
def events() -> pd.DataFrame:
    rng = np.random.default_rng(4)
    n = 600
    start = pd.Timestamp("2018-06-01", tz="Asia/Karachi") + pd.to_timedelta(
        rng.uniform(0, 365, n), unit="D"
    )
    outage_min = rng.uniform(30, 600, n)
    ambient_c = rng.uniform(15, 47, n)
    peak = 1 + 0.15 * np.minimum(outage_min / 60, 4) + 0.03 * np.clip(ambient_c - 30, 0, None)
    frame = pd.DataFrame(
        {
            TIME_COLUMN: start,
            "outage_min": outage_min,
            "hour": start.hour,
            "month": start.month,
            "weekday": start.day_of_week,
            "ambient_c": ambient_c,
            "load_before_kw": rng.uniform(0.5, 3.0, n),
            TARGET: peak + rng.normal(0, 0.03, n),
        }
    )
    return frame.sort_values(TIME_COLUMN, ignore_index=True)


def test_the_split_is_by_time_not_at_random(events):
    train, test = time_split(events, "2019-03-01")
    cut = pd.Timestamp("2019-03-01", tz="Asia/Karachi")
    assert (train[TIME_COLUMN] < cut).all()
    assert (test[TIME_COLUMN] >= cut).all()
    assert len(train) + len(test) == len(events)


def test_the_bucket_average_is_the_mean_peak_of_each_outage_length():
    train = pd.DataFrame({"outage_min": [40, 50, 200, 220], TARGET: [1.1, 1.3, 1.8, 2.0]})
    model = BucketMean(buckets_h=(0.5, 1, 2, 4)).fit(train)
    assert model.predict(pd.DataFrame({"outage_min": [45, 210]})) == pytest.approx([1.2, 1.9])


def test_lightgbm_beats_the_bucket_average_on_later_months(events):
    train, test = time_split(events, "2019-03-01")
    table = compare_with_average(train, test)
    assert list(table.columns) == list(COMPARISON_COLUMNS)
    mae = table.set_index("model")["mae"]
    assert mae["LightGBM"] < mae["bucket average"]


def test_the_model_uses_only_the_listed_features(events):
    model = SurgeModel().fit(events)
    shuffled = events.copy()
    shuffled[TIME_COLUMN] = shuffled[TIME_COLUMN].sample(frac=1, random_state=0).to_numpy()
    np.testing.assert_allclose(
        model.predict(events[list(FEATURES)]), model.predict(shuffled[list(FEATURES)])
    )


def test_a_saved_model_predicts_the_same(events, tmp_path):
    model = SurgeModel().fit(events)
    loaded = SurgeModel.load(model.save(tmp_path / "surge_model.txt"))
    np.testing.assert_allclose(loaded.predict(events), model.predict(events))
