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

Settings.llm_base_url can point the same loop at a local model server (Ollama), to test it
free. Then the request leaves out the fallback, which only Claude's API has, and no Claude
sign-in is needed.
"""

from __future__ import annotations

import json
import operator
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any, TypedDict

import anthropic
from langgraph.graph import END, START, StateGraph

from regridiq.agent.prompts import SYSTEM_PROMPT
from regridiq.agent.tools import TOOLS, read_arguments, run_tool
from regridiq.config import get_settings

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Thinking and answer together. Below the SDK's ceiling for a request that does not stream.
MAX_TOKENS = 16_000
# A question needs one to three rounds of tools; more means the agent is going round in circles.
MAX_TOOL_ROUNDS = 8
# A laptop's processor can take many minutes over one reply from a local model.
LOCAL_TIMEOUT_S = 30 * 60
# What to do when Claude cannot be reached, for the app and the command line.
CLAUDE_SIGN_IN = (
    "On your own machine, sign in once with `ant auth login`, or put ANTHROPIC_API_KEY in "
    ".env. When deployed, set ANTHROPIC_API_KEY as a secret."
)


@dataclass(frozen=True)
class AgentReply:
    text: str
    tools_called: tuple[str, ...]  # tool names in call order, for the evaluation
    tool_results: tuple[dict[str, Any], ...]  # what the tools returned, to check numbers against
    tool_inputs: tuple[dict[str, Any], ...] = ()  # the arguments of each call, in the same order
    # "end_turn" for an answer; "refusal", "max_tokens" or "too_many_tool_rounds" if not.
    stopped: str = "end_turn"
    # The conversation to pass as history with the next question. After anything but an
    # answer it is the history from before this question, which Claude cannot continue from.
    messages: tuple[dict[str, Any], ...] = ()
    # Added up over every call to Claude for this question, to know what an answer costs.
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class _ToolCall:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]


class _State(TypedDict):
    messages: Annotated[list[dict[str, Any]], operator.add]  # only ever appended to
    tool_calls: Annotated[list[_ToolCall], operator.add]
    rounds: int
    stop_reason: str
    stop_details: Any
    input_tokens: Annotated[int, operator.add]
    output_tokens: Annotated[int, operator.add]


def build_graph(client: Any = None) -> Any:
    """The compiled LangGraph graph (call_model, run_tools and the edge between them).

    client is anything with `.beta.messages.create(...)`: the real anthropic.Anthropic()
    by default, a scripted stand-in in the tests.
    """
    claude: Any = client or default_client()
    settings = get_settings()

    def call_model(state: _State) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": settings.llm_model,
            "max_tokens": MAX_TOKENS,
            "system": SYSTEM_PROMPT,
            "tools": TOOLS,
            "messages": state["messages"],
            "output_config": {"effort": settings.llm_effort},
        }
        if not settings.llm_base_url:  # the fallback is a feature of Claude's own API
            request |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        response = claude.beta.messages.create(**request)
        usage = getattr(response, "usage", None)
        return {
            "messages": [{"role": "assistant", "content": response.content}],
            "stop_reason": response.stop_reason,
            "stop_details": getattr(response, "stop_details", None),
            "input_tokens": getattr(usage, "input_tokens", 0),
            "output_tokens": getattr(usage, "output_tokens", 0),
        }

    def run_tools(state: _State) -> dict[str, Any]:
        blocks = [block for block in state["messages"][-1]["content"] if block.type == "tool_use"]
        results: list[dict[str, Any]] = []
        calls: list[_ToolCall] = []
        for block in blocks:
            arguments = read_arguments(block.name, dict(block.input))
            try:
                result = run_tool(block.name, arguments)
            except ValueError as error:  # a bad call: tell Claude why, so it can fix it
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(error),
                        "is_error": True,
                    }
                )
                calls.append(_ToolCall(block.name, arguments, {"error": str(error)}))
            else:
                content = json.dumps(result, ensure_ascii=False)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": content})
                calls.append(_ToolCall(block.name, arguments, result))
        return {
            "messages": [{"role": "user", "content": results}],
            "tool_calls": calls,
            "rounds": state["rounds"] + 1,
        }

    def next_node(state: _State) -> str:
        wants_tools = state["stop_reason"] == "tool_use"
        return "run_tools" if wants_tools and state["rounds"] < MAX_TOOL_ROUNDS else END

    graph = StateGraph(_State)
    graph.add_node("call_model", call_model)
    graph.add_node("run_tools", run_tools)
    graph.add_edge(START, "call_model")
    graph.add_conditional_edges("call_model", next_node, ["run_tools", END])
    graph.add_edge("run_tools", "call_model")
    return graph.compile()


def ask(question: str, *, history: Sequence[dict[str, Any]] = (), client: Any = None) -> AgentReply:
    """Ask one question, optionally after earlier messages, and return the reply."""
    start: _State = {
        "messages": [*history, {"role": "user", "content": question}],
        "tool_calls": [],
        "rounds": 0,
        "stop_reason": "",
        "stop_details": None,
        "input_tokens": 0,
        "output_tokens": 0,
    }
    state = build_graph(client).invoke(start, {"recursion_limit": 2 * MAX_TOOL_ROUNDS + 3})
    last = state["messages"][-1]["content"]
    words = "".join(block.text for block in last if block.type == "text").strip()
    stopped = state["stop_reason"]
    match stopped:
        case "refusal":
            text = _declined(state["stop_details"])
        case "max_tokens":
            text = f"{words}\n\n(The answer was cut short.)"
        case "tool_use":
            stopped = "too_many_tool_rounds"
            text = (
                f"The agent stopped after {MAX_TOOL_ROUNDS} rounds of tool calls without an "
                "answer. Try asking again, more simply."
            )
        case _:
            text = words
    calls: list[_ToolCall] = state["tool_calls"]
    return AgentReply(
        text=text,
        tools_called=tuple(call.name for call in calls),
        tool_results=tuple(call.result for call in calls),
        tool_inputs=tuple(call.arguments for call in calls),
        stopped=stopped,
        messages=tuple(state["messages"]) if stopped == "end_turn" else tuple(history),
        input_tokens=state["input_tokens"],
        output_tokens=state["output_tokens"],
    )


@lru_cache(maxsize=1)
def default_client() -> anthropic.Anthropic:
    """The Claude client: the key from settings if there is one, else `ant auth login`.

    With neither, the SDK would make a client anyway and fail on the first request with a
    TypeError, so say so here, as the SDK's own error that the app and the CLI explain.
    With a local model server in settings, a client for that server instead.
    """
    settings = get_settings()
    if settings.llm_base_url:
        # Ollama ignores the key, but the SDK will not send a request without one. No retries:
        # a retry after a timeout would ask the same slow question all over again.
        return anthropic.Anthropic(
            base_url=settings.llm_base_url,
            api_key="local",
            timeout=LOCAL_TIMEOUT_S,
            max_retries=0,
        )
    key = settings.anthropic_api_key
    client = anthropic.Anthropic(api_key=key.get_secret_value()) if key else anthropic.Anthropic()
    if client.api_key is None and client.auth_token is None and client.credentials is None:
        raise anthropic.AnthropicError("no API key and no `ant auth login` sign-in was found.")
    return client


def _declined(details: Any) -> str:
    explanation = getattr(details, "explanation", None)
    text = "Claude declined to answer this question."
    return f"{text} {explanation}" if explanation else text
