"""Surge prediction with LightGBM (build step 4). Done when: beats a simple average on later months.

The made-up events below have a surge that grows with the outage length and with the heat.
The bucket average sees only the outage length, so LightGBM should beat it.
"""

import numpy as np
import pandas as pd
import pytest

from regridiq.config import get_config
from regridiq.data.surge import shared_outage_events
from regridiq.domain import PAKISTAN_TIME, Situation
from regridiq.surge.predict import (
    COMPARISON_COLUMNS,
    FEATURES,
    TARGET,
    TIME_COLUMN,
    BucketMean,
    SurgeModel,
    compare_with_average,
    forecast_errors,
    lead_over_average,
    model_forecast,
    time_split,
)
from regridiq.surge.shape import add_margin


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


def test_each_shared_outage_is_one_row_for_its_homes_together():
    """Three homes draw 1 kW, lose supply together from 12:00 to 13:00, then draw 2 kW for
    an hour. A fourth home is never cut off and is not part of the outage."""
    minutes = pd.date_range("2018-06-01", periods=3 * 24 * 60, freq="min", tz=PAKISTAN_TIME)
    houses = pd.DataFrame(1.0, index=minutes, columns=[f"House {i}" for i in range(1, 5)])
    off = (minutes >= "2018-06-02 12:00+05:00") & (minutes < "2018-06-02 13:00+05:00")
    back = (minutes >= "2018-06-02 13:00+05:00") & (minutes < "2018-06-02 14:00+05:00")
    houses.loc[off, ["House 1", "House 2", "House 3"]] = np.nan
    houses.loc[back, ["House 1", "House 2", "House 3"]] = 2.0
    outages = pd.DataFrame(
        {
            "house": ["House 1", "House 2", "House 3"],
            "start": pd.to_datetime(["2018-06-02 12:00+05:00"] * 3),
            "end": pd.to_datetime(["2018-06-02 13:00+05:00"] * 3),
            "minutes": [60, 60, 60],
        }
    )
    hours = pd.date_range("2018-06-01", periods=72, freq="h", tz=PAKISTAN_TIME)
    temperatures = pd.Series(35.0, index=hours)

    events = shared_outage_events(houses, outages, temperatures, hold_min=12, fade_min=170)

    assert len(events) == 1
    event = events.iloc[0]
    assert event["homes"] == 3
    assert event["outage_min"] == 60
    assert (event["hour"], event["month"]) == (13, 6)
    assert event["ambient_c"] == pytest.approx(35.0)
    assert event["load_before_kw"] == pytest.approx(1.0)  # a normal hour before the outage
    assert event["first_hour"] == pytest.approx(2.0)  # twice the normal load, minutes 3 to 59
    # The first hour's surge read as a peak: the shape holds 12 minutes, then fades over
    # 170, so minutes 3 to 59 hold on average this share of the peak's excess.
    minute = np.arange(3, 60)
    share = np.where(minute <= 12, 1.0, 1 - (minute - 12) / 170).mean()
    assert event[TARGET] == pytest.approx(1 + 1.0 / share)


def test_the_error_at_feeder_size_leaves_out_the_noise_of_single_homes():
    """Squared errors of 0.01 + 0.3 / homes: 0.01 stays however many homes there are."""
    homes = np.repeat([3, 5, 10, 19], 50)
    errors = np.sqrt(0.01 + 0.3 / homes) * np.tile([1.0, -1.0], 100)
    peaks = np.full(len(homes), 1.5)
    result = forecast_errors(peaks, peaks + errors, homes, feeder_homes=800)
    assert result.small_groups == pytest.approx(np.sqrt(np.mean(errors**2)) / 0.5)
    assert result.feeder == pytest.approx(np.sqrt(0.01 + 0.3 / 800) / 0.5)


def test_the_app_forecasts_every_shed_feeder_with_the_model(events):
    model = SurgeModel().fit(events)
    situation = Situation(
        restore_at=pd.Timestamp("2026-06-15 21:00", tz=PAKISTAN_TIME).to_pydatetime(),
        outage_min=180,
        ambient_c=40,
        shed_feeders=(2, 5, 7),
    )
    surge = get_config().surge
    forecasts = model_forecast(situation, model, surge, margin=0.2)
    assert [f.feeder_id for f in forecasts] == [2, 5, 7]
    features = pd.DataFrame(
        [
            {
                "outage_min": 180,
                "hour": 21,
                "month": 6,
                "weekday": 0,
                "ambient_c": 40,
                "load_before_kw": 1.0,
            }
        ]
    )
    expected = max(float(model.predict(features)[0]), 1.0)
    for forecast in forecasts:
        assert forecast.peak == pytest.approx(expected)
        assert forecast.peak_with_margin == pytest.approx(add_margin(expected, 0.2))
        assert (forecast.hold_min, forecast.fade_min) == (surge.hold_min, surge.fade_min)


def test_the_lead_over_the_average_comes_with_how_sure_it_is():
    rng = np.random.default_rng(0)
    peaks = 1.5 + rng.normal(0, 0.2, 100)
    average = peaks + 0.2 * rng.choice([-1, 1], 100)  # always 0.2 off
    model = peaks + 0.1 * rng.choice([-1, 1], 100)  # always 0.1 off
    lead = lead_over_average(peaks, average, model, resamples=2000, seed=1)
    assert lead.gain == pytest.approx(0.1)
    assert lead.low == pytest.approx(0.1)
    assert lead.high == pytest.approx(0.1)
    assert lead.share_won == 1.0

    coin = rng.choice([0.1, 0.3], 100)  # sometimes better, sometimes worse, at random
    tie = lead_over_average(peaks, peaks + 0.2, peaks + coin, resamples=2000, seed=1)
    assert tie.low < 0 < tie.high
    assert 0.05 < tie.share_won < 0.95
