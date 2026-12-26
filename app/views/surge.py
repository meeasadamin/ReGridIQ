"""The surge chart from real Lahore data (built in step 1)."""

import streamlit as st

from regridiq import services
from regridiq.ui import limits_caption, until_built

st.title("The surge after load shedding")
st.markdown(
    "How much more than normal a feeder draws when it comes back, measured on 41 Lahore "
    "homes (PRECON). The ratio is total load after the outage over the same homes' average "
    "load at that time on the 7 days before and after."
)

with until_built():
    curve = services.surge_curve()
    st.line_chart(curve, x="minute", y="ratio", color="outage_bucket")
    st.caption("Minutes after supply came back; one line per outage length.")

limits_caption()
