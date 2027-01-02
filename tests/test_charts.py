"""The app's charts (build step 5)."""

import json

import pandas as pd
import pytest

from regridiq.charts import (
    LATER_SHADE,
    MUTED_BAR,
    PRIMARY_TEXT,
    SERIES_COLOURS,
    SWITCH_TIME_RAMP,
    course_chart,
    diagram_rows,
    method_bars,
    station_diagram,
    surge_chart,
)


def course(peak):
    return pd.DataFrame(
        {"minute": [0, 1, 2], "load_pu": [1.0, peak, 1.1], "hot_spot_c": [90.0, 100.0, 95.0]}
    )


def test_the_course_chart_draws_each_plan_and_names_the_limit():
    chart = course_chart(
        {"Planner": course(1.3), "All at once": course(1.9)},
        "load_pu",
        limit=1.5,
        limit_label="Limit 1.5x rated",
        title="Load (x rated)",
    )
    spec = json.dumps(chart.to_dict())
    assert "Planner" in spec
    assert "All at once" in spec
    assert "Limit 1.5x rated" in spec


def test_each_plan_keeps_its_colour_in_dark_mode_too():
    light = course_chart({"Planner": course(1.3)}, "load_pu", limit=1.5, limit_label="", title="")
    dark = course_chart(
        {"Planner": course(1.3)}, "load_pu", limit=1.5, limit_label="", title="", theme="dark"
    )
    assert "#257de0" in json.dumps(light.to_dict())
    assert "#338ced" in json.dumps(dark.to_dict())


def test_the_station_diagram_says_when_each_feeder_comes_back(make_station, sample_plan):
    """Feeder 5 was not shed; the plan stopped before feeder 1 ("no safe plan")."""
    station = make_station(count=5)
    stopped = sample_plan.model_copy(
        update={"steps": sample_plan.steps[:3], "safe_plan_found": False}
    )
    rows = diagram_rows(station, stopped).set_index("feeder_id")
    assert rows.loc[4, "when"] == "20:00"  # supply can come back at 20:00
    assert rows.loc[2, "when"] == "20:15"
    assert rows.loc[1, "when"] == "engineer decides"
    assert rows.loc[5, "when"] == "stayed on"
    assert rows.loc[3, "customers"] == "3,000"


def test_the_station_diagram_names_the_transformer_and_every_feeder(make_station, sample_plan):
    spec = json.dumps(station_diagram(make_station(), sample_plan).to_dict())
    assert "Grid transformer" in spec
    for name in ("F1", "F2", "F3", "F4"):
        assert name in spec


def test_the_locals_row_appears_only_when_a_local_transformer_needs_checking(
    make_station, sample_plan
):
    station = make_station()
    assert "Locals to check" not in json.dumps(station_diagram(station, sample_plan).to_dict())
    first = sample_plan.steps[0].model_copy(update={"local_transformers_to_check": ("F4-L1",)})
    flagged = sample_plan.model_copy(update={"steps": (first, *sample_plan.steps[1:])})
    assert "Locals to check" in json.dumps(station_diagram(station, flagged).to_dict())


def test_the_station_diagram_shows_a_hospital_for_a_feeder_put_first(make_station, sample_plan):
    station = make_station()
    assert "hospital.png" not in json.dumps(station_diagram(station, sample_plan).to_dict())
    first = sample_plan.steps[0].feeder_id
    situation = sample_plan.situation.model_copy(update={"pinned_first": (first,)})
    pinned = sample_plan.model_copy(update={"situation": situation})
    rows = diagram_rows(station, pinned).set_index("feeder_id")
    assert rows.loc[first, "picture"].endswith("hospital.png")
    assert rows["picture"].str.endswith("hospital.png").sum() == 1


def vertical_range(spec):
    """The diagram's y domain: every layer shares one."""
    [domain] = {
        tuple(layer["encoding"]["y"]["scale"]["domain"])
        for layer in spec["layer"]
        if "scale" in layer.get("encoding", {}).get("y", {})
    }
    return domain


