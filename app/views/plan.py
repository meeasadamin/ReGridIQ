"""The restoration plan, its reasons, a map, and the engineer's decision (built in step 5)."""

import streamlit as st

from regridiq import services
from regridiq.ui import limits_caption, situation_form, until_built

st.title("Restoration plan")
st.markdown("Which feeder to switch on when, and why. The engineer decides; nothing is switched.")

situation = situation_form("plan")
if situation is not None:
    with until_built():
        plan = services.make_plan(situation)
        if not plan.safe_plan_found:
            st.error("No safe plan found within the limits. The engineer must decide.")
        st.metric("Average customer wait", f"{plan.mean_customer_wait_min:.1f} min")
        st.dataframe(
            [
                {
                    "Step": step.order,
                    "Feeder": step.feeder_id,
                    "Switch at (min)": step.switch_at_min,
                    "Why": services.explain_step(plan, step.order),
                }
                for step in plan.steps
            ],
            hide_index=True,
        )
        # Step 5 adds: the map of feeders, and approve / change / reject saved with
        # regridiq.db.repository (save_plan, then record_decision).

limits_caption()
