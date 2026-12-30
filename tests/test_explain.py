"""Plain-English reasons built from the plan's own numbers (build step 5)."""

from regridiq.domain import PlanStep, StepReason
from regridiq.planner.explain import (
    describe_plan,
    describe_reason,
    describe_step,
    describe_timing,
)

REASON = StepReason(
    waited_min=5,
    held_back_by="hot_spot",
    predicted_peak_hot_spot_c=114.2,
    predicted_peak_load_pu=1.31,
    hot_spot_headroom_c=5.8,
    load_headroom_pu=0.19,
)


def test_a_step_names_its_feeder_its_minute_and_what_held_it_back(make_station):
    step = PlanStep(order=2, feeder_id=3, switch_at_min=12, reason=REASON)
    text = describe_step(step, make_station())
    assert "Feeder 3" in text
    assert "12" in text
    assert "hot spot" in text.lower()
    assert "114" in text


def test_a_plan_gets_one_line_per_step(make_station, sample_plan):
    assert len(describe_plan(sample_plan, make_station())) == len(sample_plan.steps)


def test_an_unsafe_plan_says_so_first(make_station, sample_plan):
    unsafe = sample_plan.model_copy(update={"safe_plan_found": False})
    lines = describe_plan(unsafe, make_station())
    assert len(lines) == len(unsafe.steps) + 1
    assert "no safe plan" in lines[0].lower()


def test_a_step_that_did_not_wait_says_so_and_names_local_transformers_to_check(make_station):
    reason = REASON.model_copy(update={"waited_min": 0, "held_back_by": "nothing"})
    step = PlanStep(
        order=1, feeder_id=2, switch_at_min=0, reason=reason, local_transformers_to_check=("F2-L1",)
    )
    text = describe_step(step, make_station())
    assert "straight away" in text
    assert "F2-L1" in text


def test_a_step_of_a_simpler_method_has_no_reason_to_give(make_station):
    """All at once, fixed delay and lookup table follow a timetable, so a step has no numbers."""
    text = describe_step(PlanStep(order=1, feeder_id=4, switch_at_min=30), make_station())
    assert "Feeder 4" in text
    assert "30" in text


def test_a_peak_right_at_the_limit_says_so(make_station):
    reason = REASON.model_copy(
        update={"predicted_peak_hot_spot_c": 119.8, "hot_spot_headroom_c": 0.2}
    )
    text = describe_step(
        PlanStep(order=3, feeder_id=1, switch_at_min=112, reason=reason), make_station()
    )
    assert "at the limit" in text
    assert "0 °C under" not in text


def test_the_reason_alone_leaves_out_the_feeder_and_the_minute(make_station):
    """For the plan table, whose other columns already say which feeder and when."""
    step = PlanStep(order=2, feeder_id=3, switch_at_min=12, reason=REASON)
    reason = describe_reason(step)
    assert reason == (
        "Waited 5 min for the hot spot to cool; predicted peak 114 °C, 6 °C under the limit, "
        "and 1.31 times rated load."
    )
    assert describe_step(step, make_station()).endswith(reason[0].lower() + reason[1:])


def test_a_step_of_a_simpler_method_has_no_reason_alone_either():
    assert describe_reason(PlanStep(order=1, feeder_id=4, switch_at_min=30)) == ""


def test_the_timing_alone_says_how_long_the_step_waited_and_for_what():
    """For the plan table's "Why then" column; the peaks get columns of their own."""
    step = PlanStep(order=2, feeder_id=3, switch_at_min=12, reason=REASON)
    assert describe_timing(step) == "Waited 5 min for the hot spot to cool"
    assert describe_reason(step).startswith(describe_timing(step) + ";")


def test_a_step_that_did_not_wait_was_safe_straight_away():
    reason = REASON.model_copy(update={"waited_min": 0, "held_back_by": "nothing"})
    step = PlanStep(order=1, feeder_id=2, switch_at_min=0, reason=reason)
    assert describe_timing(step) == "Safe straight away"


def test_a_step_of_a_simpler_method_has_no_timing_to_explain():
    assert describe_timing(PlanStep(order=1, feeder_id=4, switch_at_min=30)) == ""
