"""ReGridIQ in the browser. Run:  uv run regridiq serve app

Every page calls regridiq.services directly, so the app needs no separate API server.
"""

from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_icon=str(ASSETS.parent / "static" / "icons" / "bolt.png"), layout="wide")
st.html(ASSETS / "style.css")
# White on the navy header; in a phone's side menu, in the theme's own ink.
st.logo(
    str(ASSETS / f"logo-{st.context.theme.type or 'light'}.svg"),
    icon_image=str(ASSETS / "logo-header.svg"),
    size=36,
    icon_size=36,
)

# style.css shows each page's 3D icon in the header in place of the plain one named here. A
# title with a picture in it would put the picture's address in the browser's tab.
pages = [
    st.Page(
        "views/home.py",
        title="Overview",
        icon=":material/space_dashboard:",
        default=True,
        help="What ReGridIQ does, how it did on 1,000 simulated outages, and where to start.",
    ),
    st.Page(
        "views/plan.py",
        title="Restoration plan",
        icon=":material/timeline:",
        help="When to switch each feeder back on, and why. Approve, change or reject the plan.",
    ),
    st.Page(
        "views/what_if.py",
        title="What if?",
        icon=":material/science:",
        help="Try a situation before it happens: the planner against switching all at once.",
    ),
    st.Page(
        "views/compare.py",
        title="Compare methods",
        icon=":material/compare_arrows:",
        help="The planner against three simpler methods, on 1,000 outages and on one situation.",
    ),
    st.Page(
        "views/surge.py",
        title="The surge",
        icon=":material/show_chart:",
        help="How far above normal a feeder draws when it comes back, measured on Lahore homes.",
    ),
    st.Page(
        "views/ask.py",
        title="Ask the agent",
        icon=":material/forum:",
        help="Ask about a restoration in English, Urdu or Roman Urdu. Numbers come from tools.",
    ),
    st.Page(
        "views/history.py",
        title="Decisions",
        icon=":material/fact_check:",
        help="Every saved plan and what the engineer decided about it, newest first.",
    ),
]
st.navigation(pages, position="top").run()
