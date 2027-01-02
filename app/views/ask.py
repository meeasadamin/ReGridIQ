"""Ask the AI agent, in English or Urdu (built in step 6)."""

from pathlib import Path

import anthropic
import streamlit as st

from regridiq.agent.graph import CLAUDE_SIGN_IN, ask
from regridiq.agent.grounding import invented_numbers
from regridiq.config import get_settings
from regridiq.ui import limits_caption, page_header

ICONS = Path(__file__).parents[1] / "static" / "icons"
AVATARS = {"user": str(ICONS / "engineer.png"), "assistant": str(ICONS / "robot.png")}
EXAMPLES = [
    "Plan all feeders after a 6-hour outage at 45 °C, back at 8 pm",
    "Compare the four methods after a 3-hour outage at 40 °C, back at 9 pm",
    "45 degree par 6 ghante ki load shedding ke baad raat 8 baje kaun sa feeder pehle chalayen?",
]

page_header(
    "Ask the agent",
    "Ask in English, Urdu or Roman Urdu. The agent answers with ReGridIQ's own tools: every "
    "number comes from the code, not from the language model.",
    icon="robot",
    accent="sky",
)
settings = get_settings()
st.caption(
    f":material/memory: Answers from **{settings.llm_model}**, "
    + (
        f"on the model server at {settings.llm_base_url}."
        if settings.llm_base_url
        else "through Claude's API."
    )
)

# What the page shows, and what Claude is sent with the next question.
chat: list[dict] = st.session_state.setdefault("agent-chat", [])
sources: dict = st.session_state.setdefault("agent-sources", {"questions": [], "results": []})


def show(turn: dict) -> None:
    with st.chat_message(turn["role"], avatar=AVATARS[turn["role"]]):
        st.markdown(turn["text"])
        if turn["role"] == "assistant":
            st.caption(f"Tools used: {', '.join(turn['tools']) or 'none'}")
            if turn["invented"]:
                numbers = ", ".join(f"{n:g}" for n in turn["invented"])
                st.warning(
                    f"No tool gave {numbers}. Check it on the Plan page before acting on it.",
                    icon=":material/warning:",
                )


def use_example() -> None:
    """Ask the example picked, once: the pill is cleared so a rerun doesn't ask it again."""
    st.session_state["agent-pending"] = st.session_state["agent-example"]
    st.session_state["agent-example"] = None


for turn in chat:
    show(turn)

# The chat box stays pinned to the bottom of the page wherever it is called, so it is read
# first: the examples are shown only while there is no question, typed or picked.
question = st.chat_input(
    "Ask about a restoration, e.g. a 6-hour outage at 45 °C, back at 8 pm"
) or st.session_state.pop("agent-pending", None)

if not chat and not question:
    st.pills(
        "Try an example",
        EXAMPLES,
        key="agent-example",
        on_change=use_example,
    )

if question:
    show({"role": "user", "text": question})
    try:
        with st.spinner("Working it out with the tools..."):
            reply = ask(question, history=st.session_state.get("agent-history", ()))
    except anthropic.AnthropicError as error:
        server = settings.llm_base_url
        st.error(
            f"The agent could not reach the model server at {server}: {error}\n\n"
            "Start it first (for Ollama: `ollama serve`), or leave REGRIDIQ_LLM_BASE_URL "
            "empty to use Claude."
            if server
            else f"The agent could not reach Claude: {error}\n\n{CLAUDE_SIGN_IN}",
            icon=":material/cloud_off:",
        )
    else:
        sources["questions"].append(question)
        sources["results"].extend(reply.tool_results)
        answer = {
            "role": "assistant",
            "text": reply.text,
            "tools": reply.tools_called,
            "invented": invented_numbers(
                reply.text,
                question="\n".join(sources["questions"]),
                tool_results=sources["results"],
            ),
        }
        chat.extend([{"role": "user", "text": question}, answer])
        st.session_state["agent-history"] = reply.messages
        show(answer)

if chat and st.button("Start a new conversation", icon=":material/restart_alt:", key="agent-reset"):
    for key in ("agent-chat", "agent-sources", "agent-history"):
        st.session_state.pop(key, None)
    st.rerun()

limits_caption()
