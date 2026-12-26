"""Build the simulated grid station and work out its normal load (build step 2).

The plan's answer to "42 homes are too few": mix homes at random to build larger areas.
Each feeder is a random mix of PRECON homes, scaled up to its number of customers.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import pandas as pd

from regridiq.config import LoadingMode, NetworkConfig
from regridiq.domain import Situation, Station, SurgeForecast
from regridiq.physics.thermal import FloatArray, ThermalState
from regridiq.steps import NotBuiltYet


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

    Suggested recipe, to settle in step 2:
    1. Give each of config.feeders.count feeders a number of customers drawn from
       customers_per_feeder, and a random mix of homes.
    2. Its hourly profile is the mix's average day, scaled to its customers; peak_kva is the
       profile's highest hour divided by the power factor.
    3. Scale all feeders together so the station's highest hour is normal_peak_pu (mode
       "normal") or a value drawn from busy_peak_pu (mode "busy") of the transformer rating.
    4. Give each feeder local_transformers_per_feeder local transformers whose normal peak
       is within local_peak_utilisation of their rating.
    5. Place the feeders around map_center for the map (illustrative only).

    mode and seed default to the values in the config. The same seed gives the same station.
    """
    raise NotBuiltYet(2, "building the station")


def normal_load_kva(
    station: Station, start: datetime, minutes: int, feeder_ids: Sequence[int] | None = None
) -> FloatArray:
    """Each feeder's normal (no outage) load, minute by minute from start.

    Shape (number of feeders, minutes), in the order of feeder_ids (default: all feeders).
    The hourly profile is interpolated between hours.
    """
    raise NotBuiltYet(2, "the feeders' normal load over time")


def state_at_restore(station: Station, situation: Situation, *, warmup_h: float) -> ThermalState:
    """The shared transformer's temperatures at the moment supply can come back.

    Simulate the warmup_h hours before: normal load from every feeder until the outage
    began, then only the feeders that were not shed.
    """
    raise NotBuiltYet(3, "the transformer's temperature when supply comes back")


def local_transformers_to_check(
    station: Station, situation: Situation, forecast: SurgeForecast
) -> tuple[str, ...]:
    """Local transformers on this feeder that the surge could push past a limit.

    Feeder order cannot protect them (each feels only its own homes), so the plan flags
    them for the engineer to check instead.
    """
    raise NotBuiltYet(3, "flagging risky local transformers")
