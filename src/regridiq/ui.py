"""Small helpers shared by the Streamlit pages in app/views."""

from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import Literal, NamedTuple

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session
from streamlit.delta_generator import DeltaGenerator

from regridiq import services
from regridiq.charts import Theme
from regridiq.config import get_config
from regridiq.db.repository import record_decision, save_plan
from regridiq.db.session import default_engine
from regridiq.domain import (
    DecisionAction,
    Limits,
    MethodName,
    Plan,
    Situation,
    Station,
    SurgeForecast,
)
from regridiq.planner.explain import describe_timing
from regridiq.steps import BUILD_STEPS, NotBuiltYet

LIMITS_NOTE = (
    "Results come from simulation, not a real grid station. Voltage drop, protection relays "
    "and the first split-second current rush are not modelled. The homes are from Lahore and "
    "may not match other areas. ReGridIQ only advises: it never controls equipment."
)


# Short enough for a chart's axis; domain.METHOD_LABELS has the full names.
SHORT_METHOD_LABELS: dict[MethodName, str] = {
    "all_at_once": "All at once",
    "fixed_delay": "One fixed delay",
    "lookup_table": "Lookup table",
    "planner": "Planner",
}

DECISIONS: dict[str, DecisionAction] = {
    "Approve": "approve",
    "Change the times": "change",
    "Reject": "reject",
}
DONE: dict[DecisionAction, str] = {"approve": "approved", "change": "changed", "reject": "rejected"}


# The 3D icons in app/static/icons (Fluent Emoji, MIT licence), which Streamlit serves itself.
Icon = Literal[
    "alarm-clock",
    "bolt",
    "chart",
    "check",
    "clipboard",
    "cross",
    "engineer",
    "factory",
    "folder",
    "hospital",
    "hourglass",
    "house",
    "houses",
    "light-bulb",
    "memo",
    "numbers",
    "pencil",
    "plug",
    "robot",
    "scales",
    "search",
    "shield",
    "sun",
    "test-tube",
    "thermometer",
    "traffic-light",
    "warning",
]
# The tints in app/assets/style.css. Red and green are kept for over and within a limit.
Accent = Literal["blue", "sky", "violet", "teal", "amber", "green", "red"]
NEAR_LIMIT = 0.95  # from this share of a limit a level is shown in amber


def icon3d(name: Icon) -> str:
    """A 3D icon to put in Markdown text, a card's title or a table. Its alt text is empty on
    purpose: the words beside it say what it shows, so a screen reader skips it.

    Not for an input's label or a page's title, where Streamlit also uses the plain text: a
    screen reader or the browser's tab would read out the picture's address. Those get their
    icons from style.css."""
    return f"![](app/static/icons/{name}.png)"


@contextmanager
def until_built() -> Generator[None, None, None]:
    """Run a block; if it needs a build step that is not done yet, say so instead of failing."""
    try:
        yield
    except NotBuiltYet as exc:
        st.info(
            f"**Coming in build step {exc.step}** ({BUILD_STEPS[exc.step]}): {exc.what}.",
            icon=":material/construction:",
        )


def page_header(title: str, about: str, *, icon: Icon, accent: Accent) -> None:
    """A banner in the page's own colour: its title, the icon it has in the navigation, and a
    line on what it is for."""
    with st.container(
        key=f"banner-{accent}-page", horizontal=True, vertical_alignment="center", wrap=False
    ):
        st.markdown(icon3d(icon), width="content")
        with st.container(gap="xsmall"):
            st.title(title, anchor=False)
            st.markdown(about)


def tile(
    place: DeltaGenerator,
    label: str,
    value: str,
    note: str | None = None,
    *,
    icon: Icon,
    accent: Accent,
    key: str,
    over: bool = False,
    small: bool = False,
    help: str | None = None,
) -> None:
    """One number in a tinted tile, led by a 3D icon, with a short note under it.

    key: unique on the page. small: the icon goes above the number, for a tile in a card."""
    with place.container(
        key=f"tile-{accent}-{'small-' if small else ''}{key}",
        horizontal=not small,
        vertical_alignment="top" if small else "center",
        height="stretch",
    ):
        st.markdown(icon3d(icon), width="content")
        st.metric(
            label,
            value,
            note,
            delta_color="red" if over else "off",
            delta_arrow="up" if over else "off",
            help=help,
        )


