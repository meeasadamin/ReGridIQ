"""Plain-English reasons built from the plan's own numbers (build step 5)."""

import pytest

from regridiq.domain import PlanStep, StepReason
from regridiq.planner.explain import describe_plan, describe_step

pytestmark = pytest.mark.pending(step=5)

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
