"""All at once, fixed delay, lookup table and planner, side by side (steps 3 and 5)."""

import streamlit as st

from regridiq import services
from regridiq.domain import METHOD_LABELS
from regridiq.ui import limits_caption, situation_form, until_built

st.title("Compare the methods")

st.markdown("#### On 1,000 simulated outages")
table = services.results_table()
if table is None:
    st.info("The results table appears here after step 3 (`regridiq simulate compare`).")
else:
    st.dataframe(table, hide_index=True)

st.markdown("#### For one situation")
situation = situation_form("compare")
if situation is not None:
    with until_built():
        plans = services.compare_plans(situation)
        st.dataframe(
            [
                {
                    "Method": METHOD_LABELS[p.method],
                    "Average customer wait (min)": round(p.mean_customer_wait_min, 1),
                    "Predicted peak hot spot (°C)": p.predicted_peak_hot_spot_c,
                    "Predicted peak load (x rated)": p.predicted_peak_load_pu,
                }
                for p in plans
            ],
            hide_index=True,
        )

limits_caption()
