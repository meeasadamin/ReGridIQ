"""Small helpers the app's pages share."""

import re
from pathlib import Path
from typing import get_args

import pandas as pd
import pytest
import streamlit

from regridiq.domain import Limits, StepReason, SurgeForecast
from regridiq.ui import (
    Accent,
    Icon,
    icon3d,
    level_badge,
    paint_steps,
    peaks,
    same_surge,
    steps_table,
    verdict,
    wait_words,
    within_limits,
)

APP = Path(__file__).resolve().parents[1] / "app"
STYLE = (APP / "assets" / "style.css").read_text(encoding="utf-8")


def test_every_3d_icon_has_its_picture_and_no_picture_is_left_over():
    pictures = {path.stem for path in (APP / "static" / "icons").glob("*.png")}
    assert pictures == set(get_args(Icon))


def test_a_3d_icon_is_decoration_so_a_screen_reader_skips_it():
    """Its alt text is empty: the words beside it already say what it shows."""
    assert icon3d("bolt") == "![](app/static/icons/bolt.png)"


def test_every_accent_has_its_colour_in_the_stylesheet():
    for accent in get_args(Accent):
        assert f'[class*="-{accent}-"]' in STYLE


def test_streamlit_still_builds_the_header_the_stylesheet_paints():
    """The dark header is the one style that leans on Streamlit's own class name. If an
    upgrade renames it, the white logo would be lost on a white header: fail here first."""
    assert "header.stAppHeader" in STYLE
    scripts = (Path(streamlit.__file__).parent / "static" / "static" / "js").glob("*.js")
    assert any("stAppHeader" in script.read_text(encoding="utf-8") for script in scripts)


def test_every_page_has_a_3d_icon_in_the_header():
    """Any page the stylesheet does not name would show the overview's house."""
    for view in (APP / "views").glob("*.py"):
        if view.stem != "home":
            assert f'nav a[href$="/{view.stem}"]' in STYLE


@pytest.mark.parametrize(
    ("value", "colour"), [(60.0, "green"), (113.9, "green"), (114.0, "yellow"), (120.0, "yellow")]
)
def test_a_level_turns_amber_within_five_percent_of_its_limit(value, colour):
    assert level_badge(value, 120, f"{value:g} °C").startswith(f":{colour}-badge[")


def test_a_level_over_its_limit_is_red_and_carries_a_sign_too():
    """Never colour alone: a level over its limit has the error sign as well."""
    badge = level_badge(120.1, 120, "120.1 °C")
    assert badge.startswith(":red-badge[:material/error:")
    assert "120.1 °C" in badge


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


def test_the_painted_steps_keep_every_word_of_the_table(make_station, sample_plan):
    """Colour and bold are added; no feeder, time or number is lost or changed."""
    plan = first_step_explained(sample_plan)
    table = steps_table(plan, make_station())
    painted = paint_steps(table, plan, Limits())
    assert list(painted.columns) == list(table.columns)
    for column in table.columns:
        for plain, coloured in zip(table[column], painted[column], strict=True):
            words = re.sub(r":[a-z]+(-badge)?\[|[*\]]", "", coloured)
            assert words.startswith(plain)


def test_the_painted_steps_mark_the_feeders_the_engineer_put_first(make_station, sample_plan):
    first = sample_plan.steps[0].feeder_id
    situation = sample_plan.situation.model_copy(update={"pinned_first": (first,)})
    plan = sample_plan.model_copy(update={"situation": situation})
    feeders = paint_steps(steps_table(plan, make_station()), plan, Limits())["Feeder"]
    assert ["goes first" in feeder for feeder in feeders] == [
        step.feeder_id == first for step in plan.steps
    ]


def test_the_average_wait_says_who_is_still_off_instead_of_a_number(make_station, sample_plan):
    """An average over the feeders switched on would read "0.0 min" on a plan that gave up."""
    assert wait_words(sample_plan, make_station()) == ("7.5 min", "per customer")
    gave_up = sample_plan.model_copy(
        update={"steps": sample_plan.steps[:2], "mean_customer_wait_min": None}
    )
    assert wait_words(gave_up, make_station()) == (
        "Not known",
        "F1, F2 still off: 3,000 customers",
    )
