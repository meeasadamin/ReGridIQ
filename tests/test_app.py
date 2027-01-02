import re
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from regridiq.agent import graph
from regridiq.config import get_settings
from regridiq.db.models import DecisionRecord
from regridiq.db.repository import list_history
from regridiq.db.session import default_engine
from regridiq.domain import Plan

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "streamlit_app.py"
VIEWS = sorted((ROOT / "app" / "views").glob("*.py"))


def open_app() -> AppTest:
    return AppTest.from_file(str(APP), default_timeout=60).run()


def open_page(name: str, app: AppTest | None = None) -> AppTest:
    """A page as the app shows it: through the navigation, after the app's own first run."""
    app = app or open_app()
    app.switch_page(f"views/{name}.py")
    return app.run()


@pytest.mark.parametrize("view", VIEWS, ids=lambda path: path.stem)
def test_every_page_runs_without_errors(view, isolated_db):
    page = open_page(view.stem)
    assert not page.exception


@pytest.mark.parametrize("view", VIEWS, ids=lambda path: path.stem)
def test_no_input_has_a_picture_in_its_label(view, isolated_db):
    """Streamlit hands an input's label to screen readers as plain text: a picture in it would
    be read out as its address."""
    page = open_page(view.stem)
    inputs = [*page.number_input, *page.selectbox, *page.multiselect, *page.pills]
    inputs += [*page.segmented_control, *page.text_input, *page.button]
    assert not [widget.label for widget in inputs if "![" in widget.label]


def test_the_app_opens_on_the_home_page(isolated_db):
    app = open_app()
    assert not app.exception
    assert app.title[0].value == "ReGridIQ"


def test_the_home_page_leads_with_the_results_on_the_simulated_outages(isolated_db):
    """results/methods_test.csv: the planner went over a limit in 1.0% of 1,000 outages, and
    customers waited 0.6 min on average."""
    values = [metric.value for metric in open_app().metric]
    assert "1.0%" in values
    assert "0.6 min" in values


def test_the_situation_carries_over_from_one_page_to_the_next(isolated_db):
    page = open_page("plan")
    page.number_input(key="situation-outage").set_value(3.0).run()
    page = open_page("what_if", page)
    assert page.number_input(key="situation-outage").value == 3.0


def test_a_feeder_put_first_is_named_as_everywhere_else_and_marked_in_the_steps(isolated_db):
    page = open_page("plan")
    first = page.multiselect(key="situation-pinned")
    assert first.options[:2] == ["F1", "F2"]
    page = first.set_value([9]).run()
    assert not page.exception
    feeders = page.table[0].value["Feeder"].tolist()
    assert "F9" in feeders[0]
    # How many of the rest are safe to switch on depends on the day the test runs.
    assert not any("goes first" in feeder for feeder in feeders[1:])


def test_the_what_if_page_draws_the_hot_spot_and_the_load(isolated_db):
    page = open_page("what_if")
    assert not page.exception
    assert len(page.get("vega_lite_chart")) == 2


def test_the_what_if_page_says_in_words_which_peak_is_over_its_limit(isolated_db):
    """The default, a 6-hour outage at 45 °C: switched on all at once, the hot spot passes
    120 °C; the planner stays at the limit."""
    page = open_page("what_if")
    deltas = {(metric.label, metric.delta) for metric in page.metric if metric.delta}
    assert ("Peak hot spot", "over the 120 °C limit") in deltas
    assert ("Peak hot spot", "limit 120 °C") in deltas


def test_the_compare_page_draws_the_simulated_outages_for_each_measure(isolated_db):
    page = open_page("compare")
    assert not page.exception
    assert len(page.get("vega_lite_chart")) == 2  # over a limit, and the wait


def test_the_compare_page_predicts_the_peaks_of_every_method(isolated_db):
    page = open_page("compare")
    assert not page.exception
    one_situation = page.table[-1].value
    assert len(one_situation) == 4
    assert one_situation["Peak hot spot (°C)"].notna().all()
    assert one_situation["Peak load (times rated)"].notna().all()
    assert one_situation["Limits"].str.contains("Within limits|Over a limit").all()


def run_plan_page():
    return open_page("plan")


def saved_history():
    with Session(default_engine()) as session:
        return list_history(session)


def test_an_engineer_approves_the_plan_and_it_is_saved(isolated_db):
    page = run_plan_page()
    page.text_input(key="plan-engineer").input("A. Engineer")
    page.button(key="plan-save").click().run()
    assert not page.exception
    [entry] = saved_history()
    assert entry.decision == "approve"
    assert entry.engineer == "A. Engineer"


def test_a_decision_without_a_name_is_not_saved(isolated_db):
    page = run_plan_page()
    page.button(key="plan-save").click().run()
    assert page.error
    assert saved_history() == []


def test_the_plan_page_draws_the_station(isolated_db):
    assert len(run_plan_page().get("vega_lite_chart")) == 1


