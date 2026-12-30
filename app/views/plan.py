"""The restoration plan: when to switch each feeder on, why, a diagram of the station, and
the engineer's decision (built in step 5)."""

import streamlit as st

from regridiq import services
from regridiq.charts import LATER_SHADE, station_diagram
from regridiq.ui import (
    chart_theme,
    decision_form,
    limits_caption,
    page_header,
    peak_tiles,
    situation_form,
    steps_table,
    until_built,
    verdict,
)

page_header(
    "Restoration plan",
    "When to switch each feeder back on, and why. You decide; nothing is switched.",
    icon=":material/timeline:",
)

situation = situation_form()
if situation is not None:
    with until_built():
        plan = services.make_plan(situation)
        [course] = services.predicted_courses([plan])
        station = services.get_station()
        limits = station.limits
        last = max((step.switch_at_min for step in plan.steps), default=0.0)
        switched = {step.feeder_id for step in plan.steps}
        waiting = [f"F{feeder}" for feeder in situation.shed_feeders if feeder not in switched]

        if plan.safe_plan_found:
            st.markdown(
                f"{verdict(True)} All {len(plan.steps)} feeders back by "
                f"**{situation.clock(last)}**, the transformer at or under "
                f"{limits.hot_spot_c:g} °C and {limits.load_pu:g} times rated load."
            )
        else:
            st.error(
                f"**No safe plan within the limits.** {', '.join(waiting) or 'No feeder'} "
                f"left for you to decide. {plan.note}",
                icon=":material/error:",
            )

        wait_tile, last_tile, hot_tile, load_tile = st.columns(4)
        wait_tile.metric(
            "Average wait",
            f"{plan.mean_customer_wait_min:.1f} min",
            help="How long customers wait after supply could come back, averaged over all of "
            "them: a feeder with more customers counts for more.",
            border=True,
            height="stretch",
        )
        last_tile.metric(
            "Last feeder back",
            situation.clock(last) if plan.steps else "-",
            f"supply back at {situation.clock(0)}",
            delta_color="off",
            delta_arrow="off",
            border=True,
            height="stretch",
        )
        peak_tiles((hot_tile, load_tile), course, limits, border=True)

        with st.card(
            "The station",
            icon=":material/electrical_services:",
            caption="A diagram, not a map: the simulated station has no feeder locations.",
        ):
            theme = chart_theme()
            st.altair_chart(station_diagram(station, plan, theme=theme), width="stretch")
            st.caption(
                f"Each square is a feeder's breaker. The {LATER_SHADE[theme]} its blue, the later "
                "it switches on; grey stayed on, and a dashed outline is left for you to decide."
            )

        with st.card(
            "Switching steps",
            icon=":material/format_list_numbered:",
            caption="The peaks are predicted for the time after each switch, with the safety "
            "margin on the surge.",
        ):
            st.table(steps_table(plan, station), border="horizontal")

        decision_form(plan)

limits_caption()
