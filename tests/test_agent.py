from pathlib import Path

import pytest

from regridiq.agent.evaluate import load_questions
from regridiq.agent.grounding import invented_numbers, numbers_in
from regridiq.agent.tools import TOOL_NAMES, TOOLS, run_tool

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


@pytest.mark.pending(step=6)
def test_numbers_are_read_in_western_and_urdu_digits():
    assert numbers_in("Wait 12.5 min, then ۲۰ minutes; peak 1.31 times normal") == [
        12.5,
        20.0,
        1.31,
    ]


@pytest.mark.pending(step=6)
def test_a_number_no_tool_gave_is_invented():
    results = [{"mean_customer_wait_min": 11.6, "predicted_peak_hot_spot_c": 114.2}]
    answer = "The average customer waits about 12 minutes; the hot spot peaks at 131 °C."
    assert invented_numbers(answer, question="Plan it", tool_results=results) == [131.0]


@pytest.mark.pending(step=6)
def test_tools_refuse_unknown_feeders():
    arguments = {"outage_hours": 6, "ambient_c": 45, "hour_of_day": 20, "feeders": [42]}
    with pytest.raises(ValueError, match="feeder"):
        run_tool("predict_surge", arguments)