def wait_words(plan: Plan, station: Station) -> tuple[str, str]:
    """A plan's average wait and a note under it: "42.9 min", "per customer". While a feeder
    is left off there is no average, so it says who is still waiting instead."""
    if plan.mean_customer_wait_min is not None:
        return f"{plan.mean_customer_wait_min:.1f} min", "per customer"
    customers = sum(station.feeder(feeder).customers for feeder in plan.left_off)
    return "Not known", f"{feeder_names(plan.left_off)} still off: {customers:,} customers"


def feeder_names(feeders: Sequence[int]) -> str:
    return ", ".join(f"F{feeder}" for feeder in feeders)


def wait_tile(
    place: DeltaGenerator,
    plan: Plan,
    station: Station,
    *,
    key: str,
    small: bool = False,
    help: str | None = None,
) -> None:
    """The average wait, in red while a feeder is left off."""
    value, note = wait_words(plan, station)
    tile(
        place,
        "Average wait",
        value,
        note,
        icon="hourglass",
        accent="red" if plan.left_off else "blue",
        key=key,
        small=small,
        help=help,
    )


def limits_caption() -> None:
    st.space("medium")
    st.caption(f":material/info: {LIMITS_NOTE}")


def verdict(within_limits: bool) -> str:
    """A badge for a plan, in words as well as colour: "Within limits" or "Over a limit"."""
    if within_limits:
        return ":green-badge[:material/check_circle: Within limits]"
    return ":red-badge[:material/error: Over a limit]"


def level_badge(value: float, limit: float, text: str) -> str:
    """text as a badge coloured by how close value is to its limit: green below 95% of it,
    amber from there up to it, red over it. Red has a sign too, so colour is never alone."""
    if value > limit:
        return f":red-badge[:material/error: {text}]"
    return f":{'yellow' if value >= NEAR_LIMIT * limit else 'green'}-badge[{text}]"


def level_legend(limits: Limits) -> str:
    """What the colours of level_badge mean, for the line under a table."""
    return (
        f"Limits: {limits.hot_spot_c:g} °C and {limits.load_pu:g} times rated load. "
        f":green-badge[green] below {NEAR_LIMIT:.0%} of the limit, :yellow-badge[amber] close "
        "to it, :red-badge[:material/error: red] over it."
    )


def within_limits(course: pd.DataFrame, limits: Limits) -> bool:
    """Whether a predicted course (services.predicted_courses) stays at or under both limits,
    to the precision the pages show it."""
    return (
        round(float(course["hot_spot_c"].max()), 1) <= limits.hot_spot_c
        and round(float(course["load_pu"].max()), 2) <= limits.load_pu
    )


class Peak(NamedTuple):
    """One predicted peak as a tile shows it: "139 °C", beside "120 °C", over or not."""

    label: str
    value: str
    limit: str
    over: bool


def peaks(course: pd.DataFrame, limits: Limits) -> tuple[Peak, Peak]:
    """The peak hot spot and load of a predicted course, judged as within_limits judges them.

    The hot spot is shown in whole degrees, except just over the limit: 120.4 °C would round
    to the limit itself and read as a contradiction beside "over the 120 °C limit"."""
    hot_spot = round(float(course["hot_spot_c"].max()), 1)
    load = round(float(course["load_pu"].max()), 2)
    hot_over = hot_spot > limits.hot_spot_c
    hot_shown = (
        f"{hot_spot:.1f}"
        if hot_over and round(hot_spot) <= limits.hot_spot_c
        else (f"{hot_spot:.0f}")
    )
    return (
        Peak("Peak hot spot", f"{hot_shown} °C", f"{limits.hot_spot_c:g} °C", hot_over),
        Peak(
            "Peak load", f"{load:.2f}× rated", f"{limits.load_pu:g}× rated", load > limits.load_pu
        ),
    )


