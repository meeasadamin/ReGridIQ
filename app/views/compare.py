"""All at once, fixed delay, lookup table and planner, side by side (steps 3 and 5)."""

import pandas as pd
import streamlit as st

from regridiq import services
from regridiq.charts import method_bars
from regridiq.domain import METHOD_LABELS
from regridiq.ui import (
    SHORT_METHOD_LABELS,
    chart_theme,
    limits_caption,
    page_header,
    situation_form,
    until_built,
    verdict,
    within_limits,
)

page_header(
    "Compare methods",
    "The planner against three simpler ways of switching feeders back on: all at once, one "
    "fixed delay between feeders, and a lookup table by outage length and temperature.",
    icon=":material/compare_arrows:",
)

table = services.results_table()
if table is None:
    st.info(
        "The results appear here after step 3 (`regridiq simulate compare`).",
        icon=":material/construction:",
    )
else:
    outages = int(table["outages"].iloc[0])
    results = table.assign(method=table["method"].map(SHORT_METHOD_LABELS))
    planner = results.set_index("method").loc["Planner"]
    st.subheader(f"Across {outages:,} simulated outages", anchor=False)
    st.markdown(
        f"Only the planner keeps both low: **{planner['over_limit_share']:.1%}** of outages "
        f"went over a limit, and customers waited **{planner['mean_customer_wait_min']:.1f} "
        "min** on average."
    )
    theme = chart_theme()
    over, wait = st.columns(2)
    with over.card("Outages that went over a limit", icon=":material/warning:"):
        st.altair_chart(
            method_bars(
                results,
                "over_limit_share",
                value_format=".1%",
                highlight="Planner",
                theme=theme,
            ),
            width="stretch",
        )
    with wait.card("Average customer wait (min)", icon=":material/schedule:"):
        st.altair_chart(
            method_bars(
                results,
                "mean_customer_wait_min",
                value_format=".1f",
                highlight="Planner",
                theme=theme,
            ),
            width="stretch",
        )
    limits = services.get_station().limits
    st.caption(
        "Each outage is played against a surge fitted to what the Lahore homes drew, not "
        "against the forecast the planner sees. Going over a limit means the hot spot passed "
        f"{limits.hot_spot_c:g} °C or the load {limits.load_pu:g} times rated."
    )

st.space("medium")
st.subheader("For one situation", anchor=False)
situation = situation_form()
if situation is not None:
    with until_built():
        plans = services.compare_plans(situation)
        courses = services.predicted_courses(plans)
        limits = services.get_station().limits
        st.table(
            pd.DataFrame(
                {
                    "Limits": [verdict(within_limits(c, limits)) for c in courses],
                    "Average wait (min)": [f"{p.mean_customer_wait_min:.1f}" for p in plans],
                    "Peak hot spot (°C)": [f"{c['hot_spot_c'].max():.1f}" for c in courses],
                    "Peak load (times rated)": [f"{c['load_pu'].max():.2f}" for c in courses],
                },
                index=pd.Index([METHOD_LABELS[p.method] for p in plans], name="Method"),
            ),
            border="horizontal",
        )
        st.caption(
            "Every method is checked against the surge the planner plans for, with the safety "
            "margin. The outages above use the true surge instead."
        )

limits_caption()
