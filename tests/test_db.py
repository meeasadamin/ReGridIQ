import pytest
from sqlalchemy.orm import Session

from regridiq.db.repository import get_plan, list_history, record_decision, save_plan
from regridiq.db.session import make_engine, normalise_url


@pytest.fixture
def session(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    with Session(engine) as db_session:
        yield db_session
    engine.dispose()


def test_a_saved_plan_reads_back_the_same(session, sample_plan):
    plan_id = save_plan(session, sample_plan)
    assert get_plan(session, plan_id) == sample_plan


def test_an_unknown_plan_is_none(session):
    assert get_plan(session, 123) is None


def test_history_is_newest_first_with_the_latest_decision(session, sample_plan):
    first = save_plan(session, sample_plan)
    second = save_plan(session, sample_plan)
    record_decision(session, first, "reject", engineer="Duty engineer", note="Too slow")
    record_decision(session, first, "approve", engineer="Duty engineer")
    history = list_history(session)
    assert [entry.plan_id for entry in history] == [second, first]
    assert history[0].decision is None
    assert history[1].decision == "approve"


def test_a_change_needs_the_changed_plan(session, sample_plan):
    plan_id = save_plan(session, sample_plan)
    with pytest.raises(ValueError, match="changed plan"):
        record_decision(session, plan_id, "change", engineer="Duty engineer")
    changed = sample_plan.model_copy(update={"note": "Feeder 2 before feeder 3"})
    decision = record_decision(
        session, plan_id, "change", engineer="Duty engineer", changed_plan=changed
    )
    assert decision > 0


def test_a_decision_needs_a_saved_plan(session):
    with pytest.raises(LookupError):
        record_decision(session, 99, "approve", engineer="Duty engineer")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///data/regridiq.db", "sqlite:///data/regridiq.db"),
    ],
)
def test_postgres_links_use_psycopg_3(url, expected):
    assert normalise_url(url) == expected
