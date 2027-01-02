"""The agent loop, with a scripted stand-in for Claude. The tools it calls are the real ones."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import Any

import anthropic
import pytest

from regridiq import services
from regridiq.agent import graph
from regridiq.agent.graph import FALLBACK_BETA, MAX_TOOL_ROUNDS, ask
from regridiq.agent.prompts import SYSTEM_PROMPT
from regridiq.agent.tools import TOOLS
from regridiq.config import Settings, get_settings

HOT_EVENING = {"outage_hours": 6, "ambient_c": 45, "hour_of_day": 20, "feeders": []}


class ScriptedClaude:
    """Answers with the replies it was given, in order, and keeps every request it got.
    Once they run out it keeps giving `then`."""

    def __init__(self, *replies: SimpleNamespace, then: SimpleNamespace | None = None) -> None:
        self.replies = list(replies)
        self.then = then
        self.requests: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request: Any) -> SimpleNamespace:
        self.requests.append({**request, "messages": list(request["messages"])})
        if self.replies:
            return self.replies.pop(0)
        assert self.then is not None, "Claude was asked more often than the script expected"
        return self.then


def text(words: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=words)


def tool_use(block_id: str, name: str, arguments: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", id=block_id, name=name, input=arguments)


def thinking() -> SimpleNamespace:
    return SimpleNamespace(type="thinking", thinking="", signature="sig")


def reply(
    *content: SimpleNamespace, stop: str = "end_turn", details: Any = None
) -> SimpleNamespace:
    return SimpleNamespace(content=list(content), stop_reason=stop, stop_details=details)


PLAN_CALL = {**HOT_EVENING, "pinned_first": [], "method": "planner"}


def test_the_agent_runs_the_tool_claude_asks_for_then_answers():
    asked = reply(thinking(), tool_use("t1", "make_plan", PLAN_CALL), stop="tool_use")
    claude = ScriptedClaude(asked, reply(thinking(), text("Wait 46.5 min on average.")))
    answer = ask("Plan all feeders after 6 hours at 45 °C, back at 20:00", client=claude)

    assert answer.text == "Wait 46.5 min on average."
    assert answer.tools_called == ("make_plan",)
    assert answer.tool_inputs == (PLAN_CALL,)
    expected_wait = round(
        services.make_plan(services.make_situation(6, 45, 20)).mean_customer_wait_min, 1
    )
    assert answer.tool_results[0]["mean_customer_wait_min"] == expected_wait
    second = claude.requests[1]["messages"]
    assert second[1] == {"role": "assistant", "content": asked.content}  # exactly as it came
    [result] = second[2]["content"]
    assert result["type"] == "tool_result"
    assert result["tool_use_id"] == "t1"
    assert json.loads(result["content"]) == answer.tool_results[0]


def test_every_request_uses_the_settings_the_design_fixes():
    claude = ScriptedClaude(reply(text("Which temperature?")))
    ask("Plan it", client=claude)
    [request] = claude.requests
    settings = get_settings()
    assert request["model"] == settings.llm_model
    assert request["output_config"] == {"effort": settings.llm_effort}
    assert request["system"] == SYSTEM_PROMPT
    assert request["tools"] == TOOLS
    assert request["fallbacks"] == "default"
    assert FALLBACK_BETA in request["betas"]
    assert "thinking" not in request
    assert "tool_choice" not in request


def test_a_failed_tool_goes_back_as_an_error_claude_can_fix():
    bad = {**HOT_EVENING, "feeders": [42]}
    claude = ScriptedClaude(
        reply(tool_use("t1", "predict_surge", bad), stop="tool_use"),
        reply(text("There is no feeder 42; the feeders are 1 to 10.")),
    )
    answer = ask("Surge on feeder 42?", client=claude)
    [result] = claude.requests[1]["messages"][-1]["content"]
    assert result["is_error"] is True
    assert "feeder" in result["content"]
    assert answer.tool_results == ({"error": result["content"]},)


def test_numbers_a_model_sends_as_text_still_reach_the_tool():
    as_text = {"outage_hours": "6", "ambient_c": "45", "hour_of_day": "20", "feeders": "[]"}
    claude = ScriptedClaude(
        reply(tool_use("t1", "predict_surge", as_text), stop="tool_use"), reply(text("Done."))
    )
    answer = ask("Surge after 6 hours at 45 °C, back at 20:00?", client=claude)
    assert answer.tool_inputs == (HOT_EVENING,)
    assert "error" not in answer.tool_results[0]


def test_all_results_of_one_turn_go_back_in_one_message():
    claude = ScriptedClaude(
        reply(
            tool_use("t1", "predict_surge", HOT_EVENING),
            tool_use("t2", "open_breaker", HOT_EVENING),
            stop="tool_use",
        ),
        reply(text("Done.")),
    )
    answer = ask("Surge, and open a breaker", client=claude)
    last = claude.requests[1]["messages"][-1]
    assert last["role"] == "user"
    assert [block["tool_use_id"] for block in last["content"]] == ["t1", "t2"]
    assert [block.get("is_error", False) for block in last["content"]] == [False, True]
    assert answer.tools_called == ("predict_surge", "open_breaker")


def test_a_refusal_is_reported_not_read_as_an_answer():
    details = SimpleNamespace(category="cyber", explanation="Declined by a safety check.")
    claude = ScriptedClaude(reply(text("Partial"), stop="refusal", details=details))
    answer = ask("Something odd", client=claude)
    assert "declined" in answer.text.lower()
    assert "Partial" not in answer.text
    assert answer.stopped == "refusal"


def test_an_answer_cut_short_says_so():
    claude = ScriptedClaude(reply(text("Switch feeder 1 first, then"), stop="max_tokens"))
    answer = ask("Plan it", client=claude)
    assert answer.text.startswith("Switch feeder 1 first, then")
    assert "cut short" in answer.text
    assert answer.stopped == "max_tokens"


def test_the_agent_stops_after_too_many_tool_rounds():
    loop = reply(tool_use("t", "open_breaker", HOT_EVENING), stop="tool_use")
    claude = ScriptedClaude(then=loop)
    answer = ask("Keep going", client=claude)
    assert len(answer.tools_called) == MAX_TOOL_ROUNDS
    assert len(claude.requests) == MAX_TOOL_ROUNDS + 1
    assert answer.stopped == "too_many_tool_rounds"
    assert "stopped" in answer.text


def test_a_follow_up_question_carries_the_earlier_conversation():
    first = ask("Hello", client=ScriptedClaude(reply(text("Hi. What happened?"))))
    claude = ScriptedClaude(reply(text("Which temperature?")))
    ask("Six hours off", history=first.messages, client=claude)
    sent = claude.requests[0]["messages"]
    assert sent[: len(first.messages)] == list(first.messages)
    assert sent[-1] == {"role": "user", "content": "Six hours off"}


def test_the_tokens_of_every_call_are_added_up():
    asked = reply(tool_use("t1", "open_breaker", HOT_EVENING), stop="tool_use")
    asked.usage = SimpleNamespace(input_tokens=2000, output_tokens=300)
    answer = reply(text("No."))
    answer.usage = SimpleNamespace(input_tokens=2500, output_tokens=120)
    result = ask("Open it", client=ScriptedClaude(asked, answer))
    assert (result.input_tokens, result.output_tokens) == (4500, 420)


LOCAL = {"llm_model": "qwen3:8b", "llm_base_url": "http://localhost:11434"}


def test_a_local_model_gets_the_same_request_without_claude_only_options(monkeypatch):
    monkeypatch.setattr(graph, "get_settings", lambda: Settings(_env_file=None, **LOCAL))
    claude = ScriptedClaude(reply(text("Which temperature?")))
    ask("Plan it", client=claude)
    [request] = claude.requests
    assert request["model"] == "qwen3:8b"
    assert request["system"] == SYSTEM_PROMPT
    assert request["tools"] == TOOLS
    assert "betas" not in request  # the fallback is a Claude feature
    assert "fallbacks" not in request


def test_a_local_model_needs_no_claude_sign_in(tmp_path, monkeypatch):
    for name in [name for name in os.environ if name.startswith("ANTHROPIC_")]:
        monkeypatch.delenv(name)
    for home in ("APPDATA", "HOME", "USERPROFILE"):
        monkeypatch.setenv(home, str(tmp_path))
    monkeypatch.setattr(graph, "get_settings", lambda: Settings(_env_file=None, **LOCAL))
    graph.default_client.cache_clear()
    try:
        client = graph.default_client()
    finally:
        graph.default_client.cache_clear()
    assert str(client.base_url).startswith("http://localhost:11434")
    assert client.max_retries == 0  # a retry on a laptop would ask the same slow question again


def test_no_way_to_reach_claude_is_said_before_any_request(tmp_path, monkeypatch):
    for name in [name for name in os.environ if name.startswith("ANTHROPIC_")]:
        monkeypatch.delenv(name)
    for home in ("APPDATA", "HOME", "USERPROFILE"):  # where a saved sign-in would be
        monkeypatch.setenv(home, str(tmp_path))
    monkeypatch.setattr(graph, "get_settings", lambda: Settings(_env_file=None))
    graph.default_client.cache_clear()
    try:
        with pytest.raises(anthropic.AnthropicError, match="ant auth login"):
            graph.default_client()
    finally:
        graph.default_client.cache_clear()
