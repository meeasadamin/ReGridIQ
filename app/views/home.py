"""Home: what ReGridIQ does, and how far the build has got."""

import streamlit as st

from regridiq.steps import BUILD_STEPS
from regridiq.ui import limits_caption

st.title("ReGridIQ")
st.subheader("Which feeders to switch on first after load shedding, and how long to wait")

st.markdown(
    """
When a feeder comes back after a long outage, air conditioners and fridges start together and
UPS batteries recharge, so its load jumps above normal for a while. Switch every feeder on at
once and the shared grid-station transformer can overheat; wait too long and people sit in the
dark. ReGridIQ plans the order and the gaps:

1. **Read the situation:** outage length, time of day, temperature and each feeder's normal load.
2. **Predict the surge** for each feeder, with a safety margin on top.
3. **Calculate the temperature** in the shared transformer, minute by minute (IEC 60076-7).
4. **Plan the order:** switch on the next feeder as soon as both limits stay safe
   (120 °C hot spot, 1.5 times rated load). Hospitals and water pumps can go first.
5. **Explain the plan** in English or Urdu.
6. **The engineer approves, changes or rejects it**, and the decision is saved.
"""
)
st.warning("ReGridIQ only advises. It never controls real equipment.")

st.markdown("#### Build progress")
for step, title in BUILD_STEPS.items():
    st.markdown(f"{step}. {title}")

limits_caption()
