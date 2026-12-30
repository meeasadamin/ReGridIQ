"""The surge chart from real Lahore data (built in step 1)."""

import streamlit as st

from regridiq import services
from regridiq.charts import LATER_SHADE, surge_chart
from regridiq.ui import chart_theme, limits_caption, page_header, until_built

page_header(
    "The surge",
    "How much more than normal a feeder draws when it comes back after load shedding, "
    "measured on 41 Lahore homes (PRECON).",
    icon=":material/show_chart:",
)

with until_built():
    curve = services.surge_curve()
    peaks = curve.groupby("outage_bucket")["ratio"].max()
    starts = curve[curve["minute"] == 0].set_index("outage_bucket")["outages"]
    longest = max(peaks.index, key=lambda bucket: int(bucket.split("-")[0]))
    shortest = min(peaks.index, key=lambda bucket: int(bucket.split("-")[0]))

    highest, short, measured = st.columns(3)
    highest.metric(
        "Peak after the longest outages",
        f"{peaks[longest]:.2f}× normal",
        f"outages of {longest}",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )
    short.metric(
        "Peak after the shortest outages",
        f"{peaks[shortest]:.2f}× normal",
        f"outages of {shortest}",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )
    measured.metric(
        "Outages measured",
        f"{int(starts.sum()):,}",
        "in 41 homes, PRECON data",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )

    with st.card("Load after supply comes back", icon=":material/show_chart:"):
        theme = chart_theme()
        st.altair_chart(surge_chart(curve, theme=theme), width="stretch")
        st.caption(
            f"One line per outage length: the longer the outage, the {LATER_SHADE[theme]} the "
            "line. The load is the homes' total after the outage over their average at the "
            "same time on the 7 days before and after."
        )

limits_caption()
