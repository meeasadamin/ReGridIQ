"""What if? Try a situation, such as a 6-hour outage at 45 °C (built in step 5)."""

import pandas as pd
import streamlit as st

from regridiq import services
from regridiq.charts import course_chart
from regridiq.ui import chart_theme, limits_caption, situation_form, until_built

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

        st.markdown("#### The shared transformer, minute by minute")
        at_once = services.make_plan(situation, "all_at_once")
        courses = dict(
            zip(
                ("Planner", "All at once"), services.predicted_courses([plan, at_once]), strict=True
            )
        )
        limits = services.get_station().limits
        tiles = st.columns(4)
        for column, (name, course) in zip((0, 2), courses.items(), strict=True):
            tiles[column].metric(
                f"{name}: highest hot spot", f"{course['hot_spot_c'].max():.0f} °C"
            )
            tiles[column + 1].metric(
                f"{name}: highest load (times rated)", f"{course['load_pu'].max():.2f}"
            )
        theme = chart_theme()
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
        with st.expander("The numbers behind the charts"):
            st.dataframe(
                pd.concat(
                    [c.assign(plan=name) for name, c in courses.items()], ignore_index=True
                ).round({"load_pu": 3, "hot_spot_c": 1}),
                hide_index=True,
            )

limits_caption()
