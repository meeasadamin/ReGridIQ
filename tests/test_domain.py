from datetime import datetime

import pytest
from pydantic import ValidationError

from regridiq.domain import PAKISTAN_TIME, Plan, Situation
from regridiq.steps import BUILD_STEPS, NotBuiltYet

WHEN = datetime(2026, 6, 15, 20, tzinfo=PAKISTAN_TIME)


def test_a_pinned_feeder_must_have_been_shed():
    with pytest.raises(ValidationError, match="not shed"):
        Situation(
            restore_at=WHEN, outage_min=120, ambient_c=40, shed_feeders=(1, 2), pinned_first=(3,)
        )


def test_a_feeder_cannot_be_listed_twice():
    with pytest.raises(ValidationError, match="twice"):
        Situation(restore_at=WHEN, outage_min=120, ambient_c=40, shed_feeders=(1, 1))


def test_an_outage_has_a_length():
    with pytest.raises(ValidationError, match="greater than 0"):
        Situation(restore_at=WHEN, outage_min=0, ambient_c=40, shed_feeders=(1,))


def test_a_switch_time_reads_as_a_clock_time(situation):
    """Supply can come back at 20:00 in the situation fixture."""
    assert situation.clock(0) == "20:00"
    assert situation.clock(112) == "21:52"
    assert situation.clock(111.6) == "21:52"


def test_a_switch_after_midnight_says_it_is_the_next_day(situation):
    assert situation.clock(386) == "02:26 next day"


def test_records_cannot_be_changed_once_made(situation):
    with pytest.raises(ValidationError, match="frozen"):
        situation.ambient_c = 50


def test_a_plan_survives_a_round_trip_through_json(sample_plan):
    assert Plan.model_validate_json(sample_plan.model_dump_json()) == sample_plan


def test_a_station_finds_its_feeders(make_station):
    station = make_station()
    assert station.feeder(2).customers == 2000
    with pytest.raises(KeyError):
        station.feeder(99)


def test_there_are_seven_build_steps():
    assert sorted(BUILD_STEPS) == list(range(1, 8))
    with pytest.raises(ValueError, match="no build step"):
        NotBuiltYet(8, "anything")


def test_not_built_yet_names_its_step():
    error = NotBuiltYet(3, "the planner")
    assert error.step == 3
    assert BUILD_STEPS[3] in str(error)
    assert isinstance(error, NotImplementedError)
