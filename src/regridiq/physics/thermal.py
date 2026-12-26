"""Transformer temperatures, minute by minute, with the IEC 60076-7 equations (build step 2).

This is our own NumPy version of the thermal model. tests/test_thermal.py checks it against
the reference library (physics/reference.py) to within 0.1 °C over 20 hours of random loads.

The reference library (transformer-thermal-model 0.7.0) uses the exact exponential form of
the equations rather than the standard's simpler difference form. Read from its source on
26 Dec 2026, one step of dt minutes is:

    K      = load / rated load
    top_k  = Δθor · ((1 + R·K²) / (1 + R))^x               top-oil rise the oil is heading to
    θo[i]  = θo[i-1] + (θa[i] + top_k − θo[i-1]) · (1 − exp(−dt / (k11·τo)))
    s1     = k21·H·gr·K^y          Δθ1[i] = s1 + (Δθ1[i-1] − s1) · exp(−dt / (k22·τw))
    s2     = (k21 − 1)·H·gr·K^y    Δθ2[i] = s2 + (Δθ2[i-1] − s2) · exp(−dt·k22 / τo)
    θh[i]  = θo[i] + Δθ1[i] − Δθ2[i]

Things step 2 must confirm against the library before trusting this summary: which load
each step uses (the summary says load[i]), what the first output value is, and how the
ambient surcharge is added (to the air temperature for power transformers, to Δθor for
distribution transformers). Our configs set the surcharge to 0 for both.

Every function accepts extra leading dimensions, so the planner can try many switching
times in one call: load_pu of shape (n_options, n_minutes) gives results of that shape.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from regridiq.domain import Transformer
from regridiq.steps import NotBuiltYet

FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True)
class ThermalState:
    """Where the transformer is at one moment: enough to carry on simulating from there."""

    top_oil_c: FloatArray  # θo
    winding_rise_k: FloatArray  # Δθ1: hot-spot rise from the winding, fast
    oil_rise_k: FloatArray  # Δθ2: correction for oil flow, slow

    @property
    def hot_spot_c(self) -> FloatArray:
        return self.top_oil_c + self.winding_rise_k - self.oil_rise_k


@dataclass(frozen=True)
class ThermalResult:
    """Temperatures over time, one value per minute (shape: leading dimensions + minutes)."""

    top_oil_c: FloatArray
    hot_spot_c: FloatArray
    end: ThermalState  # the state after the last minute, to continue from


def cold_start(ambient_c: npt.ArrayLike) -> ThermalState:
    """The reference library's default start: oil at air temperature, no hot-spot rise."""
    raise NotBuiltYet(2, "the cold-start state")


def steady_state(
    load_pu: npt.ArrayLike, ambient_c: npt.ArrayLike, transformer: Transformer
) -> ThermalState:
    """The temperatures after running a long time at a constant load and air temperature.

    At rated load (1.0 pu) the top oil sits Δθor above the air and the hot spot H·gr above
    the top oil.
    """
    raise NotBuiltYet(2, "the steady-state temperatures")


def simulate(
    load_pu: npt.ArrayLike,
    ambient_c: npt.ArrayLike,
    transformer: Transformer,
    *,
    dt_min: float = 1.0,
    start: ThermalState | None = None,
) -> ThermalResult:
    """Top-oil and hot-spot temperatures for a load and air temperature over time.

    load_pu: load per unit of the transformer rating, one value per step (last axis).
    ambient_c: air temperature, same length, broadcast against load_pu.
    start: the state before the first step; None means cold_start(ambient_c[..., 0]).
    """
    raise NotBuiltYet(2, "the minute-by-minute thermal model")
