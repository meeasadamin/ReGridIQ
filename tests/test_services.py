from datetime import date, timedelta

import pytest

from regridiq import services
from regridiq.services import make_situation


def test_no_feeders_listed_means_all_were_shed(config):
    situation = make_situation(6, 45, 20, day=date(2026, 6, 15))
    assert situation.shed_feeders == tuple(range(1, config.network.feeders.count + 1))
    assert situation.outage_min == 360
    assert situation.restore_at.hour == 20
    assert situation.restore_at.utcoffset() == timedelta(hours=5)


def test_feeders_are_sorted_and_kept_once():
    assert make_situation(2, 40, 12, feeders=[5, 2, 5]).shed_feeders == (2, 5)


def test_unknown_feeders_are_refused():
    with pytest.raises(ValueError, match="No feeder"):
        make_situation(2, 40, 12, feeders=[0, 3])


def test_the_hour_must_be_on_the_clock():
    with pytest.raises(ValueError, match="hour_of_day"):
        make_situation(2, 40, 24)


def test_any_feeder_can_go_first_and_the_evening_still_has_a_safe_plan(config):
    """Putting a small feeder first makes the last ones wait longer, not for ever: with F9
    first, F10 is safe at minute 250, which a 240-minute limit on one wait called "no safe
    plan"."""
    for first in range(1, config.network.feeders.count + 1):
        situation = make_situation(6, 45, 20, pinned_first=[first], day=date(2027, 1, 2))
        plan = services.make_plan(situation)
        assert plan.safe_plan_found, f"F{first} first: {plan.note}"
        assert plan.steps[0].feeder_id == first
        assert plan.left_off == ()


@pytest.mark.parametrize(
    ("day", "outage_hours", "hour", "first"),
    [
        (date(2027, 1, 2), 6, 18, []),
        (date(2027, 1, 2), 6, 18, [9]),
        (date(2027, 6, 15), 2, 20, [9]),
        (date(2027, 6, 15), 6, 18, []),
    ],
)
def test_a_plan_called_safe_is_within_the_limits_every_minute(day, outage_hours, hour, first):
    """Between two switches far apart, the load already on can go over a limit by itself (at
    48 °C, towards midnight). Those minutes count too."""
    plan = services.make_plan(make_situation(outage_hours, 48, hour, pinned_first=first, day=day))
    [course] = services.predicted_courses([plan])
    limits = services.get_station().limits
    within = (
        course["hot_spot_c"].max() <= limits.hot_spot_c + 1e-6
        and course["load_pu"].max() <= limits.load_pu + 1e-6
    )
    assert within or not plan.safe_plan_found
