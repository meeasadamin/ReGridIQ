"""The reference library, through our wrapper: does it say what the standard says?

These run now. They check that our transformers are handed to the library correctly, so that
step 2 compares its own model with the right numbers.
"""

import numpy as np
import pytest

pytest.importorskip("transformer_thermal_model")

from regridiq.physics.reference import simulate_reference

# At rated load the top oil settles Δθor (60 K) above the air, and the hot spot H·gr above
# the top oil: 1.3 x 17 = 22.1 K for the grid transformer, 1.2 x 23 = 27.6 K for a local one.
STEADY_AT_RATED_LOAD_30_C = [("grid_transformer", 90.0, 112.1), ("local_transformer", 90.0, 117.6)]


@pytest.mark.parametrize(("which", "top_oil", "hot_spot"), STEADY_AT_RATED_LOAD_30_C)
def test_rated_load_settles_where_the_standard_says(config, which, top_oil, hot_spot):
    transformer = getattr(config.network, which)
    result = simulate_reference(np.ones(3000), 30.0, transformer)
    assert result["top_oil_c"].iloc[-1] == pytest.approx(top_oil, abs=0.01)
    assert result["hot_spot_c"].iloc[-1] == pytest.approx(hot_spot, abs=0.01)


def test_row_zero_is_a_cold_start_at_the_first_air_temperature(config):
    result = simulate_reference(
        np.full(10, 0.8), [35.0] + [30.0] * 9, config.network.grid_transformer
    )
    assert result["top_oil_c"].iloc[0] == 35.0
    assert result["hot_spot_c"].iloc[0] == 35.0


def test_starting_at_the_steady_state_of_the_same_load_stays_put(config):
    result = simulate_reference(
        np.full(500, 0.7), 30.0, config.network.grid_transformer, initial_load_pu=0.7
    )
    assert np.ptp(result["top_oil_c"]) < 1e-9
    assert np.ptp(result["hot_spot_c"]) < 1e-9


def test_one_row_per_input_value(config):
    result = simulate_reference(np.full(7, 0.5), 25.0, config.network.local_transformer)
    assert list(result.columns) == ["top_oil_c", "hot_spot_c"]
    assert len(result) == 7
