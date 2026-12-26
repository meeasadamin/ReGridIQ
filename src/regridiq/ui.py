"""Small helpers shared by the Streamlit pages in app/views."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

import streamlit as st

from regridiq import services
from regridiq.config import get_config
from regridiq.domain import Situation
from regridiq.steps import BUILD_STEPS, NotBuiltYet

LIMITS_NOTE = (
    "Results come from simulation, not a real grid station. Voltage drop, protection relays "
    "and the first split-second current rush are not modelled. The homes are from Lahore and "
    "may not match other areas. ReGridIQ only advises: it never controls equipment."
)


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
