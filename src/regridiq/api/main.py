"""The HTTP API (FastAPI): the same functions the app uses, for other programs.

Run with `regridiq serve api` and open http://127.0.0.1:8000/docs. Parts that are not built
yet answer 501 with the build step that will add them.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from regridiq import __version__, services
from regridiq.api.schemas import DecisionIn, DecisionOut, PlanRequest, SavedPlan, SituationIn
from regridiq.config import get_settings
from regridiq.db import repository
from regridiq.db.repository import HistoryEntry
from regridiq.db.session import default_engine, get_session
from regridiq.domain import Plan, Situation, SurgeForecast
from regridiq.steps import NotBuiltYet


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    default_engine()  # connect and create the tables before the first request
    yield


app = FastAPI(
    title="ReGridIQ API",
    version=__version__,
    description=(
        "Which feeders to switch on first after load shedding, and how long to wait between "
        "them. Advice only: it never controls equipment. Results come from simulation, not a "
        "real grid station."
    ),
    lifespan=lifespan,
)

DbSession = Annotated[Session, Depends(get_session)]


@app.exception_handler(NotBuiltYet)
async def not_built_yet(_: Request, exc: NotBuiltYet) -> JSONResponse:
    return JSONResponse(status_code=501, content={"detail": str(exc), "step": exc.step})


def require_write_key(x_regridiq_key: Annotated[str | None, Header()] = None) -> None:
    """Saving needs the header X-ReGridIQ-Key matching REGRIDIQ_WRITE_KEY.

    With no key set, saving is refused, so a public server is never left open by mistake.
    On your own machine, REGRIDIQ_ALLOW_OPEN_WRITES=true lets you save without a key.
    """
    settings = get_settings()
    expected = settings.write_key
    if not expected:
        if settings.allow_open_writes:
            return
        raise HTTPException(
            status_code=403,
            detail="Saving is off: set REGRIDIQ_WRITE_KEY, or REGRIDIQ_ALLOW_OPEN_WRITES=true "
            "on your own machine",
        )
    if not secrets.compare_digest((x_regridiq_key or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or wrong X-ReGridIQ-Key header")


def _situation(body: SituationIn) -> Situation:
    try:
        return services.make_situation(
            body.outage_hours, body.ambient_c, body.hour_of_day, body.feeders, body.pinned_first
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/surge")
def predict_surge(body: SituationIn) -> list[SurgeForecast]:
    """The predicted surge on each shed feeder, with the safety margin."""
    return services.predict_surge(_situation(body))


@app.post("/plans", status_code=201, dependencies=[Depends(require_write_key)])
def make_plan(body: PlanRequest, session: DbSession) -> SavedPlan:
    """Make a plan and save it, so the engineer's decision can refer to it."""
    plan = services.make_plan(_situation(body), body.method)
    return SavedPlan(id=repository.save_plan(session, plan), plan=plan)


@app.post("/plans/compare")
def compare_plans(body: SituationIn) -> list[Plan]:
    """The same situation planned by all four methods (nothing is saved)."""
    return services.compare_plans(_situation(body))


@app.get("/plans/{plan_id}")
def get_plan(plan_id: int, session: DbSession) -> Plan:
    plan = repository.get_plan(session, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"No saved plan with id {plan_id}")
    return plan


@app.post("/plans/{plan_id}/decision", status_code=201, dependencies=[Depends(require_write_key)])
def decide(plan_id: int, body: DecisionIn, session: DbSession) -> DecisionOut:
    """Record that the engineer approved, changed or rejected a saved plan."""
    try:
        decision_id = repository.record_decision(
            session,
            plan_id,
            body.action,
            engineer=body.engineer,
            note=body.note,
            changed_plan=body.changed_plan,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return DecisionOut(id=decision_id, plan_id=plan_id, action=body.action)


@app.get("/history")
def history(
    session: DbSession, limit: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[HistoryEntry]:
    """Saved plans, newest first, with the latest decision on each."""
    return repository.list_history(session, limit=limit)
