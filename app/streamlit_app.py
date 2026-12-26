"""ReGridIQ in the browser. Run:  uv run regridiq serve app

Every page calls regridiq.services directly, so the app needs no separate API server.
"""

import streamlit as st

st.set_page_config(page_title="ReGridIQ", page_icon="⚡", layout="wide")

pages = [
    st.Page("views/home.py", title="Home", icon="🏠", default=True),
    st.Page("views/surge.py", title="The surge", icon="📈"),
    st.Page("views/plan.py", title="Restoration plan", icon="🗺️"),
    st.Page("views/what_if.py", title="What if?", icon="🌡️"),
    st.Page("views/compare.py", title="Compare methods", icon="⚖️"),
    st.Page("views/ask.py", title="Ask the agent", icon="💬"),
    st.Page("views/history.py", title="Decisions", icon="🗂️"),
]
st.navigation(pages).run()
