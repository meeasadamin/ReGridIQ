"""Overview: what ReGridIQ does, how it did on the simulated outages, and where to start."""

import streamlit as st

from regridiq import services
from regridiq.ui import limits_caption

HOW_IT_WORKS = [
    (
        ":material/input:",
        "Read the situation",
        "Outage length, time of day, air temperature and each feeder's normal load.",
    ),
    (
        ":material/trending_up:",
        "Predict the surge",
        "How far above normal each feeder will draw when it comes back, with a safety "
        "margin on top.",
    ),
    (
        ":material/device_thermostat:",
        "Model the transformer",
        "The hot-spot temperature of the shared grid-station transformer, minute by minute "
        "(IEC 60076-7).",
    ),
    (
        ":material/format_list_numbered:",
        "Plan the order",
        "Switch on the next feeder as soon as both limits stay safe: 120 °C hot spot and "
        "1.5 times rated load. Hospitals and water works can go first.",
    ),
    (
        ":material/translate:",
        "Explain every step",
        "The numbers behind each switch, and an agent that answers in English or Urdu.",
    ),
    (
        ":material/how_to_reg:",
        "The engineer decides",
        "Approve, change or reject the plan. Every decision is saved with a name.",
    ),
]

hero, _ = st.columns([3, 1])
with hero:
    st.badge("Advice for grid-station control rooms", icon=":material/bolt:", color="blue")
    st.title("ReGridIQ", anchor=False)
    st.subheader("Which feeders to switch on first after load shedding, and when", anchor=False)
    st.markdown(
        "When supply comes back after a long outage, air conditioners and fridges start "
        "together and UPS batteries recharge, so each feeder draws more than normal for a "
        "while. Switch every feeder on at once and the shared transformer can overheat; wait "
        "too long and people sit in the dark. ReGridIQ plans the order and the gaps."
    )
    with st.container(horizontal=True):
        if st.button(
            "Plan a restoration",
            type="primary",
            icon=":material/arrow_forward:",
            icon_position="right",
        ):
            st.switch_page("views/plan.py")
        if st.button("Try a hot evening", icon=":material/science:"):
            st.switch_page("views/what_if.py")
    st.caption(
        ":material/verified_user: Advice only: ReGridIQ never switches real equipment. "
        "The engineer approves, changes or rejects every plan."
    )

table = services.results_table()
if table is not None:
    by_method = table.set_index("method")
    planner = by_method.loc["planner"]
    others = by_method.drop(index="planner")
    timed = others[others["mean_customer_wait_min"] > 1]  # the methods that wait on a clock

    st.space("medium")
    st.subheader(f"Tested on {int(planner['outages']):,} simulated outages", anchor=False)
    over, wait, sure = st.columns(3)
    over.metric(
        "Outages that went over a limit",
        f"{planner['over_limit_share']:.1%}",
        f"{others['over_limit_share'].min():.1%} to {others['over_limit_share'].max():.1%} "
        "for the other methods",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )
    wait.metric(
        "Average wait for supply",
        f"{planner['mean_customer_wait_min']:.1f} min",
        f"{timed['mean_customer_wait_min'].min():.0f} to "
        f"{timed['mean_customer_wait_min'].max():.0f} min for the methods on a timer",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )
    curve = services.surge_curve()
    sure.metric(
        "Real outages behind the surge",
        f"{int(curve.loc[curve['minute'] == 0, 'outages'].sum()):,}",
        "measured in 41 Lahore homes (PRECON)",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )

st.space("medium")
st.subheader("How it works", anchor=False)
with st.grid(3, gap="medium"):
    for number, (icon, title, text) in enumerate(HOW_IT_WORKS, start=1):
        with st.card(f"{number}. {title}", icon=icon):
            st.markdown(text)

limits_caption()
