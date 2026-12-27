"""The shape of the surge over time, and the safety margin (build step 3).

A feeder switched back on draws peak × its normal load for hold_min minutes, then fades back
to normal in a straight line over fade_min minutes. configs/surge.yaml holds the numbers
step 1 measured on the Lahore homes.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

from regridiq.config import SurgeConfig
from regridiq.domain import Situation, Station, SurgeForecast
from regridiq.physics.thermal import FloatArray


def expected_peak(outage_min: float, ambient_c: float, surge: SurgeConfig) -> float:
    """The typical peak multiple after an outage of this length at this temperature.

    It grows with the outage length up to full_surge_after_h, where it reaches the middle of
    peak_after_long_outage, then stays there. Each °C above heat_base_c adds heat_gain_per_c.
    """
    low, high = surge.peak_after_long_outage
    full = (low + high) / 2
    grown = min(outage_min / 60 / surge.full_surge_after_h, 1.0)
    heat = surge.heat_gain_per_c * max(ambient_c - surge.heat_base_c, 0.0)
    return 1.0 + (full - 1.0) * grown + heat


def surge_multiplier(
    minutes_on: npt.ArrayLike, peak: float, hold_min: float, fade_min: float
) -> FloatArray:
    """Load as a multiple of normal, for each minute since the feeder was switched on.

    peak for the first hold_min minutes, then a straight line down to 1 over fade_min, then 1.
    """
    minutes = np.asarray(minutes_on, dtype=float)
    faded = np.clip((minutes - hold_min) / fade_min, 0.0, 1.0)  # 0 while holding, 1 when done
    return peak - (peak - 1.0) * faded


def add_margin(peak: float, margin: float) -> float:
    """The peak the planner plans for: the part above normal, made bigger by the margin.

    A 50% margin (0.5) turns a predicted peak of 1.8 into 1 + 0.8 × 1.5 = 2.2.
    """
    return 1.0 + (peak - 1.0) * (1.0 + margin)


def forecast_surge(
    situation: Situation, station: Station, surge: SurgeConfig, *, margin: float
) -> list[SurgeForecast]:
    """A forecast for every shed feeder, from the expected peak plus the margin.

    Step 4 replaces expected_peak with the LightGBM model in surge/predict.py, which can tell
    feeders apart; until then every shed feeder gets the same forecast, and station is unused.
    """
    peak = expected_peak(situation.outage_min, situation.ambient_c, surge)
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
