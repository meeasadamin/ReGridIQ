"""The restoration plan: when to switch each feeder on, why, a diagram of the station, and
the engineer's decision (built in step 5)."""

import streamlit as st

from regridiq import services
from regridiq.charts import LATER_SHADE, station_diagram
from regridiq.ui import (
    chart_theme,
    decision_form,
    feeder_names,
    icon3d,
    level_legend,
    limits_caption,
    page_header,
    paint_steps,
    peak_tiles,
    situation_form,
    steps_table,
    tile,
    until_built,
    verdict,
    wait_tile,
)

page_header(
    "Restoration plan",
    "When to switch each feeder back on, and why. You decide; nothing is switched.",
    icon="clipboard",
    accent="blue",
)

situation = situation_form()
if situation is not None:
    with until_built():
        plan = services.make_plan(situation)
        [course] = services.predicted_courses([plan])
        station = services.get_station()
        limits = station.limits
        last = max((step.switch_at_min for step in plan.steps), default=0.0)

        if plan.safe_plan_found:
            st.markdown(
                f"{verdict(True)} All {len(plan.steps)} feeders back by "
                f"**{situation.clock(last)}**, the transformer at or under "
                f"{limits.hot_spot_c:g} °C and {limits.load_pu:g} times rated load."
            )
        else:
            st.error(
                f"**No safe plan within the limits.** {feeder_names(plan.left_off)} left for "
                f"you to decide. {plan.note}",
                icon=":material/error:",
            )

        average, last_back, hot_tile, load_tile = st.columns(4)
        wait_tile(
            average,
            plan,
            station,
            key="wait",
            help="How long customers wait after supply could come back, averaged over all of "
            "them: a feeder with more customers counts for more.",
        )
        tile(
            last_back,
            "Last feeder back",
            "Not known" if plan.left_off else situation.clock(last),
            f"supply back at {situation.clock(0)}",
            icon="alarm-clock",
            accent="violet",
            key="last",
        )
        peak_tiles((hot_tile, load_tile), course, limits, key="plan")

        with st.card(
            f"{icon3d('bolt')} The station",
            caption="A diagram, not a map: the simulated station has no feeder locations.",
        ):
            theme = chart_theme()
            st.altair_chart(
                station_diagram(station, plan, theme=theme),
                width="stretch",
                alt="The station's feeders and the time each one is switched on",
            )
            st.caption(
                f"Each square is a feeder's breaker. The {LATER_SHADE[theme]} its blue, the later "
                "it switches on; grey stayed on, and a dashed outline is left for you to decide."
            )

        with st.card(
            f"{icon3d('numbers')} Switching steps",
            caption="The peaks are predicted for the time after each switch, with the safety "
            "margin on the surge.",
        ):
            steps = paint_steps(steps_table(plan, station), plan, limits)
            with st.container(key="table-steps"):
                st.table(
                    steps,
                    border="horizontal",
                    alt="When to switch on each feeder, why then, and the peaks after it",
                )
            st.markdown(level_legend(limits))

        decision_form(plan)

limits_caption()
