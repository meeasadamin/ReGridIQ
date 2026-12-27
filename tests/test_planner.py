"""The planner: the next feeder as soon as both limits stay safe (build step 3).

The start state is passed in (a cold transformer at air temperature), so these tests check
the planner alone, not the warm-up before the outage.
"""

import pytest

from regridiq.domain import SurgeForecast
from regridiq.physics.thermal import cold_start
from regridiq.planner.greedy import plan_restoration


def forecasts(feeder_ids, peak=1.8, with_margin=2.2):
    return [
        SurgeForecast(
            feeder_id=f, peak=peak, peak_with_margin=with_margin, hold_min=20, fade_min=40
        )
        for f in feeder_ids
    ]


def plan_for(config, station, situation, **forecast_args):
    return plan_restoration(
        situation,
        station,
        forecasts(situation.shed_feeders, **forecast_args),
        config.simulation.planner,
        start=cold_start(situation.ambient_c),
    )


def test_a_light_load_goes_back_all_at_once(config, make_station, situation):
    plan = plan_for(config, make_station(peak_kva=1000), situation)  # 4 MVA on a 40 MVA transformer
    assert plan.safe_plan_found
    assert [s.switch_at_min for s in plan.steps] == [0, 0, 0, 0]


def test_a_heavy_load_is_spread_out_and_stays_inside_both_limits(config, make_station, situation):
    # At 35 °C. At 45 °C this station has no safe plan: the last feeder's surge, with the
    # margin, takes the hot spot to about 122 °C whenever it comes back, because the winding
    # heats within minutes and the oil-flow correction (k21 = 2) takes about 100 to catch up.
    warm = situation.model_copy(update={"ambient_c": 35.0})
    plan = plan_for(config, make_station(peak_kva=9000), warm)  # all at once: 1.98x rated
    assert plan.method == "planner"
    assert plan.safe_plan_found
    times = [s.switch_at_min for s in plan.steps]
    assert len(times) == len(warm.shed_feeders)
    assert times == sorted(times)
    assert times[-1] > 0
    assert plan.predicted_peak_hot_spot_c <= config.network.limits.hot_spot_c
    assert plan.predicted_peak_load_pu <= config.network.limits.load_pu


def test_when_nothing_is_safe_it_says_so(config, make_station, situation):
    """1.2x rated load at 50 °C heads past 150 °C even without a surge."""
    hot = situation.model_copy(update={"ambient_c": 50.0})
    plan = plan_for(config, make_station(peak_kva=12000), hot)
    assert not plan.safe_plan_found
    assert len(plan.steps) < len(hot.shed_feeders)


def test_pinned_feeders_go_first(config, make_station, situation):
    pinned = situation.model_copy(update={"pinned_first": (2,)})
    plan = plan_for(config, make_station(peak_kva=9000), pinned)
    assert plan.steps[0].feeder_id == 2


def test_every_step_carries_the_numbers_behind_it(config, make_station, situation):
    plan = plan_for(config, make_station(peak_kva=9000), situation)
    for step in plan.steps:
        assert step.reason is not None
        assert step.reason.hot_spot_headroom_c == pytest.approx(
            config.network.limits.hot_spot_c - step.reason.predicted_peak_hot_spot_c
        )
        assert step.reason.load_headroom_pu == pytest.approx(
            config.network.limits.load_pu - step.reason.predicted_peak_load_pu
        )
    assert plan.steps[0].reason.waited_min == 0
