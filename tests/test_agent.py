import json
from pathlib import Path

import pytest

from regridiq import services
from regridiq.agent.evaluate import load_questions
from regridiq.agent.grounding import invented_numbers, numbers_in, numbers_in_results
from regridiq.agent.tools import TOOL_NAMES, TOOLS, clock_time, read_arguments, run_tool
from regridiq.planner.methods import with_switch_times

ROOT = Path(__file__).resolve().parents[1]


def test_the_four_tools_from_the_plan():
    assert TOOL_NAMES == ("predict_surge", "make_plan", "compare_plans", "explain_step")


@pytest.mark.parametrize("tool", TOOLS, ids=lambda tool: tool["name"])
def test_tool_schemas_are_closed_and_described(tool):
    schema = tool["input_schema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == list(schema["properties"])
    assert all(prop.get("description") for prop in schema["properties"].values())


def test_the_question_file_has_40_questions_on_real_tools():
    questions = load_questions(ROOT / "evals" / "agent_questions.yaml")
    assert len(questions) == 40
    assert len({question.id for question in questions}) == 40
    for question in questions:
        assert set(question.expect_tools) <= set(TOOL_NAMES), question.id
        for name in question.expect_tools:
            tool = next(tool for tool in TOOLS if tool["name"] == name)
            assert set(question.expect_args) <= set(tool["input_schema"]["properties"]), question.id


def test_numbers_are_read_in_western_and_urdu_digits():
    assert numbers_in("Wait 12.5 min, then ۲۰ minutes; peak 1.31 times normal") == [
        12.5,
        20.0,
        1.31,
    ]


def test_a_number_no_tool_gave_is_invented():
    results = [{"mean_customer_wait_min": 11.6, "predicted_peak_hot_spot_c": 114.2}]
    answer = "The average customer waits about 12 minutes; the hot spot peaks at 131 °C."
    assert invented_numbers(answer, question="Plan it", tool_results=results) == [131.0]


def test_tools_refuse_unknown_feeders():
    arguments = {"outage_hours": 6, "ambient_c": 45, "hour_of_day": 20, "feeders": [42]}
    with pytest.raises(ValueError, match="feeder"):
        run_tool("predict_surge", arguments)


HOT_EVENING = {"outage_hours": 6, "ambient_c": 45, "hour_of_day": 20, "feeders": []}


@pytest.mark.parametrize(
    ("name", "extra"),
    [
        ("predict_surge", {}),
        ("make_plan", {"pinned_first": [], "method": "planner"}),
        ("compare_plans", {}),
        ("explain_step", {"step": 1}),
    ],
)
def test_every_result_carries_the_situation_and_the_limits(name, extra):
    result = run_tool(name, {**HOT_EVENING, **extra})
    json.dumps(result)  # goes back to Claude as JSON
    assert result["situation"]["outage_hours"] == 6
    assert result["situation"]["feeders"] == list(range(1, 11))
    assert result["limits"] == {"hot_spot_c": 120.0, "load_pu": 1.5}
    assert result["situation"]["supply_back_at"] == "20:00 (8 pm)"


def test_predict_surge_gives_every_shed_feeder_its_peak_and_the_margin():
    result = run_tool("predict_surge", {**HOT_EVENING, "feeders": [3, 1]})
    assert [row["feeder"] for row in result["feeders"]] == [1, 3]
    assert all(row["peak_with_margin"] >= row["peak"] >= 1 for row in result["feeders"])
    assert all(row["extra_percent"] == round(100 * (row["peak"] - 1)) for row in result["feeders"])
    assert result["safety_margin"] == services.tuned().safety_margin


def test_make_plan_gives_each_step_its_minute_and_reason():
    result = run_tool("make_plan", {**HOT_EVENING, "pinned_first": [], "method": "planner"})
    plan = services.make_plan(services.make_situation(6, 45, 20))
    assert [step["feeder"] for step in result["steps"]] == [s.feeder_id for s in plan.steps]
    assert result["mean_customer_wait_min"] == round(plan.mean_customer_wait_min, 1)
    first = result["steps"][0]
    assert first["why"] == services.explain_step(plan, 1)
    assert first["switch_at_clock"] == "20:00 (8 pm)"


@pytest.mark.parametrize(
    ("minute", "clock"),
    [(0, "20:00 (8 pm)"), (112, "21:52 (9:52 pm)"), (240, "00:00 (12 am), next day")],
)
def test_switch_times_are_also_given_on_the_clock(minute, clock):
    assert clock_time(services.make_situation(6, 45, 20), minute) == clock


def test_compare_plans_quotes_the_peaks_the_compare_page_shows():
    result = run_tool("compare_plans", HOT_EVENING)
    plans = services.compare_plans(services.make_situation(6, 45, 20))
    courses = services.predicted_courses(plans)
    assert [row["method"] for row in result["plans"]] == [plan.method for plan in plans]
    for row, course in zip(result["plans"], courses, strict=True):
        assert row["predicted_peak_hot_spot_c"] == round(course["hot_spot_c"].max(), 1)
        assert row["predicted_peak_load_pu"] == round(course["load_pu"].max(), 2)
    all_at_once, *_, planner = result["plans"]
    assert all_at_once["within_limits"] is False  # 45 °C after 6 hours is too much at once
    for row in result["plans"]:  # worked out from the rounded numbers the agent will quote
        wait = row["mean_customer_wait_min"] - planner["mean_customer_wait_min"]
        assert row["wait_minus_planner_min"] == round(wait, 1)
        hot_spot = row["predicted_peak_hot_spot_c"] - planner["predicted_peak_hot_spot_c"]
        assert row["hot_spot_minus_planner_c"] == round(hot_spot, 1)
        load = row["predicted_peak_load_pu"] - planner["predicted_peak_load_pu"]
        assert row["load_minus_planner_pu"] == round(load, 2)


def test_a_plan_that_leaves_feeders_off_gives_the_agent_no_wait_to_quote(monkeypatch):
    def leave_f8_and_f10_off(situation, method="planner"):
        times = {feeder: 0.0 for feeder in situation.shed_feeders if feeder not in (8, 10)}
        whole = make_plan(situation, method)
        return with_switch_times(whole, services.get_station(), times)

    whole = run_tool("make_plan", {**HOT_EVENING, "pinned_first": [], "method": "all_at_once"})
    assert "feeders_left_off" not in whole
    make_plan = services.make_plan
    monkeypatch.setattr(services, "make_plan", leave_f8_and_f10_off)
    result = run_tool("make_plan", {**HOT_EVENING, "pinned_first": [], "method": "planner"})
    assert result["mean_customer_wait_min"] is None
    assert result["feeders_left_off"] == [8, 10]
    assert result["within_limits"] is False
    compared = run_tool("compare_plans", HOT_EVENING)
    assert all(row["wait_minus_planner_min"] is None for row in compared["plans"])


def test_explain_step_gives_the_numbers_behind_one_step():
    result = run_tool("explain_step", {**HOT_EVENING, "step": 2})
    plan = services.make_plan(services.make_situation(6, 45, 20))
    reason = plan.steps[1].reason
    assert reason is not None
    assert result["feeder"] == plan.steps[1].feeder_id
    assert result["held_back_by"] == reason.held_back_by
    assert result["hot_spot_headroom_c"] == round(reason.hot_spot_headroom_c, 1)
    assert result["why"] == services.explain_step(plan, 2)


@pytest.mark.parametrize(
    ("name", "arguments", "match"),
    [
        ("explain_step", {**HOT_EVENING, "step": 99}, "step"),
        ("open_breaker", HOT_EVENING, "tool"),
        ("predict_surge", {"ambient_c": 45, "hour_of_day": 20, "feeders": []}, "outage_hours"),
        ("predict_surge", {**HOT_EVENING, "outage_hours": 0}, "outage_hours"),
        ("make_plan", {**HOT_EVENING, "pinned_first": [], "method": "guess"}, "method"),
    ],
)
def test_bad_calls_are_refused_with_a_reason(name, arguments, match):
    with pytest.raises(ValueError, match=match):
        run_tool(name, arguments)


def test_thousands_separators_and_urdu_decimal_marks_are_one_number():
    assert numbers_in("2,407 customers; ۱٫۵ times; 20:00") == [2407.0, 1.5, 20.0, 0.0]


def test_numbers_are_found_inside_nested_results_and_their_sentences():
    results = [{"steps": [{"switch_at_min": 112, "why": "waited 112 min, 3 °C under"}]}]
    assert numbers_in_results(results) >= {112.0, 3.0}


def test_a_rounded_number_or_a_percentage_is_not_invented():
    results = [{"peak": 1.25, "safety_margin": 0.1, "wait": 11.6}]
    answer = "Peak about 1.3 times normal, a 10% margin, wait 12 minutes or 11.6."
    assert invented_numbers(answer, question="?", tool_results=results) == []


def test_numbers_from_the_question_and_the_limits_are_allowed():
    answer = "After the 6-hour outage the hot spot stays under 120 °C and 1.5 times rated."
    assert invented_numbers(answer, question="6 hours off", tool_results=[]) == []


def test_numbers_sent_as_text_are_read_as_numbers():
    sent = {
        "outage_hours": "1.5",
        "ambient_c": " 45 ",
        "hour_of_day": "20",
        "feeders": "[2, 5]",
        "pinned_first": ["5"],
        "method": "planner",
    }
    assert read_arguments("make_plan", sent) == {
        "outage_hours": 1.5,
        "ambient_c": 45.0,
        "hour_of_day": 20,
        "feeders": [2, 5],
        "pinned_first": [5],
        "method": "planner",
    }


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("outage_hours", "six"),
        ("ambient_c", "nan"),
        ("hour_of_day", "20.5"),
        ("hour_of_day", "8 pm"),
        ("feeders", "all"),
        ("feeders", ["2", "x"]),
        ("feeders", None),
        ("hour_of_day", True),
    ],
)
def test_text_that_is_not_plainly_a_number_is_left_for_the_tool_to_refuse(key, value):
    arguments = {**HOT_EVENING, key: value}
    assert read_arguments("predict_surge", arguments) == arguments
    with pytest.raises(ValueError, match=key):
        run_tool("predict_surge", arguments)


def test_a_well_formed_call_is_not_changed():
    assert read_arguments("predict_surge", HOT_EVENING) == HOT_EVENING
    assert read_arguments("open_breaker", {"feeder": "3"}) == {"feeder": "3"}
