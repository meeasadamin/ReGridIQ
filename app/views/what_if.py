"""What if? Try a situation, such as a 6-hour outage at 45 °C (built in step 5)."""

import pandas as pd
import streamlit as st

from regridiq import services
from regridiq.charts import course_chart
from regridiq.domain import Plan
from regridiq.ui import (
    Icon,
    chart_theme,
    icon3d,
    limits_caption,
    page_header,
    peak_tiles,
    same_surge,
    situation_form,
    until_built,
    verdict,
    wait_tile,
    within_limits,
)

page_header(
    "What if?",
    "Try a situation before it happens: the planner against switching every feeder on at "
    "once. The default is a hard one: a 6-hour outage at 45 °C, supply back at 20:00.",
    icon="test-tube",
    accent="violet",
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
        station = services.get_station()
        limits = station.limits

        cards: tuple[tuple[str, Icon, str, Plan], ...] = (
            ("Planner", "traffic-light", "Switches on the next feeder once it is safe", plan),
            ("All at once", "bolt", "Every shed feeder at the same moment", at_once),
        )
        for column, (name, icon, caption, each) in zip(st.columns(2), cards, strict=True):
            course = courses[name]
            with column.card(f"{icon3d(icon)} {name}", caption=caption):
                st.markdown(verdict(within_limits(course, limits)))
                wait, hot_spot, load = st.columns(3)
                wait_tile(wait, each, station, key=f"{icon}-wait", small=True)
                peak_tiles((hot_spot, load), course, limits, key=icon, small=True)

        theme = chart_theme()
        hot_card, load_card = st.columns(2)
        with hot_card.card(f"{icon3d('thermometer')} Hot spot, minute by minute"):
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
        with load_card.card(f"{icon3d('plug')} Load on the transformer"):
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
        with st.card(f"{icon3d('chart')} The surge each feeder will draw"):
            same = same_surge(forecasts)
            if same is not None:
                st.markdown(
                    f"Every feeder: a predicted peak of **{same.peak:.2f} times** its normal "
                    f"load. The planner plans for **{same.peak_with_margin:.2f} times**, with "
                    "the safety margin on top."
                )
            else:
                with st.container(key="table-surge"):
                    st.table(
                        pd.DataFrame(
                            {
                                "Predicted peak": [f"{f.peak:.2f}× normal" for f in forecasts],
                                "Planned for, with the margin": [
                                    f"**{f.peak_with_margin:.2f}× normal**" for f in forecasts
                                ],
                            },
                            index=pd.Index(
                                [f":blue-badge[**F{f.feeder_id}**]" for f in forecasts],
                                name="Feeder",
                            ),
                        ),
                        border="horizontal",
                        alt="The surge predicted and planned for on each feeder",
                    )

        with st.expander("The numbers behind the charts", icon=":material/table_chart:"):
            st.dataframe(
                pd.concat(
                    [c.assign(plan=name) for name, c in courses.items()], ignore_index=True
                ).round({"load_pu": 3, "hot_spot_c": 1}),
                hide_index=True,
            )

limits_caption()
