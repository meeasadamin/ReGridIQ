"""Small helpers the app's pages share."""

import pandas as pd
import pytest

from regridiq.domain import Limits, StepReason, SurgeForecast
from regridiq.ui import peaks, same_surge, steps_table, verdict, within_limits


def test_a_plan_within_the_limits_gets_a_green_badge_that_says_so():
    badge = verdict(True)
    assert badge.startswith(":green-badge[")
    assert "Within limits" in badge


def test_a_plan_over_a_limit_gets_a_red_badge_that_says_so():
    """Never colour alone: the words say it too."""
    badge = verdict(False)
    assert badge.startswith(":red-badge[")
    assert "Over a limit" in badge


def forecast(feeder_id, peak, with_margin):
    return SurgeForecast(
        feeder_id=feeder_id, peak=peak, peak_with_margin=with_margin, hold_min=20, fade_min=60
    )


def test_feeders_with_the_same_surge_are_said_once():
    """The page writes one line instead of ten identical rows."""
    same = same_surge([forecast(1, 1.751, 1.831), forecast(2, 1.749, 1.829)])
    assert same is not None
    assert round(same.peak, 2) == 1.75


def test_feeders_with_different_surges_get_a_row_each():
    assert same_surge([forecast(1, 1.75, 1.83), forecast(2, 1.62, 1.70)]) is None


def course(hot_spot_c, load_pu):
    return pd.DataFrame(
        {"minute": [0, 1], "hot_spot_c": [60.0, hot_spot_c], "load_pu": [0.2, load_pu]}
    )


def test_a_peak_over_its_limit_is_said_in_words():
    hot_spot, load = peaks(course(139.4, 1.40), Limits())
    assert (hot_spot.value, hot_spot.limit, hot_spot.over) == ("139 °C", "120 °C", True)
    assert (load.value, load.limit, load.over) == ("1.40× rated", "1.5× rated", False)


def test_a_peak_just_over_the_limit_never_reads_as_the_limit_itself():
    """120.4 °C rounds to 120 °C: shown that way beside "over the 120 °C limit" it would read
    as a contradiction, so it keeps its decimal."""
    [hot_spot, _] = peaks(course(120.4, 1.0), Limits())
    assert (hot_spot.value, hot_spot.over) == ("120.4 °C", True)


@pytest.mark.parametrize(
    ("hot_spot_c", "load_pu"),
    [(120.04, 1.0), (120.06, 1.0), (119.6, 1.504), (100.0, 1.506), (139.4, 1.62)],
)
def test_a_peak_is_over_exactly_when_the_plan_is_not_within_the_limits(hot_spot_c, load_pu):
    """The tiles and the badge above them must agree."""
    shown = peaks(course(hot_spot_c, load_pu), Limits())
    assert any(peak.over for peak in shown) is not within_limits(
        course(hot_spot_c, load_pu), Limits()
    )


def first_step_explained(plan):
    """The planner's first switch, safe straight away: what the code fills in for a step."""
    reason = StepReason(
        waited_min=0,
        held_back_by="nothing",
        predicted_peak_hot_spot_c=60.4,
        predicted_peak_load_pu=0.19,
        hot_spot_headroom_c=59.6,
        load_headroom_pu=1.31,
    )
    first = plan.steps[0].model_copy(update={"reason": reason})
    return plan.model_copy(update={"steps": (first, *plan.steps[1:])})


def test_the_steps_table_gives_each_number_a_column_of_its_own(make_station, sample_plan):
    table = steps_table(first_step_explained(sample_plan), make_station())
    assert table.index.name == "Step"
    assert list(table.columns) == [
        "Feeder",
        "Customers",
        "Switch on at",
        "Why then",
        "Peak hot spot",
        "Peak load",
    ]
    explained, unexplained = table.iloc[0], table.iloc[1]
    assert explained["Switch on at"] == "20:00"
    assert (explained["Why then"], explained["Peak hot spot"], explained["Peak load"]) == (
        "Safe straight away",
        "60 °C",
        "0.19× rated",
    )
    assert (unexplained["Why then"], unexplained["Peak hot spot"]) == ("-", "-")


def test_the_steps_table_names_local_transformers_only_when_one_needs_checking(
    make_station, sample_plan
):
    station = make_station()
    assert "Check locals" not in steps_table(sample_plan, station).columns
    first = sample_plan.steps[0].model_copy(update={"local_transformers_to_check": ("F4-L1",)})
    flagged = sample_plan.model_copy(update={"steps": (first, *sample_plan.steps[1:])})
    table = steps_table(flagged, station)
    assert table["Check locals"].tolist()[:2] == ["F4-L1", ""]