def test_without_the_locals_row_the_diagram_is_shorter_not_emptier(make_station, sample_plan):
    """The diagram ends just below its last row, at the same scale: no blank band where the
    locals row would be, and the rows keep their spacing."""
    station = make_station()
    first = sample_plan.steps[0].model_copy(update={"local_transformers_to_check": ("F4-L1",)})
    flagged = sample_plan.model_copy(update={"steps": (first, *sample_plan.steps[1:])})
    plain = station_diagram(station, sample_plan).to_dict()
    with_locals = station_diagram(station, flagged).to_dict()
    assert plain["height"] < with_locals["height"]
    (plain_bottom, top), (locals_bottom, _) = vertical_range(plain), vertical_range(with_locals)
    assert plain_bottom > locals_bottom
    scale = plain["height"] / (top - plain_bottom)
    assert abs(with_locals["height"] / (top - locals_bottom) - scale) < 1


def surge_curve():
    """Four outage lengths, stored in the order the surge measurement happens to give them."""
    buckets = ["120-240 min", "240-720 min", "30-75 min", "75-120 min"]
    return pd.DataFrame(
        [{"outage_bucket": b, "minute": m, "ratio": 1.0 + m / 10} for b in buckets for m in (0, 1)]
    )


def colour_of(spec):
    [lines] = [layer for layer in spec["layer"] if layer["mark"]["type"] == "line"]
    return lines["encoding"]["color"]


def test_the_surge_chart_lists_outage_lengths_shortest_first():
    colour = colour_of(surge_chart(surge_curve()).to_dict())
    assert colour["title"] == "Outage length"
    assert colour["scale"]["domain"] == ["30-75 min", "75-120 min", "120-240 min", "240-720 min"]


def test_the_surge_chart_darkens_with_outage_length_in_one_blue():
    for theme in ("light", "dark"):
        colours = colour_of(surge_chart(surge_curve(), theme=theme).to_dict())["scale"]["range"]
        assert len(colours) == 4
        assert (colours[0], colours[-1]) == SWITCH_TIME_RAMP[theme]  # the shortest, the longest


def test_the_surge_chart_marks_normal_load():
    spec = json.dumps(surge_chart(surge_curve()).to_dict())
    assert "normal" in spec


def methods():
    """Over-limit shares in the order the page lists the methods, the planner last."""
    return pd.DataFrame(
        {
            "method": ["All at once", "One fixed delay", "Lookup table", "Planner"],
            "share": [0.049, 0.016, 0.014, 0.010],
        }
    )


def bars(theme="light"):
    chart = method_bars(methods(), "share", value_format=".1%", highlight="Planner", theme=theme)
    return chart.to_dict()


def test_the_method_bars_pick_out_the_planner_and_grey_the_rest():
    spec = json.dumps(bars())
    assert SERIES_COLOURS["light"][0] in spec
    assert MUTED_BAR["light"] in spec
    assert "Planner" in spec


def test_the_method_bars_keep_the_methods_in_the_order_given():
    [bar] = [layer for layer in bars()["layer"] if layer["mark"]["type"] == "bar"]
    assert bar["encoding"]["y"]["sort"] == methods()["method"].tolist()


def test_the_method_bars_write_each_value_at_its_bar():
    [text] = [layer for layer in bars()["layer"] if layer["mark"]["type"] == "text"]
    assert text["encoding"]["text"]["format"] == ".1%"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_method_names_read_like_the_values_beside_them(theme):
    """Text wears the text colour: the names are as dark and as large as the values."""
    [bar] = [layer for layer in bars(theme)["layer"] if layer["mark"]["type"] == "bar"]
    [text] = [layer for layer in bars(theme)["layer"] if layer["mark"]["type"] == "text"]
    axis = bar["encoding"]["y"]["axis"]
    assert axis["labelColor"] == text["mark"]["color"] == PRIMARY_TEXT[theme]
    assert axis["labelFontSize"] == text["mark"]["fontSize"]


def test_the_method_bars_have_their_own_dark_steps():
    spec = json.dumps(bars("dark"))
    assert SERIES_COLOURS["dark"][0] in spec
    assert MUTED_BAR["dark"] in spec


def lightness(colour: str) -> float:
    """Roughly how light a colour looks: enough to tell which of two blues is darker."""
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_caption_word_for_later_matches_the_colours_of_the_ramp(theme):
    """The ramp runs light to dark on a light page and dark to light on a dark one, so
    the captions that explain it must say which."""
    early, late = SWITCH_TIME_RAMP[theme]
    expected = "darker" if lightness(late) < lightness(early) else "lighter"
    assert LATER_SHADE[theme] == expected
