"""The shape of the surge over time, and the safety margin (build step 3).

A feeder switched back on draws peak × its normal load for hold_min minutes, then fades back
to normal in a straight line over fade_min minutes. configs/surge.yaml holds the plan's
assumed numbers until step 1's measurements replace them.
"""

from __future__ import annotations

import numpy.typing as npt

from regridiq.config import SurgeConfig
from regridiq.domain import Situation, Station, SurgeForecast
from regridiq.physics.thermal import FloatArray
from regridiq.steps import NotBuiltYet


def expected_peak(outage_min: float, ambient_c: float, surge: SurgeConfig) -> float:
    """The typical peak multiple after an outage of this length at this temperature.

    It grows with the outage length up to full_surge_after_h, where it reaches the middle of
    peak_after_long_outage, then stays there. Each °C above heat_base_c adds heat_gain_per_c.
    """
    raise NotBuiltYet(3, "the expected surge peak")


def surge_multiplier(
    minutes_on: npt.ArrayLike, peak: float, hold_min: float, fade_min: float
) -> FloatArray:
    """Load as a multiple of normal, for each minute since the feeder was switched on.

    peak for the first hold_min minutes, then a straight line down to 1 over fade_min, then 1.
    """
    raise NotBuiltYet(3, "the surge shape over time")


def add_margin(peak: float, margin: float) -> float:
    """The peak the planner plans for: the part above normal, made bigger by the margin.

    A 50% margin (0.5) turns a predicted peak of 1.8 into 1 + 0.8 × 1.5 = 2.2.
    """
    raise NotBuiltYet(3, "the safety margin")


def forecast_surge(
    situation: Situation, station: Station, surge: SurgeConfig, *, margin: float
) -> list[SurgeForecast]:
    """A forecast for every shed feeder, from the expected peak plus the margin.

    Step 4 replaces expected_peak with the LightGBM model in surge/predict.py.
    """
    raise NotBuiltYet(3, "the surge forecast for each feeder")
