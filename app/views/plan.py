"""The restoration plan, its reasons, a diagram of the station, and the engineer's decision
(built in step 5)."""

import pandas as pd
import streamlit as st

from regridiq import services
from regridiq.charts import station_diagram
from regridiq.ui import chart_theme, decision_form, limits_caption, situation_form, until_built

st.title("Restoration plan")
st.markdown("Which feeder to switch on when, and why. The engineer decides; nothing is switched.")

situation = situation_form("plan")
if situation is not None:
    with until_built():
        plan = services.make_plan(situation)
        if not plan.safe_plan_found:
            st.error("No safe plan found within the limits. The engineer must decide.", icon="🛑")
        st.metric("Average customer wait", f"{plan.mean_customer_wait_min:.1f} min")
        st.altair_chart(
            station_diagram(services.get_station(), plan, theme=chart_theme()), width="stretch"
        )
        st.caption("A diagram, not a map: the simulated station has no feeder locations.")
        # A static table, so the reasons wrap instead of being cut off.
        st.table(
            pd.DataFrame(
                {
                    "Feeder": [f"F{step.feeder_id}" for step in plan.steps],
                    "Switch at (min)": [f"{step.switch_at_min:g}" for step in plan.steps],
                    "Why": [services.explain_step(plan, step.order) for step in plan.steps],
                },
                index=pd.Index([step.order for step in plan.steps], name="Step"),
            )
        )
        decision_form(plan)

limits_caption()
