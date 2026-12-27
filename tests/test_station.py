"""The simulated grid station (build step 2) and its state when supply returns (step 3)."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from regridiq.domain import PAKISTAN_TIME, Feeder, Station, SurgeForecast
from regridiq.network.station import (
    build_station,
    local_transformers_to_check,
    normal_load_kva,
    state_at_restore,
)

EVENING = datetime(2026, 6, 15, 20, tzinfo=PAKISTAN_TIME)


@pytest.fixture
def house_profiles() -> pd.DataFrame:
    """42 made-up homes: a typical summer day each, in kW, peaking in the evening."""
    rng = np.random.default_rng(0)
    hours = np.arange(24)
    shape = 0.6 + 0.4 * np.exp(-(((hours - 21) % 24) ** 2) / 18)
    return pd.DataFrame(
        {f"House {i}": shape * rng.uniform(1.0, 3.0) for i in range(1, 43)}, index=hours
    )


def station_peak_pu(station: Station) -> float:
    hourly = sum(np.array(f.hourly_profile) * f.peak_kva for f in station.feeders)
    return float(np.max(hourly)) / station.transformer.rated_kva


def test_the_station_has_the_feeders_and_local_transformers_in_the_config(config, house_profiles):
    station = build_station(config.network, house_profiles)
    layout = config.network.feeders
    assert [f.id for f in station.feeders] == list(range(1, layout.count + 1))
    low, high = layout.customers_per_feeder
    for feeder in station.feeders:
        assert low <= feeder.customers <= high
        assert len(feeder.local_transformers) == layout.local_transformers_per_feeder
        assert max(feeder.hourly_profile) == pytest.approx(1.0)


def test_a_normal_station_peaks_at_its_configured_share_of_the_rating(config, house_profiles):
    station = build_station(config.network, house_profiles, mode="normal")
    assert station_peak_pu(station) == pytest.approx(config.network.loading.normal_peak_pu)


def test_a_full_station_peaks_at_its_rating(config, house_profiles):
    station = build_station(config.network, house_profiles, mode="full")
    assert station_peak_pu(station) == pytest.approx(config.network.loading.full_peak_pu)
    assert config.network.loading.full_peak_pu == 1.0


def test_a_busy_station_peaks_inside_the_busy_range(config, house_profiles):
    station = build_station(config.network, house_profiles, mode="busy")
    low, high = config.network.loading.busy_peak_pu
    assert low <= station_peak_pu(station) <= high


def test_local_transformers_peak_inside_their_utilisation_range(config, house_profiles):
    station = build_station(config.network, house_profiles)
    low, high = config.network.loading.local_peak_utilisation
    for feeder in station.feeders:
        for local in feeder.local_transformers:
            assert low <= local.peak_utilisation <= high


def test_the_same_seed_gives_the_same_station(config, house_profiles):
    first = build_station(config.network, house_profiles, seed=1)
    assert build_station(config.network, house_profiles, seed=1) == first
    assert build_station(config.network, house_profiles, seed=2) != first


def test_normal_load_is_one_row_per_feeder_and_one_column_per_minute(make_station):
    load = normal_load_kva(make_station(), EVENING, 90, feeder_ids=[2, 4])
    assert load.shape == (2, 90)
    assert load == pytest.approx(9000.0)  # flat profiles: the peak all day


def test_normal_load_moves_smoothly_between_hours(make_station):
    ramp = tuple(0.5 + 0.5 * h / 23 for h in range(24))
    base = make_station().feeder(1)
    feeder = Feeder(id=1, name=base.name, customers=1000, peak_kva=1000.0, hourly_profile=ramp)
    station = make_station().model_copy(update={"feeders": (feeder,)})
    load = normal_load_kva(station, datetime(2026, 6, 15, 10, tzinfo=PAKISTAN_TIME), 61)[0]
    assert np.all(np.diff(load) >= 0)
    assert 1000 * ramp[10] - 1e-9 <= load[30] <= 1000 * ramp[11] + 1e-9


def test_a_longer_outage_leaves_the_transformer_cooler(make_station, situation):
    station = make_station()
    short = state_at_restore(station, situation.model_copy(update={"outage_min": 60}), warmup_h=24)
    long = state_at_restore(station, situation.model_copy(update={"outage_min": 480}), warmup_h=24)
    assert long.top_oil_c < short.top_oil_c
    assert long.hot_spot_c < short.hot_spot_c


def test_a_big_surge_flags_the_local_transformers_and_a_small_one_does_not(make_station, situation):
    station = make_station()  # each local transformer runs at 80% of its rating normally

    def forecast(peak: float) -> SurgeForecast:
        return SurgeForecast(
            feeder_id=1, peak=peak, peak_with_margin=peak, hold_min=20, fade_min=40
        )

    assert local_transformers_to_check(station, situation, forecast(2.2)) == ("F1-L1",)
    assert local_transformers_to_check(station, situation, forecast(1.05)) == ()
