"""Ask the AI agent, in English or Urdu (built in step 6)."""

import streamlit as st

from regridiq.agent.graph import ask
from regridiq.ui import limits_caption, until_built

st.title("Ask the agent")
st.markdown(
    "Ask in English, Urdu or Roman Urdu. The agent answers with ReGridIQ's own tools: every "
    "number comes from the code, not from the language model."
)

question = st.chat_input("e.g. Plan all feeders after a 6-hour outage at 45 °C, back at 8 pm")
if question:
    st.chat_message("user").write(question)
    with until_built():
        reply = ask(question)
        st.chat_message("assistant").write(reply.text)
        st.caption(f"Tools used: {', '.join(reply.tools_called) or 'none'}")

limits_caption()
