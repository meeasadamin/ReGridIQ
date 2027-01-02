"""The surge chart from real Lahore data (built in step 1)."""

import streamlit as st

from regridiq import services
from regridiq.charts import LATER_SHADE, surge_chart
from regridiq.ui import chart_theme, icon3d, limits_caption, page_header, tile, until_built

page_header(
    "The surge",
    "How much more than normal a feeder draws when it comes back after load shedding, "
    "measured on 41 Lahore homes (PRECON).",
    icon="chart",
    accent="amber",
)

with until_built():
    curve = services.surge_curve()
    peaks = curve.groupby("outage_bucket")["ratio"].max()
    starts = curve[curve["minute"] == 0].set_index("outage_bucket")["outages"]
    longest = max(peaks.index, key=lambda bucket: int(bucket.split("-")[0]))
    shortest = min(peaks.index, key=lambda bucket: int(bucket.split("-")[0]))

    highest, short, measured = st.columns(3)
    tile(
        highest,
        "Peak after the longest outages",
        f"{peaks[longest]:.2f}× normal",
        f"outages of {longest}",
        icon="bolt",
        accent="amber",
        key="longest",
    )
    tile(
        short,
        "Peak after the shortest outages",
        f"{peaks[shortest]:.2f}× normal",
        f"outages of {shortest}",
        icon="hourglass",
        accent="blue",
        key="shortest",
    )
    tile(
        measured,
        "Outages measured",
        f"{int(starts.sum()):,}",
        "in 41 homes, PRECON data",
        icon="houses",
        accent="violet",
        key="measured",
    )

    with st.card(f"{icon3d('chart')} Load after supply comes back"):
        theme = chart_theme()
        st.altair_chart(surge_chart(curve, theme=theme), width="stretch")
        st.caption(
            f"One line per outage length: the longer the outage, the {LATER_SHADE[theme]} the "
            "line. The load is the homes' total after the outage over their average at the "
            "same time on the 7 days before and after."
        )

limits_caption()
