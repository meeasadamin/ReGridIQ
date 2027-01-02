"""The planner: the next feeder as soon as both limits stay safe (build step 3).

The start state is passed in (a cold transformer at air temperature), so these tests check
the planner alone, not the warm-up before the outage.
"""

import pytest

from regridiq.domain import SurgeForecast
from regridiq.physics.thermal import cold_start
from regridiq.planner.course import predicted_course, with_predicted_peaks
from regridiq.planner.greedy import plan_restoration
from regridiq.planner.methods import all_at_once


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
    assert plan.left_off  # and it gives no average wait: these customers are still waiting
    assert plan.mean_customer_wait_min is None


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


def test_the_course_peaks_where_the_plan_said_it_would(config, make_station, situation):
    """Minute by minute, the plan's own numbers: the highest hot spot and load are the ones
    its steps predicted, and it runs until after_min past the last switch."""
    warm = situation.model_copy(update={"ambient_c": 35.0})
    station = make_station(peak_kva=9000)
    plan = plan_for(config, station, warm)
    horizon = config.simulation.planner.horizon_min
    course = predicted_course(
        plan,
        station,
        forecasts(warm.shed_feeders),
        after_min=horizon,
        start=cold_start(warm.ambient_c),
    )
    assert list(course.columns) == ["minute", "load_pu", "hot_spot_c"]
    assert course["minute"].tolist() == list(range(int(plan.steps[-1].switch_at_min) + horizon))
    assert course["hot_spot_c"].max() == pytest.approx(plan.predicted_peak_hot_spot_c)
    assert course["load_pu"].max() == pytest.approx(plan.predicted_peak_load_pu)


def test_all_at_once_goes_over_the_limits_the_planner_keeps_to(config, make_station, situation):
    warm = situation.model_copy(update={"ambient_c": 35.0})
    station = make_station(peak_kva=9000)
    surge, start = forecasts(warm.shed_feeders), cold_start(warm.ambient_c)
    limits = config.network.limits
    at_once = predicted_course(all_at_once(warm, station), station, surge, start=start)
    planner = predicted_course(plan_for(config, station, warm), station, surge, start=start)
    assert at_once["load_pu"].max() > limits.load_pu
    assert planner["load_pu"].max() <= limits.load_pu
    assert planner["hot_spot_c"].max() <= limits.hot_spot_c


def test_courses_can_run_to_the_same_end_to_be_drawn_together(config, make_station, situation):
    station = make_station(peak_kva=1000)
    course = predicted_course(
        all_at_once(situation, station),
        station,
        forecasts(situation.shed_feeders),
        after_min=60,
        until_min=300,
        start=cold_start(situation.ambient_c),
    )
    assert len(course) == 300


def test_a_plan_is_checked_against_the_limits_on_its_course(config, make_station, situation):
    warm = situation.model_copy(update={"ambient_c": 35.0})
    station = make_station(peak_kva=9000)
    surge, start = forecasts(warm.shed_feeders), cold_start(warm.ambient_c)
    at_once = with_predicted_peaks(all_at_once(warm, station), station, surge, start=start)
    assert not at_once.safe_plan_found
    assert at_once.predicted_peak_load_pu > config.network.limits.load_pu
    planned = plan_for(config, station, warm)
    checked = with_predicted_peaks(planned, station, surge, start=start)
    assert checked.safe_plan_found
    assert checked.predicted_peak_hot_spot_c == pytest.approx(planned.predicted_peak_hot_spot_c)


def test_a_plan_that_leaves_a_shed_feeder_off_is_not_safe(config, make_station, situation):
    station = make_station(peak_kva=1000)
    plan = all_at_once(situation, station)
    partial = plan.model_copy(update={"steps": plan.steps[:-1]})
    checked = with_predicted_peaks(
        partial, station, forecasts(situation.shed_feeders), start=cold_start(situation.ambient_c)
    )
    assert not checked.safe_plan_found
