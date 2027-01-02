"""The three simpler methods and what every method shares (build step 3).

make_station gives feeder i 1,000 x i customers, so the order by customers is 4, 3, 2, 1.
"""

import pytest

from regridiq.domain import PlanStep
from regridiq.planner.methods import (
    LookupTable,
    all_at_once,
    fixed_delay,
    lookup_table,
    mean_customer_wait,
    switching_order,
    with_switch_times,
)

TABLE = LookupTable(
    outage_edges_h=(2, 4, 6),
    ambient_edges_c=(35, 40, 45),
    waits_min=((0, 1, 2, 3), (4, 5, 6, 7), (8, 9, 10, 11), (12, 13, 14, 15)),
)


def test_pinned_feeders_go_first_then_the_most_customers(make_station, situation):
    assert switching_order(situation, make_station()) == [4, 3, 2, 1]
    pinned = situation.model_copy(update={"pinned_first": (1, 3)})
    assert switching_order(pinned, make_station()) == [1, 3, 4, 2]


def test_the_wait_is_weighted_by_customers(make_station):
    steps = [
        PlanStep(order=1, feeder_id=4, switch_at_min=0),
        PlanStep(order=2, feeder_id=3, switch_at_min=10),
    ]
    assert mean_customer_wait(make_station(), steps) == pytest.approx(3000 * 10 / 7000)


def test_all_at_once_switches_everything_at_minute_0(make_station, situation):
    plan = all_at_once(situation, make_station())
    assert plan.method == "all_at_once"
    assert [s.switch_at_min for s in plan.steps] == [0, 0, 0, 0]
    assert plan.mean_customer_wait_min == 0


def test_a_fixed_delay_spaces_the_feeders_evenly(make_station, situation):
    plan = fixed_delay(situation, make_station(), 15)
    assert [s.feeder_id for s in plan.steps] == [4, 3, 2, 1]
    assert [s.order for s in plan.steps] == [1, 2, 3, 4]
    assert [s.switch_at_min for s in plan.steps] == [0, 15, 30, 45]
    assert plan.mean_customer_wait_min == pytest.approx((3000 * 15 + 2000 * 30 + 1000 * 45) / 10000)


@pytest.mark.parametrize(
    ("outage_h", "ambient_c", "wait"),
    [(1, 20, 0), (5, 42, 10), (6, 45, 15), (2, 35, 5), (7.5, 30, 12)],
)
def test_the_lookup_table_picks_the_cell_an_edge_starts(outage_h, ambient_c, wait):
    """Cells: under 2 h, 2-4 h, 4-6 h, 6 h and over (and the same for °C)."""
    assert TABLE.wait_for(outage_h, ambient_c) == wait


def test_the_lookup_table_method_uses_the_cell_for_this_situation(make_station, situation):
    plan = lookup_table(situation, make_station(), TABLE)  # 6 h at 45 °C: 15 min
    assert [s.switch_at_min for s in plan.steps] == [0, 15, 30, 45]


def test_the_engineer_can_change_the_switch_times(make_station, sample_plan):
    """New times reorder the steps; a feeder with no time is left out. The planner's
    reasons no longer apply, so they go."""
    changed = with_switch_times(sample_plan, make_station(), {4: 0, 3: 30, 2: 10, 1: None})
    assert [s.feeder_id for s in changed.steps] == [4, 2, 3]
    assert [s.order for s in changed.steps] == [1, 2, 3]
    assert [s.switch_at_min for s in changed.steps] == [0, 10, 30]
    assert all(s.reason is None for s in changed.steps)
    assert "changed by the engineer" in changed.note


def test_the_average_wait_counts_every_customer_or_is_not_known(make_station, sample_plan):
    """Leaving a feeder off must not make the wait look shorter: its customers still wait."""
    everyone = with_switch_times(sample_plan, make_station(), {4: 0, 3: 30, 2: 10, 1: 60})
    assert everyone.left_off == ()
    assert everyone.mean_customer_wait_min == pytest.approx(
        (2000 * 10 + 3000 * 30 + 1000 * 60) / 10000
    )
    one_off = with_switch_times(sample_plan, make_station(), {4: 0, 3: 30, 2: 10, 1: None})
    assert one_off.left_off == (1,)
    assert one_off.mean_customer_wait_min is None
    none_on = with_switch_times(sample_plan, make_station(), {})
    assert none_on.left_off == (1, 2, 3, 4)
    assert none_on.mean_customer_wait_min is None
