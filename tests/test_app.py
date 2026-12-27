from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from regridiq.db.models import DecisionRecord
from regridiq.db.repository import list_history
from regridiq.db.session import default_engine
from regridiq.domain import Plan

ROOT = Path(__file__).resolve().parents[1]
VIEWS = sorted((ROOT / "app" / "views").glob("*.py"))


@pytest.mark.parametrize("view", VIEWS, ids=lambda path: path.stem)
def test_every_page_runs_without_errors(view, isolated_db):
    page = AppTest.from_file(str(view), default_timeout=60).run()
    assert not page.exception


def test_the_app_opens_on_the_home_page(isolated_db):
    app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60).run()
    assert not app.exception
    assert app.title[0].value == "ReGridIQ"


def test_the_what_if_page_draws_the_hot_spot_and_the_load(isolated_db):
    page = AppTest.from_file(str(ROOT / "app" / "views" / "what_if.py"), default_timeout=60).run()
    assert not page.exception
    assert len(page.get("vega_lite_chart")) == 2


def test_the_compare_page_predicts_the_peaks_of_every_method(isolated_db):
    page = AppTest.from_file(str(ROOT / "app" / "views" / "compare.py"), default_timeout=60).run()
    assert not page.exception
    one_situation = page.dataframe[-1].value
    assert len(one_situation) == 4
    assert one_situation["Predicted peak hot spot (°C)"].notna().all()
    assert one_situation["Predicted peak load (x rated)"].notna().all()


def run_plan_page():
    return AppTest.from_file(str(ROOT / "app" / "views" / "plan.py"), default_timeout=60).run()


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


def test_a_change_is_saved_with_the_changed_plan(isolated_db):
    page = run_plan_page()
    page.radio(key="plan-action").set_value("Change the times").run()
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
