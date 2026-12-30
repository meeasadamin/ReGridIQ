"""Saved plans and the engineer's decisions."""

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from regridiq.db.repository import list_history
from regridiq.db.session import default_engine
from regridiq.domain import METHOD_LABELS
from regridiq.ui import DONE, limits_caption, page_header

page_header(
    "Decisions",
    "Every plan an engineer approved, changed or rejected, newest first.",
    icon=":material/fact_check:",
)

with Session(default_engine()) as session:
    entries = list_history(session, limit=200)

if entries:
    history = pd.DataFrame([entry.model_dump() for entry in entries])
    history["decision"] = history["decision"].map(lambda d: DONE[d].capitalize() if d else "-")
    history["method"] = history["method"].map(METHOD_LABELS)
    history["outage_h"] = history["outage_min"] / 60

    counts = history["decision"].value_counts()
    for tile, (label, done) in zip(
        st.columns(4),
        (
            ("Saved plans", None),
            ("Approved", "Approved"),
            ("Changed", "Changed"),
            ("Rejected", "Rejected"),
        ),
        strict=True,
    ):
        tile.metric(label, len(history) if done is None else int(counts.get(done, 0)), border=True)

    st.dataframe(
        history,
        hide_index=True,
        column_order=[
            "plan_id",
            "created_at",
            "decision",
            "engineer",
            "note",
            "outage_h",
            "ambient_c",
            "safe_plan_found",
            "method",
        ],
        column_config={
            "plan_id": st.column_config.NumberColumn("Plan", format="%d"),
            "created_at": st.column_config.DatetimeColumn("Saved", format="D MMM YYYY, HH:mm"),
            "decision": st.column_config.TextColumn("Decision"),
            "engineer": st.column_config.TextColumn("Engineer"),
            "note": st.column_config.TextColumn("Note", width="large"),
            "outage_h": st.column_config.NumberColumn("Outage (h)", format="%.2g"),
            "ambient_c": st.column_config.NumberColumn("Air (°C)", format="%.1f"),
            "safe_plan_found": st.column_config.CheckboxColumn("Within limits"),
            "method": st.column_config.TextColumn("Method"),
        },
        alt="Saved plans with the decision, the engineer and the situation they were made for",
    )
else:
    with st.container(border=True, horizontal_alignment="center"):
        st.space("small")
        st.markdown("### :material/inbox: No decisions yet", text_alignment="center")
        st.caption(
            "Plans you approve, change or reject on the Restoration plan page are saved here, "
            "with your name and note.",
            text_alignment="center",
        )
        if st.button("Open the restoration plan", type="primary", icon=":material/timeline:"):
            st.switch_page("views/plan.py")
        st.space("small")

limits_caption()
