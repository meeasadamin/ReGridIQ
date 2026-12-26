"""What if? Try a situation, such as a 6-hour outage at 45 °C (built in step 5)."""

import streamlit as st

from regridiq import services
from regridiq.ui import limits_caption, situation_form, until_built

st.title("What if?")
st.markdown(
    "Try a situation before it happens. The default is a hard one: a 6-hour outage at 45 °C "
    "with supply back at 8 pm."
)

situation = situation_form("what-if", outage_hours=6.0, ambient_c=45.0, hour=20)
if situation is not None:
    with until_built():
        forecasts = services.predict_surge(situation)
        st.dataframe(
            [
                {
                    "Feeder": f.feeder_id,
                    "Predicted peak (x normal)": round(f.peak, 2),
                    "Planned for, with margin": round(f.peak_with_margin, 2),
                }
                for f in forecasts
            ],
            hide_index=True,
        )
        plan = services.make_plan(situation)
        st.metric(
            "Average customer wait with the planner", f"{plan.mean_customer_wait_min:.1f} min"
        )
        # Step 5 adds: the transformer's predicted hot spot and load, minute by minute.

limits_caption()
