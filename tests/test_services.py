from datetime import date, timedelta

import pytest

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