def peak_tiles(
    places: Sequence[DeltaGenerator],
    course: pd.DataFrame,
    limits: Limits,
    *,
    key: str,
    small: bool = False,
) -> None:
    """The peaks in two tiles, each above its limit: green within it, red over it. A peak over
    its limit says so in words too, so colour is never alone."""
    icons: tuple[Icon, Icon] = ("thermometer", "plug")
    for place, peak, icon in zip(places, peaks(course, limits), icons, strict=True):
        tile(
            place,
            peak.label,
            peak.value,
            f"over the {peak.limit} limit" if peak.over else f"limit {peak.limit}",
            icon=icon,
            accent="red" if peak.over else "green",
            key=f"{key}-{icon}",
            over=peak.over,
            small=small,
        )


STEP_COLUMNS = [
    "Feeder",
    "Customers",
    "Switch on at",
    "Why then",
    "Peak hot spot",
    "Peak load",
    "Check locals",
]


def steps_table(plan: Plan, station: Station) -> pd.DataFrame:
    """The plan's switching steps, a column for each number: when each feeder comes back, why
    then, and the peaks predicted after it. The local transformers get a column only when one
    needs checking: an empty column reads as missing."""
    rows = []
    for step in plan.steps:
        reason = step.reason
        rows.append(
            [
                f"F{step.feeder_id}",
                f"{station.feeder(step.feeder_id).customers:,}",
                plan.situation.clock(step.switch_at_min),
                describe_timing(step) or "-",
                f"{reason.predicted_peak_hot_spot_c:.0f} °C" if reason else "-",
                f"{reason.predicted_peak_load_pu:.2f}× rated" if reason else "-",
                ", ".join(step.local_transformers_to_check),
            ]
        )
    table = pd.DataFrame(
        rows,
        columns=STEP_COLUMNS,
        index=pd.Index([step.order for step in plan.steps], name="Step"),
    )
    return table if table["Check locals"].ne("").any() else table.drop(columns="Check locals")


def paint_steps(table: pd.DataFrame, plan: Plan, limits: Limits) -> pd.DataFrame:
    """steps_table with its words kept and colour added, in Markdown for st.table: a badge for
    each feeder, the time in bold, and each peak coloured by how close it is to its limit."""
    painted = table.copy()
    first = set(plan.situation.pinned_first)
    painted["Feeder"] = [
        f":blue-badge[**F{step.feeder_id}**]"
        + (f" {icon3d('hospital')} goes first" if step.feeder_id in first else "")
        for step in plan.steps
    ]
    painted["Switch on at"] = [
        f"**{time}**{' ' if day else ''}{day}"
        for time, _, day in (when.partition(" ") for when in table["Switch on at"])
    ]
    # Rounded as within_limits rounds them, so the badges agree with the verdict.
    painted["Peak hot spot"] = [
        level_badge(round(step.reason.predicted_peak_hot_spot_c, 1), limits.hot_spot_c, text)
        if step.reason
        else text
        for step, text in zip(plan.steps, table["Peak hot spot"], strict=True)
    ]
    painted["Peak load"] = [
        level_badge(round(step.reason.predicted_peak_load_pu, 2), limits.load_pu, text)
        if step.reason
        else text
        for step, text in zip(plan.steps, table["Peak load"], strict=True)
    ]
    if "Check locals" in painted:
        painted["Check locals"] = [
            f":yellow-badge[{names}]" if names else "" for names in table["Check locals"]
        ]
    return painted


def same_surge(forecasts: Sequence[SurgeForecast]) -> SurgeForecast | None:
    """One feeder's forecast when every feeder's rounds to the same peaks (one line on the
    page then says it for all of them); None when they differ."""
    peaks = {(round(f.peak, 2), round(f.peak_with_margin, 2)) for f in forecasts}
    return forecasts[0] if forecasts and len(peaks) == 1 else None


