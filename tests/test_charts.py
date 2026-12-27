"""The app's charts (build step 5)."""

import json

import pandas as pd

from regridiq.charts import course_chart, diagram_rows, station_diagram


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
    assert rows.loc[4, "when"] == "min 0"
    assert rows.loc[2, "when"] == "min 15"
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
