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

Also checked in its source (model/thermal_model.py, transformer/power.py, distribution.py):

* Step i uses load[i] and θa[i], the values of the minute being simulated.
* Its first output row is the starting state, so our minute 0 is its row 1.
* The ambient surcharge: a power transformer adds it to the air temperature, a distribution
  transformer to Δθor (where it grows with the load). Our configs set it to 0 for both.

All three equations have one shape: each minute, a value moves part of the way from where
it was towards where the current load would settle it (_relax). Every function accepts extra
leading dimensions, so the planner can try many switching times in one call: load_pu of
shape (n_options, n_minutes) gives results of that shape.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from regridiq.domain import Transformer

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]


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
    air = np.asarray(ambient_c, dtype=np.float64)
    return ThermalState(
        top_oil_c=air, winding_rise_k=np.zeros_like(air), oil_rise_k=np.zeros_like(air)
    )


def steady_state(
    load_pu: npt.ArrayLike, ambient_c: npt.ArrayLike, transformer: Transformer
) -> ThermalState:
    """The temperatures after running a long time at a constant load and air temperature.

    At rated load (1.0 pu) the top oil sits Δθor above the air and the hot spot H·gr above
    the top oil.
    """
    load = np.asarray(load_pu, dtype=np.float64)
    air = _air_inside(np.asarray(ambient_c, dtype=np.float64), transformer)
    rise = _hot_spot_rise(load, transformer)
    k21 = transformer.thermal.k21
    return ThermalState(
        top_oil_c=air + _top_oil_rise(load, transformer),
        winding_rise_k=k21 * rise,
        oil_rise_k=(k21 - 1) * rise,
    )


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
    load, ambient = np.broadcast_arrays(
        np.asarray(load_pu, dtype=np.float64), np.asarray(ambient_c, dtype=np.float64)
    )
    if load.shape[-1] == 0:
        raise ValueError("simulate needs at least one step")
    air = _air_inside(ambient, transformer)
    if start is None:
        start = cold_start(air[..., 0])

    p = transformer.thermal
    rise = _hot_spot_rise(load, transformer)
    top_oil, top_oil_end = _relax(
        start.top_oil_c,
        air + _top_oil_rise(load, transformer),
        np.exp(-dt_min / (p.k11 * p.oil_time_constant_min)),
    )
    winding, winding_end = _relax(
        start.winding_rise_k,
        p.k21 * rise,
        np.exp(-dt_min / (p.k22 * p.winding_time_constant_min)),
    )
    oil, oil_end = _relax(
        start.oil_rise_k,
        (p.k21 - 1) * rise,
        np.exp(-dt_min * p.k22 / p.oil_time_constant_min),
    )
    return ThermalResult(
        top_oil_c=top_oil,
        hot_spot_c=top_oil + winding - oil,
        end=ThermalState(top_oil_c=top_oil_end, winding_rise_k=winding_end, oil_rise_k=oil_end),
    )


def _relax(start: FloatArray, targets: FloatArray, keep: float) -> tuple[FloatArray, FloatArray]:
    """Each step, move from the last value towards that step's target, keeping `keep` of
    the gap: value = target + (value - target) * keep. Returns every value and the last one.

    The loop runs over minutes only; each step works on all leading dimensions at once.
    """
    values = np.empty(targets.shape, dtype=np.float64)
    value = np.array(np.broadcast_to(start, targets.shape[:-1]), dtype=np.float64)
    for step in range(targets.shape[-1]):
        value = targets[..., step] + (value - targets[..., step]) * keep
        values[..., step] = value
    return values, np.asarray(value, dtype=np.float64)


def _air_inside(ambient: FloatArray, transformer: Transformer) -> FloatArray:
    """The air the transformer feels. A power transformer adds its surcharge here."""
    if transformer.kind == "power":
        return ambient + transformer.thermal.ambient_surcharge_k
    return ambient


def _top_oil_rise(load: FloatArray, transformer: Transformer) -> FloatArray:
    """Δθor·((1 + R·K²)/(1 + R))^x: how far above the air this load would settle the top oil.

    A distribution transformer adds its surcharge to Δθor here.
    """
    p = transformer.thermal
    rated_rise = p.top_oil_rise_k
    if transformer.kind == "distribution":
        rated_rise += p.ambient_surcharge_k
    r = transformer.loss_ratio
    return rated_rise * ((1 + r * load**2) / (1 + r)) ** p.oil_exponent_x


def _hot_spot_rise(load: FloatArray, transformer: Transformer) -> FloatArray:
    """H·gr·K^y: how far above the top oil this load would settle the hot spot."""
    p = transformer.thermal
    return p.hot_spot_factor * p.winding_gradient_k * load**p.winding_exponent_y