def situation_form() -> Situation | None:
    """The situation the plan, what-if and compare pages work on. Returns None, after showing
    why, if it doesn't make sense.

    The pages share it: the inputs keep their values for the session, across pages, so a
    situation set on one page is the one the next page starts from.
    """
    count = get_config().network.feeders.count
    all_feeders = list(range(1, count + 1))
    with st.container(border=True):
        outage_in, ambient_in, hour_in, first_in = st.columns([1, 1, 1, 1.5])
        outage = outage_in.number_input(
            "Outage length (hours)",
            0.25,
            24.0,
            6.0,
            0.25,
            key="situation-outage",
            persist_state="session",
        )
        ambient = ambient_in.number_input(
            "Air temperature (°C)",
            -5.0,
            52.0,
            45.0,
            0.5,
            key="situation-ambient",
            persist_state="session",
        )
        at_hour = hour_in.selectbox(
            "Supply back at",
            range(24),
            index=20,
            format_func=lambda hour: f"{hour:02d}:00",
            key="situation-hour",
            persist_state="session",
        )
        shed = st.pills(
            "Feeders that were shed",
            all_feeders,
            selection_mode="multi",
            default=all_feeders,
            format_func=lambda feeder: f"F{feeder}",
            key="situation-shed",
            persist_state="session",
        )
        pinned = first_in.multiselect(
            "Switch on first",
            shed,
            format_func=lambda feeder: f"F{feeder}",
            key="situation-pinned",
            placeholder="The usual priority feeders",
            help=(
                "Hospitals and water works, in the order you pick them. Left empty, the "
                "priority feeders in configs/network.yaml go first."
            ),
            persist_state="session",
        )
    if not shed:
        st.warning("Pick at least one feeder.", icon=":material/warning:")
        return None
    try:
        return services.make_situation(
            float(outage), float(ambient), int(at_hour or 0), shed, pinned
        )
    except ValueError as exc:
        st.error(str(exc), icon=":material/error:")
        return None


def chart_theme() -> Theme:
    """The colours to draw charts in: the dark steps when the viewer uses the dark theme."""
    return "dark" if st.context.theme.type == "dark" else "light"


def decision_form(plan: Plan) -> None:
    """Approve, change or reject the plan, saved with the engineer's name (build step 5).

    The plan is saved first (db.repository.save_plan), then the decision about it
    (record_decision). Nothing is switched: ReGridIQ only advises.
    """
    with st.card(
        f"{icon3d('engineer')} Your decision",
        caption="Saved with your name and the plan. Nothing is switched: ReGridIQ only advises.",
    ):
        label = st.segmented_control(
            "Decision", list(DECISIONS), default="Approve", required=True, key="plan-action"
        )
        action = DECISIONS[label or "Approve"]
        changed = _changed_times(plan) if action == "change" else None
        name_in, note_in = st.columns([1, 2])
        engineer = name_in.text_input("Your name", key="plan-engineer")
        note = note_in.text_input(
            "Note", key="plan-note", placeholder="Why you decided this. It is saved with the plan."
        )
        if not st.button("Save decision", type="primary", icon=":material/save:", key="plan-save"):
            return
        if not engineer.strip():
            st.error(
                "Write your name first: every saved decision has an owner.",
                icon=":material/person:",
            )
            return
        with Session(default_engine()) as session:
            plan_id = save_plan(session, plan)
            record_decision(
                session, plan_id, action, engineer=engineer, note=note, changed_plan=changed
            )
        st.success(
            f"Saved as plan {plan_id}, {DONE[action]} by {engineer.strip()}. "
            "It is listed on the Decisions page.",
            icon=":material/check_circle:",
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
        width=420,
        alt="The minute each feeder is switched on, for you to change",
        column_config={
            "Feeder": st.column_config.NumberColumn(format="F%d", alignment="left"),
            "Switch at (min)": st.column_config.NumberColumn(
                min_value=0, step=1, help="Minutes after supply can come back. Empty: stays off."
            ),
        },
    )
    times = {
        int(feeder): None if pd.isna(minute) else float(minute)
        for feeder, minute in zip(edited["Feeder"], edited["Switch at (min)"], strict=True)
    }
    changed = services.change_plan(plan, times)
    left, middle, right = st.columns(3)
    limits = services.get_station().limits
    [course] = services.predicted_courses([changed])
    peak_tiles((left, middle), course, limits, key="changed")
    wait_tile(right, changed, services.get_station(), key="changed-wait")
    if not changed.safe_plan_found:
        st.warning(
            f"With these times the transformer is predicted to go over a limit "
            f"({limits.hot_spot_c:g} °C or {limits.load_pu:g} times rated), or a shed feeder "
            "stays off. You can still save them: the decision is yours.",
            icon=":material/warning:",
        )
    return changed
