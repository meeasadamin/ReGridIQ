"""Saved plans and the engineer's decisions."""

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from regridiq.db.repository import list_history
from regridiq.db.session import default_engine
from regridiq.domain import METHOD_LABELS
from regridiq.ui import DONE, Accent, Icon, icon3d, limits_caption, page_header, tile

# Each tile: its label, the decision it counts (None: all of them), its icon and its tint.
TILES: tuple[tuple[str, str | None, Icon, Accent], ...] = (
    ("Saved plans", None, "folder", "blue"),
    ("Approved", "Approved", "check", "green"),
    ("Changed", "Changed", "pencil", "amber"),
    ("Rejected", "Rejected", "cross", "red"),
)

page_header(
    "Decisions",
    "Every plan an engineer approved, changed or rejected, newest first.",
    icon="memo",
    accent="green",
)

with Session(default_engine()) as session:
    entries = list_history(session, limit=200)

if entries:
    history = pd.DataFrame([entry.model_dump() for entry in entries])
    history["decision"] = history["decision"].map(lambda d: DONE[d].capitalize() if d else "-")
    history["method"] = history["method"].map(METHOD_LABELS)
    history["outage_h"] = history["outage_min"] / 60

    counts = history["decision"].value_counts()
    for place, (label, done, icon, accent) in zip(st.columns(4), TILES, strict=True):
        count = len(history) if done is None else int(counts.get(done, 0))
        tile(place, label, f"{count:,}", icon=icon, accent=accent, key=label.lower())

    # A badge column takes lists: the decision and the verdict are each a list of one.
    history["decision"] = [[done] for done in history["decision"]]
    history["verdict"] = [["Yes"] if safe else ["No"] for safe in history["safe_plan_found"]]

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
            "verdict",
            "method",
        ],
        column_config={
            "plan_id": st.column_config.NumberColumn("Plan", format="%d"),
            "created_at": st.column_config.DatetimeColumn("Saved", format="D MMM YYYY, HH:mm"),
            "decision": st.column_config.MultiselectColumn(
                "Decision",
                options=["Approved", "Changed", "Rejected"],
                color=["green", "yellow", "red"],
            ),
            "engineer": st.column_config.TextColumn("Engineer"),
            "note": st.column_config.TextColumn("Note", width="large"),
            "outage_h": st.column_config.NumberColumn("Outage (h)", format="%.2g"),
            "ambient_c": st.column_config.NumberColumn("Air (°C)", format="%.1f"),
            "verdict": st.column_config.MultiselectColumn(
                "Within limits", options=["Yes", "No"], color=["green", "red"]
            ),
            "method": st.column_config.TextColumn("Method"),
        },
        alt="Saved plans with the decision, the engineer and the situation they were made for",
    )
else:
    with st.container(border=True, horizontal_alignment="center"):
        st.space("small")
        st.markdown(f"### {icon3d('folder')} No decisions yet", text_alignment="center")
        st.caption(
            "Plans you approve, change or reject on the Restoration plan page are saved here, "
            "with your name and note.",
            text_alignment="center",
        )
        if st.button("Open the restoration plan", type="primary", icon=":material/timeline:"):
            st.switch_page("views/plan.py")
        st.space("small")

limits_caption()
