"""Saved plans and the engineer's decisions."""

import streamlit as st
from sqlalchemy.orm import Session

from regridiq.db.repository import list_history
from regridiq.db.session import default_engine
from regridiq.ui import limits_caption

st.title("Decisions")
st.markdown("Every plan an engineer approved, changed or rejected, newest first.")

with Session(default_engine()) as session:
    entries = list_history(session, limit=200)

if entries:
    st.dataframe([entry.model_dump() for entry in entries], hide_index=True)
else:
    st.info("No decisions saved yet. They are saved from the Restoration plan page.")

limits_caption()
