"""Shared test setup.

Tests marked @pytest.mark.pending(step=N) describe what a later build step adds. Until that
step is written, the code they call raises NotBuiltYet and they are reported as "xfail".
They must fail with NotBuiltYet and nothing else: any other error is a real failure. When a
step is done, delete its pending marks. A pending test that passes is reported as a failure
(strict), so nothing stays marked by mistake.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

import pytest

from regridiq.config import ModelConfig, get_config, get_settings
from regridiq.db.session import default_engine
from regridiq.domain import (
    PAKISTAN_TIME,
    Feeder,
    LocalTransformer,
    Plan,
    PlanStep,
    Situation,
    Station,
)
from regridiq.steps import NotBuiltYet

ROOT = Path(__file__).resolve().parents[1]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    precon_ready = (ROOT / "data" / "interim" / "precon.parquet").exists()
    for item in items:
        pending = item.get_closest_marker("pending")
        if pending is not None:
            step = pending.kwargs.get("step", pending.args[0] if pending.args else "?")
            item.add_marker(
                pytest.mark.xfail(raises=NotBuiltYet, strict=True, reason=f"build step {step}")
            )
        if item.get_closest_marker("needs_data") is not None and not precon_ready:
            item.add_marker(pytest.mark.skip(reason="run regridiq data download and data prepare"))


@pytest.fixture(scope="session")
def config() -> ModelConfig:
    return get_config()


@pytest.fixture
def make_station(config: ModelConfig) -> Callable[..., Station]:
    """A small station on the real grid transformer: feeder i has 1,000 x i customers."""

    def make(peak_kva: float = 9000.0, count: int = 4) -> Station:
        feeders = tuple(
            Feeder(
                id=i,
                name=f"Feeder {i}",
                customers=1000 * i,
                peak_kva=peak_kva,
                hourly_profile=(1.0,) * 24,
                local_transformers=(
                    LocalTransformer(id=f"F{i}-L1", rated_kva=200, peak_utilisation=0.8),
                ),
            )
            for i in range(1, count + 1)
        )
        return Station(
            name="Test station",
            transformer=config.network.grid_transformer,
            limits=config.network.limits,
            feeders=feeders,
        )

    return make


@pytest.fixture
def situation() -> Situation:
    """A hard evening: four feeders back after six hours, at 45 °C."""
    return Situation(
        restore_at=datetime(2026, 6, 15, 20, tzinfo=PAKISTAN_TIME),
        outage_min=360,
        ambient_c=45.0,
        shed_feeders=(1, 2, 3, 4),
    )


@pytest.fixture
def sample_plan(situation: Situation) -> Plan:
    steps = (
        PlanStep(order=1, feeder_id=4, switch_at_min=0),
        PlanStep(order=2, feeder_id=3, switch_at_min=6),
        PlanStep(order=3, feeder_id=2, switch_at_min=15),
        PlanStep(order=4, feeder_id=1, switch_at_min=27),
    )
    return Plan(
        method="planner",
        situation=situation,
        steps=steps,
        mean_customer_wait_min=7.5,
        predicted_peak_hot_spot_c=114.2,
        predicted_peak_load_pu=1.31,
    )


def _clear_caches() -> None:
    get_settings.cache_clear()
    default_engine.cache_clear()


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Point the app at a fresh SQLite file for one test."""
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("REGRIDIQ_DATABASE_URL", url)
    _clear_caches()
    yield url
    default_engine().dispose()
    _clear_caches()
