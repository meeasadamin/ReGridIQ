"""Our own thermal model (build step 2). Done when: within 0.1 °C of the reference library."""

import numpy as np
import pytest

from regridiq.physics.thermal import cold_start, simulate, steady_state


def random_day(minutes: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """A load that jumps to a new random level every 15 minutes, and a warm afternoon."""
    rng = np.random.default_rng(seed)
    load = np.repeat(rng.uniform(0.2, 1.6, minutes // 15 + 1), 15)[:minutes]
    ambient = 30 + 8 * np.sin(np.linspace(0, np.pi, minutes))
    return load, ambient


@pytest.mark.parametrize("which", ["grid_transformer", "local_transformer"])
def test_matches_the_reference_library_within_0_1_c(config, which):
    """The plan's check: 20 hours of random loads."""
    pytest.importorskip("transformer_thermal_model")
    from regridiq.physics.reference import simulate_reference

    transformer = getattr(config.network, which)
    load, ambient = random_day(20 * 60 + 1, seed=7)
    reference = simulate_reference(load, ambient, transformer)
    # The library's row 0 is its starting state, so our minutes are its rows 1 onwards.
    ours = simulate(load[1:], ambient[1:], transformer, start=cold_start(ambient[0]))
    assert np.max(np.abs(ours.top_oil_c - reference["top_oil_c"].to_numpy()[1:])) < 0.1
    assert np.max(np.abs(ours.hot_spot_c - reference["hot_spot_c"].to_numpy()[1:])) < 0.1


def test_the_physics_check_finds_both_transformers_within_0_1_c():
    """`regridiq physics check`: the step's finish line."""
    pytest.importorskip("transformer_thermal_model")
    from regridiq.config import get_settings
    from regridiq.pipelines import check_physics

    assert 0.0 <= check_physics(get_settings()) < 0.1


def test_a_cold_start_is_at_air_temperature():
    state = cold_start(30.0)
    assert state.top_oil_c == pytest.approx(30.0)
    assert state.hot_spot_c == pytest.approx(30.0)


@pytest.mark.parametrize(
    ("which", "hot_spot"), [("grid_transformer", 112.1), ("local_transformer", 117.6)]
)
def test_steady_state_at_rated_load(config, which, hot_spot):
    state = steady_state(1.0, 30.0, getattr(config.network, which))
    assert state.top_oil_c == pytest.approx(90.0)
    assert state.hot_spot_c == pytest.approx(hot_spot)


def test_full_load_on_a_45_degree_day_is_over_the_limit(config):
    """Why the planner needs a "no safe plan" answer: 45 + 60 + 22.1 = 127.1 °C."""
    state = steady_state(1.0, 45.0, config.network.grid_transformer)
    assert state.hot_spot_c > config.network.limits.hot_spot_c


def test_a_long_run_at_constant_load_settles_at_the_steady_state(config):
    transformer = config.network.grid_transformer
    result = simulate(np.full(3000, 0.9), np.full(3000, 35.0), transformer)
    settled = steady_state(0.9, 35.0, transformer)
    assert result.hot_spot_c[-1] == pytest.approx(settled.hot_spot_c, abs=0.01)
    assert result.top_oil_c[-1] == pytest.approx(settled.top_oil_c, abs=0.01)


def test_more_load_is_hotter(config):
    transformer = config.network.grid_transformer
    light = simulate(np.full(300, 0.6), np.full(300, 35.0), transformer)
    heavy = simulate(np.full(300, 1.2), np.full(300, 35.0), transformer)
    assert np.all(heavy.hot_spot_c > light.hot_spot_c)


def test_one_value_per_minute(config):
    result = simulate(np.full(90, 0.8), np.full(90, 35.0), config.network.grid_transformer)
    assert result.top_oil_c.shape == (90,)
    assert result.hot_spot_c.shape == (90,)


def test_a_batch_gives_the_same_answers_as_one_at_a_time(config):
    """The planner tries many switching times in one call."""
    transformer = config.network.grid_transformer
    loads = np.stack([random_day(600, seed)[0] for seed in range(3)])
    ambient = np.full(600, 38.0)
    batch = simulate(loads, ambient, transformer)
    assert batch.hot_spot_c.shape == (3, 600)
    for row, load in enumerate(loads):
        alone = simulate(load, ambient, transformer)
        np.testing.assert_allclose(batch.hot_spot_c[row], alone.hot_spot_c)


def test_carrying_on_from_the_end_state_is_seamless(config):
    transformer = config.network.local_transformer
    load, ambient = random_day(400, seed=3)
    whole = simulate(load, ambient, transformer)
    first = simulate(load[:200], ambient[:200], transformer)
    second = simulate(load[200:], ambient[200:], transformer, start=first.end)
    np.testing.assert_allclose(second.hot_spot_c, whole.hot_spot_c[200:])
    np.testing.assert_allclose(second.top_oil_c, whole.top_oil_c[200:])
