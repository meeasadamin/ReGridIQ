"""The surge over time and the safety margin (build step 3)."""

import numpy as np
import pytest

from regridiq.surge.shape import add_margin, expected_peak, forecast_surge, surge_multiplier

pytestmark = pytest.mark.pending(step=3)


def test_the_margin_enlarges_the_part_above_normal():
    assert add_margin(1.8, 0.5) == pytest.approx(2.2)  # the plan's 50% margin
    assert add_margin(1.8, 0.0) == pytest.approx(1.8)
    assert add_margin(1.0, 0.5) == pytest.approx(1.0)  # no surge, nothing to add


def test_the_surge_holds_then_fades_in_a_straight_line():
    shape = surge_multiplier(np.array([0, 19, 20, 40, 60, 99]), peak=2.0, hold_min=20, fade_min=40)
    assert shape == pytest.approx([2.0, 2.0, 2.0, 1.5, 1.0, 1.0])


def test_longer_outages_give_bigger_surges_until_the_full_surge(config):
    surge = config.surge  # measured: full surge after 1 h, the middle of 1.22-1.66, so 1.44
    at_30_c = [expected_peak(hours * 60, 30.0, surge) for hours in (0.25, 0.5, 1, 2, 4, 8)]
    assert 1.0 < at_30_c[0] < at_30_c[1] < at_30_c[2]
    assert at_30_c[2:] == pytest.approx([1.44, 1.44, 1.44, 1.44])


def test_each_degree_above_the_base_adds_to_the_peak(config):
    # Step 1 measured no heat effect (heat_gain_per_c: 0), so try the rule with a gain of
    # 0.01 per °C above 30 °C: step 4's model may still find one.
    surge = config.surge.model_copy(update={"heat_gain_per_c": 0.01})
    assert expected_peak(240, 40.0, surge) == pytest.approx(1.44 + 10 * 0.01)


def test_every_shed_feeder_gets_a_forecast_with_the_margin(config, make_station, situation):
    forecasts = forecast_surge(situation, make_station(), config.surge, margin=0.5)
    assert [f.feeder_id for f in forecasts] == list(situation.shed_feeders)
    for forecast in forecasts:
        assert forecast.peak_with_margin == pytest.approx(add_margin(forecast.peak, 0.5))
        assert forecast.hold_min == config.surge.hold_min
        assert forecast.fade_min == config.surge.fade_min
