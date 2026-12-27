"""Small helpers shared by the Streamlit pages in app/views."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from regridiq import services
from regridiq.charts import Theme
from regridiq.config import get_config
from regridiq.db.repository import record_decision, save_plan
from regridiq.db.session import default_engine
from regridiq.domain import DecisionAction, Plan, Situation
from regridiq.steps import BUILD_STEPS, NotBuiltYet

LIMITS_NOTE = (
    "Results come from simulation, not a real grid station. Voltage drop, protection relays "
    "and the first split-second current rush are not modelled. The homes are from Lahore and "
    "may not match other areas. ReGridIQ only advises: it never controls equipment."
)


DECISIONS: dict[str, DecisionAction] = {
    "Approve": "approve",
    "Change the times": "change",
    "Reject": "reject",
}
DONE: dict[DecisionAction, str] = {"approve": "approved", "change": "changed", "reject": "rejected"}


@contextmanager
def until_built() -> Generator[None, None, None]:
    """Run a block; if it needs a build step that is not done yet, say so instead of failing."""
    try:
        yield
    except NotBuiltYet as exc:
        st.info(f"**Coming in build step {exc.step}** ({BUILD_STEPS[exc.step]}): {exc.what}.")


def limits_caption() -> None:
    st.caption(LIMITS_NOTE)


def situation_form(
    key: str, *, outage_hours: float = 6.0, ambient_c: float = 45.0, hour: int = 20
) -> Situation | None:
    """Inputs for one situation. Returns None, after showing why, if they don't make sense."""
    count = get_config().network.feeders.count
    left, middle, right = st.columns(3)
    outage = left.number_input(
        "Outage length (hours)", 0.25, 24.0, outage_hours, 0.25, key=f"{key}-outage"
    )
    ambient = middle.number_input(
        "Air temperature (°C)", -5.0, 52.0, ambient_c, 0.5, key=f"{key}-ambient"
    )
    at_hour = right.number_input(
        "Supply returns at (hour, 0-23)", 0, 23, hour, 1, key=f"{key}-hour"
    )
    all_feeders = list(range(1, count + 1))
    shed = st.multiselect("Feeders that were shed", all_feeders, all_feeders, key=f"{key}-shed")
    pinned = st.multiselect(
        "Switch these on first (hospital, water works)", shed, key=f"{key}-pinned"
    )
    if not shed:
        st.warning("Pick at least one feeder.")
        return None
    try:
        return services.make_situation(float(outage), float(ambient), int(at_hour), shed, pinned)
    except ValueError as exc:
        st.error(str(exc))
        return None


def chart_theme() -> Theme:
    """The colours to draw charts in: the dark steps when the viewer uses the dark theme."""
    return "dark" if st.context.theme.type == "dark" else "light"


def decision_form(plan: Plan) -> None:
    """Approve, change or reject the plan, saved with the engineer's name (build step 5).

    The plan is saved first (db.repository.save_plan), then the decision about it
    (record_decision). Nothing is switched: ReGridIQ only advises.
    """
    st.markdown("#### Your decision")
    label = st.radio("Decision", list(DECISIONS), horizontal=True, key="plan-action")
    action = DECISIONS[label or "Approve"]
    changed = _changed_times(plan) if action == "change" else None
    engineer = st.text_input("Your name", key="plan-engineer")
    note = st.text_area(
        "Note", key="plan-note", placeholder="Why you decided this. It is saved with the plan."
    )
    if not st.button("Save decision", type="primary", key="plan-save"):
        return
    if not engineer.strip():
        st.error("Write your name first: every saved decision has an owner.", icon="✋")
        return
    with Session(default_engine()) as session:
        plan_id = save_plan(session, plan)
        record_decision(
            session, plan_id, action, engineer=engineer, note=note, changed_plan=changed
        )
    st.success(
        f"Saved as plan {plan_id}, {DONE[action]} by {engineer.strip()}. "
        "It is listed on the Decisions page.",
        icon="✅",
    )


def _changed_times(plan: Plan) -> Plan:
    """A table of switch times the engineer can edit, and the changed plan, checked against
    the limits on the planner's own forecast."""
    switched = {step.feeder_id: step.switch_at_min for step in plan.steps}
    feeders = [*switched, *(f for f in plan.situation.shed_feeders if f not in switched)]
    table = pd.DataFrame(
        {"Feeder": feeders, "Switch at (min)": [switched.get(f) for f in feeders]},
        dtype="float64",
    ).astype({"Feeder": "int64"})
    edited = st.data_editor(
        table,
        hide_index=True,
        disabled=["Feeder"],
        key="plan-change",
        column_config={
            "Switch at (min)": st.column_config.NumberColumn(
                min_value=0, step=1, help="Minutes after supply can come back. Empty: stays off."
            )
        },
    )
    times = {
        int(feeder): None if pd.isna(minute) else float(minute)
        for feeder, minute in zip(edited["Feeder"], edited["Switch at (min)"], strict=True)
    }
    changed = services.change_plan(plan, times)
    left, middle, right = st.columns(3)
    left.metric("Highest hot spot (°C)", f"{changed.predicted_peak_hot_spot_c:.0f}")
    middle.metric("Highest load (times rated)", f"{changed.predicted_peak_load_pu:.2f}")
    right.metric("Average customer wait (min)", f"{changed.mean_customer_wait_min:.1f}")
    if not changed.safe_plan_found:
        limits = services.get_station().limits
        st.warning(
            f"With these times the transformer is predicted to go over a limit "
            f"({limits.hot_spot_c:g} °C or {limits.load_pu:g} times rated), or a shed feeder "
            "stays off. You can still save them: the decision is yours.",
            icon="⚠️",
        )
    return changed
