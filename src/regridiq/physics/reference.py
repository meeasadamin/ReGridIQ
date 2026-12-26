"""The reference library, wrapped to take ReGridIQ's transformers.

transformer-thermal-model 0.7.0 (Alliander, MPL-2.0) is a development dependency: the app
never runs it. Its one job is to check our own thermal model (physics/thermal.py), which
build step 2 writes and tests/test_thermal.py compares with this.

How our numbers map onto the library, read from its source on 26 Dec 2026:

* It takes a load in amperes and losses in watts, but uses them only as ratios. So we pass
  per-unit loads with nom_load_sec_side=1, and no_load_loss=1 with load_loss=R.
* Its first output row is the starting state, before any load is applied. Row i is the
  state after step i, which used load[i] and ambient[i]. So load[0] is never used, and
  ambient[0] only sets where a cold start begins.
* Starting states: cold (the library's ColdStart: oil at air temperature, no hot-spot rise),
  or the steady state at a given load (InitialLoad).
* The ambient surcharge: a power transformer adds it to the air temperature, a distribution
  transformer to Δθor. Our configs set it to 0 for both, so the two give the same equations.
* The grid transformer is modelled with ONAN cooling (fans off), the plan's choice.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import pandas as pd

from regridiq.domain import Transformer


def simulate_reference(
    load_pu: npt.ArrayLike,
    ambient_c: npt.ArrayLike,
    transformer: Transformer,
    *,
    dt_min: float = 1.0,
    initial_load_pu: float | None = None,
) -> pd.DataFrame:
    """Top-oil and hot-spot temperatures from the reference library, one row per input value.

    Row 0 is the starting state: cold at ambient_c[0], or the steady state at
    initial_load_pu. Row i is the state after step i, which used load_pu[i] and ambient_c[i].
    Columns: top_oil_c, hot_spot_c.
    """
    # Imported here so the app and its Docker image never need the development dependency.
    from transformer_thermal_model.cooler import CoolerType
    from transformer_thermal_model.model import Model
    from transformer_thermal_model.schemas import InputProfile, UserTransformerSpecifications
    from transformer_thermal_model.schemas.thermal_model.initial_state import (
        ColdStart,
        InitialLoad,
        InitialState,
    )
    from transformer_thermal_model.transformer import DistributionTransformer, PowerTransformer

    load = np.asarray(load_pu, dtype=np.float64)
    if load.ndim != 1:
        raise ValueError("load_pu must be one-dimensional")
    ambient = np.broadcast_to(np.asarray(ambient_c, dtype=np.float64), load.shape)

    thermal = transformer.thermal
    specs = UserTransformerSpecifications(
        load_loss=transformer.loss_ratio,
        no_load_loss=1.0,
        nom_load_sec_side=1.0,
        top_oil_temp_rise=thermal.top_oil_rise_k,
        winding_oil_gradient=thermal.winding_gradient_k,
        hot_spot_fac=thermal.hot_spot_factor,
        time_const_oil=thermal.oil_time_constant_min,
        time_const_windings=thermal.winding_time_constant_min,
        oil_const_k11=thermal.k11,
        winding_const_k21=thermal.k21,
        winding_const_k22=thermal.k22,
        oil_exp_x=thermal.oil_exponent_x,
        winding_exp_y=thermal.winding_exponent_y,
        amb_temp_surcharge=thermal.ambient_surcharge_k,
        end_temp_reduction=0.0,
    )
    library_transformer: PowerTransformer | DistributionTransformer
    if transformer.kind == "power":
        library_transformer = PowerTransformer(user_specs=specs, cooling_type=CoolerType.ONAN)
    else:
        library_transformer = DistributionTransformer(user_specs=specs)

    step = np.timedelta64(round(dt_min * 60), "s")
    times = np.datetime64("2026-01-01T00:00:00", "s") + np.arange(len(load)) * step
    profile = InputProfile.create(
        datetime_index=times, load_profile=load, ambient_temperature_profile=ambient
    )
    start: InitialState = (
        ColdStart() if initial_load_pu is None else InitialLoad(initial_load=initial_load_pu)
    )
    output = Model(
        temperature_profile=profile, transformer=library_transformer, initial_condition=start
    ).run()
    return pd.DataFrame(
        {
            "top_oil_c": output.top_oil_temp_profile.to_numpy(dtype=np.float64),
            "hot_spot_c": output.hot_spot_temp_profile.to_numpy(dtype=np.float64),
        }
    )
