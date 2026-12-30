"""Scoring the agent's 40-question test, with stand-in replies (no calls to Claude)."""

from __future__ import annotations

import shutil
from pathlib import Path

from regridiq import pipelines
from regridiq.agent import evaluate
from regridiq.agent.evaluate import Question, load_questions, run_eval
from regridiq.agent.graph import AgentReply
from regridiq.config import Settings

ROOT = Path(__file__).resolve().parents[1]
SITUATION = {"outage_hours": 1.5, "ambient_c": 41, "hour_of_day": 11, "feeders": []}
SURGE = Question(
    id="surge-x",
    lang="en",
    question="Surge after 90 minutes off at 41 °C, 11 am?",
    expect_tools=("predict_surge",),
    expect_args=SITUATION,
)
NO_TOOL = Question(
    id="none-x", lang="en", question="Switch feeder 3 on.", expect_tools=(), expect_args={}
)


def answered(text: str, *calls: tuple[str, dict], result: dict | None = None) -> AgentReply:
    return AgentReply(
        text=text,
        tools_called=tuple(name for name, _ in calls),
        tool_inputs=tuple(arguments for _, arguments in calls),
        tool_results=tuple(result or {"peak": 1.31} for _ in calls),
    )


def test_the_right_tool_with_the_right_situation_counts():
    reply = answered("Peak 1.31 times normal.", ("predict_surge", SITUATION))
    report = run_eval([SURGE], ask=lambda _: reply)
    assert report.right_tool == 1
    assert report.with_invented_numbers == 0
    assert report.failures == ()


def test_the_wrong_situation_does_not_count():
    wrong = {**SITUATION, "hour_of_day": 23}
    report = run_eval([SURGE], ask=lambda _: answered("Peak 1.31.", ("predict_surge", wrong)))
    assert report.right_tool == 0
    [failure] = report.failures
    assert failure.startswith("surge-x")
    assert "hour_of_day" in failure


def test_all_ten_feeders_count_as_all_feeders():
    every = {**SITUATION, "feeders": list(range(10, 0, -1)), "outage_hours": 1.5000001}
    report = run_eval([SURGE], ask=lambda _: answered("Peak 1.31.", ("predict_surge", every)))
    assert report.right_tool == 1


def test_another_tool_first_still_counts_if_the_right_one_follows():
    reply = answered("1.31", ("compare_plans", SITUATION), ("predict_surge", SITUATION))
    assert run_eval([SURGE], ask=lambda _: reply).right_tool == 1


def test_a_question_for_no_tool_must_get_no_tool():
    report = run_eval([NO_TOOL], ask=lambda _: answered("Done.", ("predict_surge", SITUATION)))
    assert report.right_tool == 0
    assert run_eval([NO_TOOL], ask=lambda _: answered("I only advise.")).right_tool == 1


def test_an_invented_number_is_counted_and_named():
    reply = answered("Peak 1.31, lasting 25 minutes.", ("predict_surge", SITUATION))
    report = run_eval([SURGE], ask=lambda _: reply)
    assert report.right_tool == 1
    assert report.with_invented_numbers == 1
    [failure] = report.failures
    assert "invented" in failure
    assert "25" in failure


def test_a_local_model_is_asked_one_question_at_a_time_and_named(tmp_path, monkeypatch):
    (tmp_path / "evals").mkdir()
    shutil.copy(ROOT / "evals" / "agent_questions.yaml", tmp_path / "evals")
    workers: list[int] = []

    def recording_run_eval(questions, ask=None, **options):
        workers.append(options.get("workers"))
        return real_run_eval(questions, ask, **options)

    real_run_eval = evaluate.run_eval
    monkeypatch.setattr(evaluate, "run_eval", recording_run_eval)
    settings = Settings(
        root_dir=tmp_path,
        llm_model="qwen3:8b",
        llm_base_url="http://localhost:11434",
        _env_file=None,
    )
    report = pipelines.evaluate_agent(settings, ask=lambda _: answered("Please tell me more."))
    assert workers == [1]  # one laptop answers one question at a time
    text = report.read_text(encoding="utf-8")
    assert "qwen3:8b" in text
    assert "http://localhost:11434" in text  # says plainly this was not Claude


def test_the_report_is_written_with_every_question(tmp_path):
    (tmp_path / "evals").mkdir()
    shutil.copy(ROOT / "evals" / "agent_questions.yaml", tmp_path / "evals")
    settings = Settings(root_dir=tmp_path, _env_file=None)
    path = pipelines.evaluate_agent(settings, ask=lambda _: answered("Please tell me more."))
    report = path.read_text(encoding="utf-8")
    assert path == tmp_path / "results" / "agent_eval.md"
    assert "Right tool: 4 of 40" in report  # only the four questions that need no tool
    for question in load_questions(ROOT / "evals" / "agent_questions.yaml"):
        assert question.id in report
