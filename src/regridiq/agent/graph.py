"""The agent loop as a small LangGraph graph (build step 6).

    START -> call_model --(stop_reason is "tool_use")--> run_tools --> call_model
                        \\--(anything else)--> END

call_model sends the conversation to Claude with the official `anthropic` SDK. run_tools
runs every tool Claude asked for (tools.run_tool) and sends all the results back in one
user message.

Decided already (docs/DESIGN.md, "The agent"):

* Model and effort come from Settings: claude-opus-5-5 at effort "medium" by default, set
  with output_config={"effort": ...}. This model always thinks (adaptive thinking): do not
  try to switch thinking off.
* Never edit or reorder earlier messages. Append response.content exactly as it came back,
  so the thinking blocks stay valid.
* Keep tool_choice at "auto": this model rejects forcing a tool. The system prompt and the
  strict tool schemas do the steering.
* Check stop_reason for "refusal" before reading the reply, and turn on the server-side
  fallback (betas=["server-side-fallback-2026-07-01"], fallbacks="default").
* A tool that fails comes back as a tool_result with is_error set, so Claude can recover.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from regridiq.steps import NotBuiltYet


@dataclass(frozen=True)
class AgentReply:
    text: str
    tools_called: tuple[str, ...]  # tool names in call order, for the evaluation
    tool_results: tuple[dict[str, Any], ...]  # what the tools returned, to check numbers against


def build_graph() -> Any:
    """The compiled LangGraph graph (call_model, run_tools and the edge between them)."""
    raise NotBuiltYet(6, "the LangGraph agent")


def ask(question: str, *, history: Sequence[dict[str, Any]] = ()) -> AgentReply:
    """Ask one question, optionally after earlier messages, and return the reply."""
    raise NotBuiltYet(6, "asking the agent")
