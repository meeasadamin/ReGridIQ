"""What if? Try a situation, such as a 6-hour outage at 45 °C (built in step 5)."""

import pandas as pd
import streamlit as st

from regridiq import services
from regridiq.charts import course_chart
from regridiq.ui import (
    chart_theme,
    limits_caption,
    page_header,
    peak_tiles,
    same_surge,
    situation_form,
    until_built,
    verdict,
    within_limits,
)

page_header(
    "What if?",
    "Try a situation before it happens: the planner against switching every feeder on at "
    "once. The default is a hard one: a 6-hour outage at 45 °C, supply back at 20:00.",
    icon=":material/science:",
)

situation = situation_form()
if situation is not None:
    with until_built():
        plan = services.make_plan(situation)
        at_once = services.make_plan(situation, "all_at_once")
        courses = dict(
            zip(
                ("Planner", "All at once"),
                services.predicted_courses([plan, at_once]),
                strict=True,
            )
        )
        limits = services.get_station().limits

        cards = (
            ("Planner", ":material/timeline:", "Switches on the next feeder once it is safe", plan),
            ("All at once", ":material/bolt:", "Every shed feeder at the same moment", at_once),
        )
        for column, (name, icon, caption, each) in zip(st.columns(2), cards, strict=True):
            course = courses[name]
            with column.card(name, icon=icon, caption=caption):
                st.markdown(verdict(within_limits(course, limits)))
                wait, hot_spot, load = st.columns(3)
                wait.metric("Average wait", f"{each.mean_customer_wait_min:.1f} min")
                peak_tiles((hot_spot, load), course, limits, border=False)

        theme = chart_theme()
        hot_card, load_card = st.columns(2)
        with hot_card.card("Hot spot, minute by minute", icon=":material/device_thermostat:"):
            st.altair_chart(
                course_chart(
                    courses,
                    "hot_spot_c",
                    limit=limits.hot_spot_c,
                    limit_label=f"Limit {limits.hot_spot_c:g} °C",
                    title="Hot spot (°C)",
                    value_format=".0f",
                    zero=False,
                    theme=theme,
                ),
                width="stretch",
            )
        with load_card.card("Load on the transformer", icon=":material/electric_bolt:"):
            st.altair_chart(
                course_chart(
                    courses,
                    "load_pu",
                    limit=limits.load_pu,
                    limit_label=f"Limit {limits.load_pu:g} times rated",
                    title="Load (times rated)",
                    theme=theme,
                ),
                width="stretch",
            )
        st.caption(
            "Both lines use the surge the planner plans for, with the safety margin: what it "
            "guards against, not a measurement."
            + (
                ""
                if plan.safe_plan_found
                else " With no safe plan, the planner's line has only the feeders it would "
                "switch on; the rest wait for the engineer."
            )
        )

        forecasts = services.predict_surge(situation)
        with st.card("The surge each feeder will draw", icon=":material/trending_up:"):
            same = same_surge(forecasts)
            if same is not None:
                st.markdown(
                    f"Every feeder: a predicted peak of **{same.peak:.2f} times** its normal "
                    f"load. The planner plans for **{same.peak_with_margin:.2f} times**, with "
                    "the safety margin on top."
                )
            else:
                st.dataframe(
                    [
                        {
                            "Feeder": f"F{f.feeder_id}",
                            "Predicted peak (times normal)": round(f.peak, 2),
                            "Planned for, with the margin": round(f.peak_with_margin, 2),
                        }
                        for f in forecasts
                    ],
                    hide_index=True,
                )

        with st.expander("The numbers behind the charts", icon=":material/table_chart:"):
            st.dataframe(
                pd.concat(
                    [c.assign(plan=name) for name, c in courses.items()], ignore_index=True
                ).round({"load_pu": 3, "hot_spot_c": 1}),
                hide_index=True,
            )

limits_caption()
