"""Reading the Lahore data, finding the outages, measuring the surge (build step 1).

Done when: one chart shows load before and after outages. These tests use small made-up
data with a known answer; the last one checks the real PRECON data once it is prepared.
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from regridiq.data.outages import OUTAGE_COLUMNS, OutageRules, find_gaps, find_outages
from regridiq.data.precon import house_profiles, load_house
from regridiq.data.surge import (
    CURVE_COLUMNS,
    EVENT_COLUMNS,
    peak_ratio,
    surge_after_outages,
    surge_curve,
)
from regridiq.data.weather import load_lahore_temperature, temperature_at
from regridiq.domain import PAKISTAN_TIME

START = pd.Timestamp("2018-06-01 00:00", tz=PAKISTAN_TIME)


def minutes(n: int, start: pd.Timestamp = START) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=n, freq="min")


def with_gaps(n: int, gaps: list[tuple[int, int]], value: float = 1.0) -> pd.Series:
    """n minutes of a steady load, with readings missing from minute a up to (not incl.) b."""
    usage = pd.Series(value, index=minutes(n))
    for a, b in gaps:
        usage.iloc[a:b] = np.nan
    return usage


@pytest.mark.pending(step=1)
def test_a_house_file_becomes_kw_per_minute_with_gaps_as_nan(tmp_path):
    # Format to check against a real PRECON file on day 1 (precon.py: TIME_COLUMN, USAGE_COLUMN).
    path = tmp_path / "House1.csv"
    path.write_text(
        "Date_Time,Usage_kW\n"
        "2018-06-01 00:00:00,1.5\n"
        "2018-06-01 00:01:00,1.6\n"
        "2018-06-01 00:04:00,1.7\n",
        encoding="utf-8",
    )
    usage = load_house(path)
    assert len(usage) == 5
    assert usage.isna().tolist() == [False, False, True, True, False]
    assert usage.index[0].utcoffset() == timedelta(hours=5)


@pytest.mark.pending(step=1)
def test_gaps_are_found_with_the_minute_supply_returned():
    usage = with_gaps(1000, [(100, 160), (500, 530), (990, 1000)])
    gaps = find_gaps(usage)
    assert list(gaps.columns) == ["start", "end", "minutes"]
    assert gaps["start"].tolist() == [usage.index[100], usage.index[500]]
    assert gaps["end"].tolist() == [usage.index[160], usage.index[530]]
    assert gaps["minutes"].tolist() == [60, 30]  # the gap at the end has no end: left out


@pytest.mark.pending(step=1)
def test_only_gaps_of_a_plausible_length_count_as_outages():
    houses = pd.DataFrame(
        {
            "House 1": with_gaps(3000, [(100, 110), (500, 560)]),  # 10 min: a meter hiccup
            "House 2": with_gaps(3000, [(200, 1100)]),  # 15 hours: a fault or an empty home
        }
    )
    outages = find_outages(houses, OutageRules(min_minutes=30, max_minutes=12 * 60))
    assert list(outages.columns) == list(OUTAGE_COLUMNS)
    assert outages["house"].tolist() == ["House 1"]
    assert outages["minutes"].tolist() == [60]


def a_fortnight_with_one_surge() -> tuple[pd.DataFrame, pd.DataFrame]:
    """1 kW all day for 15 days; on day 8 an outage 18:00-20:00, then 2 kW for 20 minutes."""
    usage = pd.Series(1.0, index=minutes(15 * 24 * 60))
    off = START + pd.Timedelta(days=7, hours=18)
    back = off + pd.Timedelta(hours=2)
    usage[off : back - pd.Timedelta(minutes=1)] = np.nan
    usage[back : back + pd.Timedelta(minutes=19)] = 2.0
    houses = pd.DataFrame({"House 1": usage})
    outages = pd.DataFrame({"house": ["House 1"], "start": [off], "end": [back], "minutes": [120]})
    return houses, outages


@pytest.mark.pending(step=1)
def test_the_surge_is_load_over_the_same_homes_normal_load():
    houses, outages = a_fortnight_with_one_surge()
    events = surge_after_outages(houses, outages, window_min=120, baseline_days=7)
    assert list(events.columns) == list(EVENT_COLUMNS)
    assert len(events) == 120  # one row per minute after supply came back
    first = events.sort_values("minute").iloc[0]
    assert first["load_kw"] == pytest.approx(2.0)
    assert first["normal_kw"] == pytest.approx(1.0)


@pytest.mark.pending(step=1)
def test_the_surge_curve_peaks_at_twice_normal_then_returns_to_normal():
    houses, outages = a_fortnight_with_one_surge()
    curve = surge_curve(surge_after_outages(houses, outages))
    assert list(curve.columns) == list(CURVE_COLUMNS)
    assert peak_ratio(curve).max() == pytest.approx(2.0)
    later = curve[curve["minute"] >= 30]
    assert later["ratio"].to_numpy() == pytest.approx(1.0)
    assert curve["outages"].max() == 1


@pytest.mark.pending(step=1)
def test_a_typical_day_is_the_mean_for_each_hour_over_the_hot_months():
    june = minutes(2 * 24 * 60)
    january = minutes(24 * 60, pd.Timestamp("2018-01-10", tz=PAKISTAN_TIME))
    usage = pd.concat(
        [pd.Series(june.hour, index=june, dtype=float), pd.Series(100.0, index=january)]
    ).sort_index()
    profiles = house_profiles(pd.DataFrame({"House 1": usage}), months=(5, 6, 7, 8, 9))
    assert profiles.shape == (24, 1)
    assert profiles["House 1"].tolist() == pytest.approx([float(h) for h in range(24)])


@pytest.mark.pending(step=1)
def test_the_lahore_temperature_file_is_read_and_interpolated(tmp_path):
    # Open-Meteo's CSV: a few lines about the place, a blank line, then the table.
    path = tmp_path / "lahore.csv"
    path.write_text(
        "latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n"
        "31.5,74.375,214.0,18000,Asia/Karachi,GMT+5\n"
        "\n"
        "time,temperature_2m (°C)\n"
        "2018-06-01T00:00,30.0\n"
        "2018-06-01T01:00,32.0\n"
        "2018-06-01T02:00,31.0\n",
        encoding="utf-8",
    )
    temperatures = load_lahore_temperature(path)
    assert temperatures.tolist() == [30.0, 32.0, 31.0]
    assert temperatures.index[0].utcoffset() == timedelta(hours=5)
    half_past = datetime(2018, 6, 1, 0, 30, tzinfo=PAKISTAN_TIME)
    assert temperature_at(temperatures, half_past) == pytest.approx(31.0)


@pytest.mark.needs_data
def test_the_prepared_precon_data_has_42_homes_for_about_a_year():
    """Runs once `regridiq data prepare` has written data/interim/precon.parquet."""
    from regridiq.config import get_settings

    houses = pd.read_parquet(get_settings().interim_dir / "precon.parquet")
    assert houses.shape[1] == 42
    assert (houses.index.max() - houses.index.min()).days >= 300
