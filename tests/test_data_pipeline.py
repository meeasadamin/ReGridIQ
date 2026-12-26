"""Reading the Lahore data, finding the outages, measuring the surge (build step 1).

Done when: one chart shows load before and after outages. These tests use small made-up
data with a known answer; the last one checks the real PRECON data once it is prepared.
"""

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from regridiq import pipelines
from regridiq.config import Settings
from regridiq.data.outages import OUTAGE_COLUMNS, OutageRules, find_gaps, find_outages
from regridiq.data.precon import house_profiles, load_all, load_house, load_metadata
from regridiq.data.surge import (
    CURVE_COLUMNS,
    EVENT_COLUMNS,
    control_ratio,
    fit_shape,
    peak_ratio,
    plot_surge_chart,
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


def write_house(path: Path, readings: list[float], start: str = "2018-06-01 00:00:00") -> Path:
    """A house file in PRECON's format: quoted names, then one row per minute."""
    times = pd.date_range(start, periods=len(readings), freq="min")
    rows = [f'"{t:%Y-%m-%d %H:%M:%S}",{kw},0.01' for t, kw in zip(times, readings, strict=True)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(['"Date_Time","Usage_kW","AC_DR_kW"', *rows]) + "\n", "utf-8")
    return path


def write_weather(path: Path, rows: list[str], utc_offset_s: int = 18000) -> Path:
    """Open-Meteo's CSV: a few lines about the place, a blank line, then the table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n"
        f"31.5,74.375,214.0,{utc_offset_s},Asia/Karachi,GMT+5\n"
        "\n"
        "time,temperature_2m (°C)\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )
    return path


# --- Reading the homes ---------------------------------------------------------------


def test_a_house_file_becomes_kw_per_minute_with_gaps_as_nan(tmp_path):
    # The real format (checked 26 Dec 2026), with the minutes 00:02 and 00:03 left out.
    path = tmp_path / "House1.csv"
    path.write_text(
        '"Date_Time","Usage_kW","AC_DR_kW"\n'
        '"2018-06-01 00:00:00",1.5,6e-04\n'
        '"2018-06-01 00:01:00",1.6,6e-04\n'
        '"2018-06-01 00:04:00",1.7,6e-04\n',
        encoding="utf-8",
    )
    usage = load_house(path)
    assert len(usage) == 5
    assert usage.isna().tolist() == [False, False, True, True, False]
    assert usage.index[0].utcoffset() == timedelta(hours=5)


def test_a_reading_copied_forward_over_an_outage_becomes_nan(tmp_path):
    # PRECON fills an outage by repeating the last reading until supply returns (docs/DATA.md).
    readings = [1.5, 1.6, 1.6, 1.6, 1.6, 1.6, 1.6, 1.7, 1.7, *[0.0] * 7, 0.8]
    usage = load_house(write_house(tmp_path / "House1.csv", readings))
    # 1.6 is read once and copied 5 times; 1.7 twice running is a real steady minute; and a
    # meter switched off reads 0, which stays a reading.
    assert usage.isna().tolist() == [False, False, *[True] * 5, False, False, *[False] * 8]
    assert usage.iloc[1] == pytest.approx(1.6)
    assert usage.iloc[9:16].tolist() == [0.0] * 7


def test_all_homes_side_by_side_each_once_in_house_order(tmp_path):
    write_house(tmp_path / "precon-house-1-10" / "House2.csv", [1.0, 1.1])
    write_house(
        tmp_path / "precon-house-1-10" / "House10.csv", [2.0, 2.1, 2.2], "2018-06-01 00:01:00"
    )
    # The same file again in the next archive, as House31.csv is in PRECON.
    write_house(
        tmp_path / "precon-house-10-12" / "House10.csv", [2.0, 2.1, 2.2], "2018-06-01 00:01:00"
    )
    houses = load_all(tmp_path)
    assert houses.columns.tolist() == ["House 2", "House 10"]
    assert houses["House 2"].isna().tolist() == [False, False, True, True]
    assert houses["House 10"].isna().tolist() == [True, False, False, False]
    assert houses.loc[houses.index[1], "House 10"] == pytest.approx(2.0)


def test_the_metadata_has_tidy_column_names_and_one_row_per_house(tmp_path):
    path = tmp_path / "metadata.csv"
    path.write_text(
        "Website Name,No_of_ACs,No_of _Water_Pumps\nHouse 1,3,2\nHouse 2,4,1\n", encoding="utf-8"
    )
    metadata = load_metadata(path)
    assert metadata.loc["House 2", "no_of_acs"] == 4
    assert metadata.loc["House 1", "no_of_water_pumps"] == 2


# --- Finding the outages ---------------------------------------------------------------


def test_gaps_are_found_with_the_minute_supply_returned():
    usage = with_gaps(1000, [(0, 20), (100, 160), (500, 530), (990, 1000)])
    gaps = find_gaps(usage)
    assert list(gaps.columns) == ["start", "end", "minutes"]
    assert gaps["start"].tolist() == [usage.index[100], usage.index[500]]
    assert gaps["end"].tolist() == [usage.index[160], usage.index[530]]
    # The gaps at the very start and end are only half seen, so their length is unknown.
    assert gaps["minutes"].tolist() == [60, 30]


def test_only_gaps_of_a_plausible_length_count_as_outages():
    houses = pd.DataFrame(
        {
            "House 1": with_gaps(3000, [(100, 110), (500, 560)]),  # 10 min: a meter hiccup
            "House 2": with_gaps(3000, [(200, 1100)]),  # 15 hours: a fault or an empty home
        }
    )
    rules = OutageRules(min_minutes=30, max_minutes=12 * 60, min_homes=1)  # length only
    outages = find_outages(houses, rules)
    assert list(outages.columns) == list(OUTAGE_COLUMNS)
    assert outages["house"].tolist() == ["House 1"]
    assert outages["minutes"].tolist() == [60]


def test_an_outage_counts_only_when_3_homes_lose_supply_within_the_same_15_minutes():
    houses = pd.DataFrame(
        {
            "House 1": with_gaps(3000, [(100, 160), (2000, 2060)]),
            "House 2": with_gaps(3000, [(105, 165), (2010, 2070)]),
            "House 3": with_gaps(3000, [(112, 172)]),
            "House 4": with_gaps(3000, [(1000, 1060)]),  # alone: a meter or Wi-Fi fault
            "House 5": with_gaps(3000, [(2020, 2080)]),  # 3 homes, but spread over 20 minutes
        }
    )
    outages = find_outages(houses, OutageRules(min_homes=3, within_min=15))
    assert outages["house"].tolist() == ["House 1", "House 2", "House 3"]
    assert outages["start"].tolist() == [houses.index[i] for i in (100, 105, 112)]


# --- Measuring the surge ---------------------------------------------------------------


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


def test_the_surge_is_load_over_the_same_homes_normal_load():
    houses, outages = a_fortnight_with_one_surge()
    events = surge_after_outages(houses, outages, window_min=120, baseline_days=7)
    assert list(events.columns) == list(EVENT_COLUMNS)
    assert len(events) == 120  # one row per minute after supply came back
    first = events.sort_values("minute").iloc[0]
    assert first["load_kw"] == pytest.approx(2.0)
    assert first["normal_kw"] == pytest.approx(1.0)


def test_normal_load_leaves_out_the_hours_after_the_homes_other_outages():
    # Load shedding at 18:00-20:00 on days 0 to 10, each time followed by 20 minutes at 2 kW.
    usage = pd.Series(1.0, index=minutes(15 * 24 * 60))
    for day in range(11):
        off = START + pd.Timedelta(days=day, hours=18)
        back = off + pd.Timedelta(hours=2)
        usage[off : back - pd.Timedelta(minutes=1)] = np.nan
        usage[back : back + pd.Timedelta(minutes=19)] = 2.0
    houses = pd.DataFrame({"House 1": usage})
    off = START + pd.Timedelta(days=7, hours=18)
    outages = pd.DataFrame(
        {
            "house": ["House 1"],
            "start": [off],
            "end": [off + pd.Timedelta(hours=2)],
            "minutes": [120],
        }
    )
    events = surge_after_outages(houses, outages, window_min=120, baseline_days=7)
    first = events.sort_values("minute").iloc[0]
    # On 10 of the 14 nearby days this minute is also just after an outage (2 kW). Only
    # days 11 to 14 show the home's settled load.
    assert first["normal_kw"] == pytest.approx(1.0)


def test_normal_load_is_the_average_of_the_nearby_days_not_the_median():
    # The curve adds homes up, as a feeder does, and a feeder draws the sum of its homes'
    # average loads. A home's load is skewed (long quiet spells, short bursts), so its median
    # sits below its average, and a median would show a surge where there is none.
    # Here the home draws 3 kW at this time on 4 of the 14 nearby days and 1 kW on the rest.
    usage = pd.Series(1.0, index=minutes(15 * 24 * 60))
    for day in (1, 4, 10, 13):
        busy = START + pd.Timedelta(days=day, hours=20)
        usage[busy : busy + pd.Timedelta(minutes=119)] = 3.0
    off = START + pd.Timedelta(days=7, hours=18)
    back = off + pd.Timedelta(hours=2)
    usage[off : back - pd.Timedelta(minutes=1)] = np.nan
    houses = pd.DataFrame({"House 1": usage})
    outages = pd.DataFrame({"house": ["House 1"], "start": [off], "end": [back], "minutes": [120]})
    events = surge_after_outages(houses, outages, window_min=120, baseline_days=7)
    assert events["normal_kw"].to_numpy() == pytest.approx((10 * 1.0 + 4 * 3.0) / 14)


def test_the_control_check_reads_load_over_normal_at_the_same_time_3_days_later():
    # A check of normal load itself: at the same time on a day with no outage, load over
    # normal should be about 1. Here that evening (day 10, 20:00) the home draws 1.2 kW.
    houses, outages = a_fortnight_with_one_surge()
    control = START + pd.Timedelta(days=10, hours=20)
    houses.loc[control : control + pd.Timedelta(minutes=119), "House 1"] = 1.2
    assert control_ratio(houses, outages) == pytest.approx(1.2)


def test_the_surge_curve_peaks_at_twice_normal_then_returns_to_normal():
    houses, outages = a_fortnight_with_one_surge()
    curve = surge_curve(surge_after_outages(houses, outages))
    assert list(curve.columns) == list(CURVE_COLUMNS)
    assert peak_ratio(curve).max() == pytest.approx(2.0)
    later = curve[curve["minute"] >= 30]
    assert later["ratio"].to_numpy() == pytest.approx(1.0)
    assert curve["outages"].max() == 1


def test_the_curve_is_a_ratio_of_sums_and_one_hour_blocks_share_a_bucket():
    # In the data an hour of load shedding lasts 59 to 64 minutes: one bucket, not two.
    events = pd.DataFrame(
        {
            "house": ["House 1", "House 2"],
            "outage_start": [START, START],
            "outage_min": [59, 64],
            "minute": [0, 0],
            "load_kw": [3.0, 1.0],
            "normal_kw": [1.0, 3.0],
        }
    )
    curve = surge_curve(events)
    assert curve["outages"].tolist() == [2]
    assert curve["ratio"].tolist() == pytest.approx(
        [1.0]
    )  # (3 + 1) / (1 + 3), not the mean of 3 and 1/3


def test_the_plans_surge_shape_is_fitted_to_a_measured_curve():
    # Peak 1.6 for 10 minutes, then a straight fade to 1 over 120 minutes. The first three
    # minutes (the partly powered minute and the ramp up) are left out of the fit.
    minutes = np.arange(120)
    ratio = np.where(minutes < 10, 1.6, np.maximum(1.0, 1.6 - 0.6 * (minutes - 10) / 120))
    ratio[:3] = [0.05, 0.5, 1.1]
    assert fit_shape(pd.Series(ratio, index=minutes)) == (pytest.approx(1.6), 10, 120)


def test_there_is_no_shape_to_fit_without_a_curve():
    assert fit_shape(pd.Series(dtype=float)) is None


def test_the_chart_is_saved_as_a_png(tmp_path):
    houses, outages = a_fortnight_with_one_surge()
    path = plot_surge_chart(houses, outages, tmp_path / "results" / "surge_chart.png")
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


# --- Weather ---------------------------------------------------------------------------


def test_the_lahore_temperature_file_is_read_and_interpolated(tmp_path):
    rows = ["2018-06-01T00:00,30.0", "2018-06-01T01:00,32.0", "2018-06-01T02:00,31.0"]
    temperatures = load_lahore_temperature(write_weather(tmp_path / "lahore.csv", rows))
    assert temperatures.tolist() == [30.0, 32.0, 31.0]
    assert temperatures.index[0].utcoffset() == timedelta(hours=5)
    half_past = datetime(2018, 6, 1, 0, 30, tzinfo=PAKISTAN_TIME)
    assert temperature_at(temperatures, half_past) == pytest.approx(31.0)


def test_temperatures_in_another_time_zone_are_moved_to_pakistan_time(tmp_path):
    path = write_weather(tmp_path / "lahore.csv", ["2018-06-01T00:00,30.0"], utc_offset_s=0)
    temperatures = load_lahore_temperature(path)
    assert temperatures.index[0] == pd.Timestamp("2018-06-01 05:00", tz=PAKISTAN_TIME)


def test_there_is_no_temperature_outside_the_readings(tmp_path):
    rows = ["2018-06-01T00:00,30.0", "2018-06-01T01:00,32.0"]
    temperatures = load_lahore_temperature(write_weather(tmp_path / "lahore.csv", rows))
    with pytest.raises(ValueError, match="no temperature"):
        temperature_at(temperatures, datetime(2018, 6, 1, 3, 0, tzinfo=PAKISTAN_TIME))


# --- Typical days and the whole step ---------------------------------------------------


def test_a_typical_day_is_the_mean_for_each_hour_over_the_hot_months():
    june = minutes(2 * 24 * 60)
    january = minutes(24 * 60, pd.Timestamp("2018-01-10", tz=PAKISTAN_TIME))
    usage = pd.concat(
        [pd.Series(june.hour, index=june, dtype=float), pd.Series(100.0, index=january)]
    ).sort_index()
    profiles = house_profiles(pd.DataFrame({"House 1": usage}), months=(5, 6, 7, 8, 9))
    assert profiles.shape == (24, 1)
    assert profiles["House 1"].tolist() == pytest.approx([float(h) for h in range(24)])


def test_prepare_then_measure_writes_the_step_1_files(tmp_path):
    """Three homes, four days, one shared one-hour outage on day 2, then double load."""
    settings = Settings(root_dir=tmp_path, _env_file=None)
    precon_dir = settings.raw_dir / "precon"
    day = 24 * 60
    off, back = 2 * day + 12 * 60, 2 * day + 13 * 60  # 12:00 to 13:00 on day 2
    for house in (1, 2, 3):
        # A load that changes every minute and repeats every day, as no real meter is flat.
        readings = [1.0 + 0.01 * (minute % 10) for minute in range(4 * day)]
        readings[off:back] = [readings[off - 1]] * (back - off)  # copied forward, as in PRECON
        for minute in range(back, back + 10):
            readings[minute] *= 2
        write_house(precon_dir / "precon-house-1-10" / f"House{house}.csv", readings)
    (precon_dir / "metadata.csv").write_text(
        "Website Name,No_of_ACs\nHouse 1,1\nHouse 2,2\nHouse 3,3\n", encoding="utf-8"
    )
    write_weather(
        settings.raw_dir / "weather" / "lahore_temperature_2018_2019.csv", ["2018-06-01T00:00,30.0"]
    )

    written = pipelines.prepare_data(settings)
    report = pipelines.measure_surge(settings)

    assert settings.interim_dir / "precon.parquet" in written
    assert settings.artifacts_dir / "house_profiles.parquet" in written
    assert (settings.artifacts_dir / "surge_curve.csv").exists()
    assert (settings.results_dir / "surge_chart.png").exists()
    assert report.outages == 3
    assert report.peaks["30-75 min"] == pytest.approx(2.0)
    count, shape = report.shapes["up to 2 h"]  # a June outage of one hour
    assert count == 3
    assert shape is not None
    assert report.shapes["over 2 h"] == (0, None)


@pytest.mark.needs_data
def test_the_prepared_precon_data_has_41_homes_for_about_a_year():
    """Runs once `regridiq data prepare` has written data/interim/precon.parquet."""
    from regridiq.config import get_settings

    houses = pd.read_parquet(get_settings().interim_dir / "precon.parquet")
    assert houses.shape[1] == 41  # houses 1-34 and 36-42: House 35 is in no archive
    assert "House 35" not in houses.columns
    assert (houses.index.max() - houses.index.min()).days >= 300