def test_the_plan_page_says_when_the_last_feeder_is_back_as_a_time_of_day(isolated_db):
    """Supply back at 20:00 by default; the last of ten feeders comes back hours later."""
    [last] = [metric for metric in run_plan_page().metric if metric.label == "Last feeder back"]
    assert re.fullmatch(r"\d\d:\d\d( next day)?", last.value)


def test_a_saved_decision_is_listed_on_the_decisions_page(isolated_db):
    page = run_plan_page()
    page.text_input(key="plan-engineer").input("A. Engineer")
    page.button(key="plan-save").click().run()
    decisions = open_page("history", page)
    [table] = decisions.dataframe
    assert table.value["engineer"].tolist() == ["A. Engineer"]


def test_with_no_decisions_the_decisions_page_points_to_the_plan(isolated_db):
    page = open_page("history")
    assert not page.dataframe
    assert any(button.label == "Open the restoration plan" for button in page.button)


def test_a_change_is_saved_with_the_changed_plan(isolated_db):
    page = run_plan_page()
    page.segmented_control(key="plan-action").set_value("Change the times").run()
    page.text_input(key="plan-engineer").input("A. Engineer")
    page.button(key="plan-save").click().run()
    assert not page.exception
    [entry] = saved_history()
    assert entry.decision == "change"
    with Session(default_engine()) as session:
        [decision] = session.scalars(select(DecisionRecord)).all()
    changed = Plan.model_validate(decision.changed_plan)
    assert changed.note == "Switch times changed by the engineer."
    assert changed.predicted_peak_hot_spot_c is not None


class Answers:
    """Stands in for anthropic.Anthropic(): text answers in order; keeps every request."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.requests: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        words = self.answers.pop(0)
        content = [SimpleNamespace(type="text", text=words)]
        return SimpleNamespace(content=content, stop_reason="end_turn", stop_details=None)


def run_ask_page(*questions):
    page = open_page("ask")
    for question in questions:
        page.chat_input[0].set_value(question).run()
    return page


def test_the_ask_page_answers_and_remembers_the_conversation(isolated_db, monkeypatch):
    claude = Answers("Which temperature?", "Thanks: 45 °C.")
    monkeypatch.setattr(graph, "default_client", lambda: claude)
    page = run_ask_page("Plan it", "It is 45 °C")
    assert not page.exception
    said = [message.markdown[0].value for message in page.chat_message]
    assert said == ["Plan it", "Which temperature?", "It is 45 °C", "Thanks: 45 °C."]
    assert len(claude.requests[1]["messages"]) == 3  # the first question and answer went too
    assert not page.warning


def test_the_ask_page_warns_about_a_number_no_tool_gave(isolated_db, monkeypatch):
    monkeypatch.setattr(graph, "default_client", lambda: Answers("Wait 99 minutes."))
    page = run_ask_page("How long should I wait?")
    assert not page.exception
    [warning] = page.warning
    assert "99" in warning.value


def test_the_ask_page_says_how_to_sign_in_when_claude_cannot_be_reached(isolated_db, monkeypatch):
    def no_credentials() -> None:
        raise anthropic.AnthropicError("Could not resolve authentication method.")

    monkeypatch.setattr(graph, "default_client", no_credentials)
    page = run_ask_page("Plan it")
    assert not page.exception
    [error] = page.error
    assert "ant auth login" in error.value


def test_an_example_question_is_asked_when_picked(isolated_db, monkeypatch):
    claude = Answers("Feeder 1 first.")
    monkeypatch.setattr(graph, "default_client", lambda: claude)
    page = run_ask_page()
    [examples] = page.pills
    examples.set_value(examples.options[0]).run()
    assert not page.exception
    said = [message.markdown[0].value for message in page.chat_message]
    assert said == [examples.options[0], "Feeder 1 first."]
    assert not page.pills  # the examples go once the conversation starts


def test_the_ask_page_names_the_local_model_server_when_it_cannot_be_reached(
    isolated_db, monkeypatch
):
    def refused() -> None:
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "http://localhost:11434"))

    monkeypatch.setenv("REGRIDIQ_LLM_BASE_URL", "http://localhost:11434")
    get_settings.cache_clear()
    monkeypatch.setattr(graph, "default_client", refused)
    page = run_ask_page("Plan it")
    get_settings.cache_clear()
    [error] = page.error
    assert "http://localhost:11434" in error.value
    assert "ollama serve" in error.value


@pytest.mark.parametrize(
    ("server", "expected"),
    [("", "through Claude's API"), ("http://localhost:11434", "http://localhost:11434")],
)
def test_the_ask_page_says_which_model_answers(isolated_db, monkeypatch, server, expected):
    """Where the answers come from is part of the answer."""
    monkeypatch.setenv("REGRIDIQ_LLM_MODEL", "some-model")
    monkeypatch.setenv("REGRIDIQ_LLM_BASE_URL", server)
    get_settings.cache_clear()
    page = open_page("ask")
    get_settings.cache_clear()
    [source] = [caption.value for caption in page.caption if "some-model" in caption.value]
    assert expected in source
