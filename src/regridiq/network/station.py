"""Build the simulated grid station and work out its normal load (build step 2).

The plan's answer to "41 homes are too few": mix homes at random to build larger areas.
Each feeder is a random mix of PRECON homes, scaled up to its number of customers.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from regridiq.config import LoadingMode, NetworkConfig
from regridiq.domain import (
    PAKISTAN_TIME,
    Feeder,
    LocalTransformer,
    Situation,
    Station,
    SurgeForecast,
)
from regridiq.physics.thermal import FloatArray, ThermalState, simulate, steady_state

# Feeders sit this far from map_center on the map, in degrees (about 2 to 6 km). Illustrative.
MAP_DISTANCE_DEG = (0.02, 0.06)


def build_station(
    config: NetworkConfig,
    house_profiles: pd.DataFrame,
    *,
    mode: LoadingMode | None = None,
    seed: int | None = None,
) -> Station:
    """Make the station: feeders, their normal daily load, and their local transformers.

    house_profiles: the typical day of each home (24 rows, one column per home, kW), from
    data.precon.house_profiles.

    The recipe (decided in step 2):
    1. Give each of config.feeders.count feeders a number of customers drawn from
       customers_per_feeder. Each customer is one PRECON home picked at random, so the
       feeder's day is the sum of its customers' typical days.
    2. peak_kva is that day's highest hour divided by the power factor; hourly_profile is
       the day as a share of that peak.
    3. Scale all feeders by one factor so the station's highest hour is normal_peak_pu (mode
       "normal"), a value drawn from busy_peak_pu (mode "busy") or full_peak_pu (mode
       "full") of the transformer rating.
    4. Give each feeder local_transformers_per_feeder local transformers whose normal peak
       is a share of their rating drawn from local_peak_utilisation.
    5. Place the feeders evenly around map_center for the map (illustrative only).

    mode and seed default to the values in the config. The same seed gives the same station.
    """
    rng = np.random.default_rng(config.seed if seed is None else seed)
    mode = config.loading.mode if mode is None else mode
    loading = config.loading
    layout = config.feeders
    homes = _home_days(house_profiles)  # (24 hours, n homes), kW

    # 1. How many customers each feeder has, and which home each customer is.
    low, high = layout.customers_per_feeder
    customers = rng.integers(low, high + 1, size=layout.count)
    days_kw = np.stack(
        [
            homes @ np.bincount(rng.integers(homes.shape[1], size=n), minlength=homes.shape[1])
            for n in customers
        ]
    )  # (feeders, 24): each home's day times how many customers got that home

    # 3. One factor for all feeders, so the station's busiest hour hits the target.
    if mode == "normal":
        target_pu = loading.normal_peak_pu
    elif mode == "busy":
        target_pu = float(rng.uniform(*loading.busy_peak_pu))
    else:
        target_pu = loading.full_peak_pu
    days_kva = days_kw / loading.power_factor
    days_kva *= target_pu * config.grid_transformer.rated_kva / days_kva.sum(axis=0).max()

    feeders = []
    for index, day in enumerate(days_kva):
        number = index + 1
        peak = float(day.max())  # 2.
        locals_ = tuple(  # 4.
            LocalTransformer(
                id=f"F{number}-L{k}",
                rated_kva=config.local_transformer.rated_kva,
                peak_utilisation=float(rng.uniform(*loading.local_peak_utilisation)),
            )
            for k in range(1, layout.local_transformers_per_feeder + 1)
        )
        angle = 2 * math.pi * index / layout.count  # 5.
        distance = float(rng.uniform(*MAP_DISTANCE_DEG))
        feeders.append(
            Feeder(
                id=number,
                name=f"Feeder {number}",
                customers=int(customers[index]),
                peak_kva=peak,
                hourly_profile=tuple(float(share) for share in day / peak),
                local_transformers=locals_,
                location=(
                    config.map_center[0] + distance * math.sin(angle),
                    config.map_center[1] + distance * math.cos(angle),
                ),
            )
        )
    return Station(
        name="Simulated 132/11 kV grid station",
        transformer=config.grid_transformer,
        limits=config.limits,
        feeders=tuple(feeders),
    )


def _home_days(house_profiles: pd.DataFrame) -> FloatArray:
    """The homes' typical days as an array: 24 rows (hour 0 to 23), one column per home."""
    if len(house_profiles) != 24 or house_profiles.isna().any().any():
        raise ValueError(
            "house_profiles needs 24 hourly rows and no missing values"
            " (artifacts/house_profiles.parquet, from `regridiq data prepare`)"
        )
    return house_profiles.sort_index().to_numpy(dtype=np.float64)


def normal_load_kva(
    station: Station, start: datetime, minutes: int, feeder_ids: Sequence[int] | None = None
) -> FloatArray:
    """Each feeder's normal (no outage) load, minute by minute from start.

    Shape (number of feeders, minutes), in the order of feeder_ids (default: all feeders).
    The hourly profile is interpolated between hours. Each hourly value is an average over
    its clock hour (from data.precon.house_profiles), so it stands for the middle of the
    hour: hour 20's value is the load at 20:30.
    """
    ids = [f.id for f in station.feeders] if feeder_ids is None else list(feeder_ids)
    local = start.astimezone(PAKISTAN_TIME) if start.tzinfo is not None else start
    first_hour = local.hour + local.minute / 60 + local.second / 3600
    clock_hours = (first_hour + np.arange(minutes) / 60) % 24
    middles = np.arange(24) + 0.5
    load = np.empty((len(ids), minutes), dtype=np.float64)
    for row, feeder_id in enumerate(ids):
        feeder = station.feeder(feeder_id)
        load[row] = feeder.peak_kva * np.interp(
            clock_hours, middles, feeder.hourly_profile, period=24
        )
    return load


def state_at_restore(station: Station, situation: Situation, *, warmup_h: float) -> ThermalState:
    """The shared transformer's temperatures at the moment supply can come back.

    Simulate the warmup_h hours before: normal load from every feeder until the outage
    began, then only the feeders that were not shed. The air stays at today's temperature
    the whole time (a simplification: the situation gives only the temperature now). The
    simulation starts settled at its first minute's load, so 24 hours is plenty to forget it.
    """
    minutes = max(round(warmup_h * 60), 1)
    start = situation.restore_at - timedelta(minutes=minutes)
    load_kva = normal_load_kva(station, start, minutes)
    shed = np.isin([f.id for f in station.feeders], situation.shed_feeders)
    in_outage = np.arange(minutes) >= minutes - situation.outage_min
    load_kva[np.ix_(shed, in_outage)] = 0.0
    load_pu = load_kva.sum(axis=0) / station.transformer.rated_kva
    settled = steady_state(load_pu[0], situation.ambient_c, station.transformer)
    return simulate(load_pu, situation.ambient_c, station.transformer, start=settled).end


def local_transformers_to_check(
    station: Station, situation: Situation, forecast: SurgeForecast
) -> tuple[str, ...]:
    """Local transformers on this feeder that the surge could push past a limit.

    Feeder order cannot protect them (each feels only its own homes), so the plan flags
    them for the engineer to check instead. The check is on load: each one's normal share of
    its rating at this time of day, times the peak the planner plans for, against the load
    limit. A local transformer's temperature is not simulated here.
    """
    feeder = station.feeder(forecast.feeder_id)
    share_now = (
        normal_load_kva(station, situation.restore_at, 1, [feeder.id])[0, 0] / feeder.peak_kva
    )
    return tuple(
        local.id
        for local in feeder.local_transformers
        if local.peak_utilisation * share_now * forecast.peak_with_margin > station.limits.load_pu
    )
