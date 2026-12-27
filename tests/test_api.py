import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from regridiq import services
from regridiq.api.main import app
from regridiq.config import get_settings
from regridiq.db.repository import save_plan
from regridiq.db.session import default_engine
from regridiq.domain import METHODS
from regridiq.steps import NotBuiltYet

SITUATION = {"outage_hours": 6, "ambient_c": 45, "hour_of_day": 20}
DECISION = {"action": "approve", "engineer": "Duty engineer"}


@pytest.fixture
def client(isolated_db):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def open_writes(monkeypatch):
    """Save without a key, as on your own machine."""
    monkeypatch.setenv("REGRIDIQ_ALLOW_OPEN_WRITES", "true")
    get_settings.cache_clear()


def saved(plan) -> int:
    with Session(default_engine()) as session:
        return save_plan(session, plan)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_unbuilt_parts_answer_501_with_their_step(client, monkeypatch):
    def unbuilt(_situation):
        raise NotBuiltYet(5, "the explanations")

    monkeypatch.setattr(services, "compare_plans", unbuilt)
    response = client.post("/plans/compare", json=SITUATION)
    assert response.status_code == 501
    assert response.json()["step"] == 5


def test_compare_plans_the_situation_with_all_four_methods(client):
    response = client.post("/plans/compare", json=SITUATION)
    assert response.status_code == 200
    assert [plan["method"] for plan in response.json()] == list(METHODS)


def test_a_situation_with_unknown_feeders_is_refused(client):
    response = client.post("/plans/compare", json={**SITUATION, "feeders": [42]})
    assert response.status_code == 422


def test_history_starts_empty(client):
    response = client.get("/history")
    assert response.status_code == 200
    assert response.json() == []


def test_a_decision_on_a_saved_plan_shows_in_the_history(client, sample_plan, open_writes):
    plan_id = saved(sample_plan)
    response = client.post(f"/plans/{plan_id}/decision", json=DECISION)
    assert response.status_code == 201
    assert client.get("/history").json()[0]["decision"] == "approve"


def test_a_decision_on_a_missing_plan_is_404(client, open_writes):
    assert client.post("/plans/999/decision", json=DECISION).status_code == 404


def test_saving_is_refused_when_no_key_is_set(client, sample_plan):
    plan_id = saved(sample_plan)
    response = client.post(f"/plans/{plan_id}/decision", json=DECISION)
    assert response.status_code == 403
    assert client.get("/history").json()[0]["decision"] is None


def test_the_write_key_is_needed_when_set(client, sample_plan, monkeypatch):
    monkeypatch.setenv("REGRIDIQ_WRITE_KEY", "secret")
    get_settings.cache_clear()
    plan_id = saved(sample_plan)
    assert client.post(f"/plans/{plan_id}/decision", json=DECISION).status_code == 401
    response = client.post(
        f"/plans/{plan_id}/decision", json=DECISION, headers={"X-ReGridIQ-Key": "secret"}
    )
    assert response.status_code == 201
