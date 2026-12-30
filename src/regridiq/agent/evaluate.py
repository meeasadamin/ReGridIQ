"""The agent's test: 40 questions with known answers (build step 6).

Target from the plan: the right tool in 36 or more, and no invented numbers. The "known
answer" to a question is what its tool returns for those arguments, so the check is that the
agent called the right tool, with the right situation, and quoted it faithfully.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import anthropic
import yaml
from pydantic import Field

from regridiq.agent.graph import AgentReply
from regridiq.agent.grounding import invented_numbers
from regridiq.config import get_config
from regridiq.domain import PAKISTAN_TIME, Record

RIGHT_TOOL_TARGET = 36
# Questions asked at once. Each waits on Claude most of the time, so a few at once saves
# minutes without hitting rate limits.
WORKERS = 4


class Question(Record):
    id: str
    lang: Literal["en", "ur", "roman-ur"]
    question: str
    expect_tools: tuple[str, ...] = Field(description="Any of these counts; empty means no tool")
    expect_args: dict[str, Any] = Field(default_factory=dict)


def load_questions(path: Path) -> list[Question]:
    """Read evals/agent_questions.yaml."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [Question.model_validate(item) for item in data["questions"]]


@dataclass(frozen=True)
class Scored:
    """One question, the reply and what the test made of it."""

    question: Question
    reply: AgentReply | None  # None when the call to Claude failed
    right_tool: bool
    invented: tuple[float, ...]
    problem: str  # empty when the question passed


@dataclass(frozen=True)
class EvalReport:
    total: int
    right_tool: int
    with_invented_numbers: int
    failures: tuple[str, ...]  # one line per failed question, for the report
    scored: tuple[Scored, ...] = ()

    @property
    def passed(self) -> bool:
        return self.right_tool >= RIGHT_TOOL_TARGET and self.with_invented_numbers == 0

    @property
    def tokens(self) -> tuple[int, int]:
        """Input and output tokens over the whole test."""
        replies = [s.reply for s in self.scored if s.reply is not None]
        return sum(r.input_tokens for r in replies), sum(r.output_tokens for r in replies)


def run_eval(
    questions: Sequence[Question],
    ask: Callable[[str], AgentReply] | None = None,
    *,
    workers: int = WORKERS,
) -> EvalReport:
    """Ask every question and score the replies. ask defaults to agent.graph.ask."""
    if ask is None:
        from regridiq.agent.graph import ask as ask_claude

        ask = ask_claude
    answer = ask

    def score_one(question: Question) -> Scored:
        try:
            reply = answer(question.question)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            raise  # every other question would fail the same way
        except anthropic.APIError as error:
            return Scored(question, None, False, (), f"{question.id}: {error.__class__.__name__}")
        return score(question, reply)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        scored = tuple(pool.map(score_one, questions))
    return EvalReport(
        total=len(scored),
        right_tool=sum(s.right_tool for s in scored),
        with_invented_numbers=sum(bool(s.invented) for s in scored),
        failures=tuple(s.problem for s in scored if s.problem),
        scored=scored,
    )


def score(question: Question, reply: AgentReply) -> Scored:
    """Did the reply call the right tool with the right situation, and invent no numbers?"""
    problems = []
    if reply.stopped != "end_turn":
        problems.append(f"stopped ({reply.stopped})")
    tool_problem = _tool_problem(question, reply)
    if tool_problem:
        problems.append(tool_problem)
    invented = tuple(
        invented_numbers(reply.text, question=question.question, tool_results=reply.tool_results)
    )
    if invented:
        problems.append(f"invented numbers {', '.join(f'{n:g}' for n in invented)}")
    return Scored(
        question=question,
        reply=reply,
        right_tool=reply.stopped == "end_turn" and not tool_problem,
        invented=invented,
        problem=f"{question.id}: {'; '.join(problems)}" if problems else "",
    )


def to_markdown(report: EvalReport, *, model: str, effort: str, server: str = "") -> str:
    """results/agent_eval.md: the score, what failed, every question and every answer.

    server is the local model server's address, if the answers came from one, not Claude.
    """
    tokens_in, tokens_out = report.tokens
    who = (
        f"{model}, a local model served at {server}, not Claude,"
        if server
        else (f"{model} at effort {effort},")
    )
    lines = [
        "# The agent's 40-question test",
        "",
        f"{who} run {datetime.now(PAKISTAN_TIME):%Y-%m-%d %H:%M} "
        "Pakistan time (`uv run regridiq agent eval`).",
        "",
        f"- Right tool: {report.right_tool} of {report.total} (target {RIGHT_TOOL_TARGET} or more)",
        f"- Answers with invented numbers: {report.with_invented_numbers} (target 0)",
        f"- Result: {'passed' if report.passed else 'not passed'}",
        f"- Tokens: {tokens_in:,} in, {tokens_out:,} out",
        "",
        "## Questions that did not pass",
        "",
        *([f"- {failure}" for failure in report.failures] or ["None."]),
        "",
        "## Every question",
        "",
        "| Question | Language | Wanted | Called | Right tool | Invented numbers |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for s in report.scored:
        called = ", ".join(s.reply.tools_called) if s.reply else "(failed)"
        lines.append(
            f"| {s.question.id} | {s.question.lang} | "
            f"{' or '.join(s.question.expect_tools) or 'no tool'} | {called or 'no tool'} | "
            f"{'yes' if s.right_tool else 'no'} | "
            f"{', '.join(f'{n:g}' for n in s.invented) or 'none'} |"
        )
    lines += ["", "## Every answer", ""]
    for s in report.scored:
        lines += [
            f"### {s.question.id}",
            "",
            f"**Question:** {s.question.question}",
            "",
            s.reply.text if s.reply else "(The call to Claude failed.)",
            "",
        ]
    return "\n".join(lines)


def _tool_problem(question: Question, reply: AgentReply) -> str:
    """What was wrong with the tools the reply called, or "" if nothing."""
    called = ", ".join(reply.tools_called) or "no tool"
    if not question.expect_tools:
        return f"wanted no tool, called {called}" if reply.tools_called else ""
    calls = [
        arguments
        for name, arguments in zip(reply.tools_called, reply.tool_inputs, strict=True)
        if name in question.expect_tools
    ]
    if not calls:
        return f"wanted {' or '.join(question.expect_tools)}, called {called}"
    mismatches = [_mismatches(question.expect_args, arguments) for arguments in calls]
    if any(not wrong for wrong in mismatches):
        return ""
    return "wrong " + ", ".join(mismatches[-1])


def _mismatches(expected: dict[str, Any], called: dict[str, Any]) -> list[str]:
    feeders = tuple(range(1, get_config().network.feeders.count + 1))
    wrong = []
    for key, want in expected.items():
        got = called.get(key)
        if key == "feeders":
            same = isinstance(got, list) and set(got or feeders) == set(want or feeders)
        elif isinstance(want, int | float) and not isinstance(want, bool):
            same = isinstance(got, int | float) and abs(got - want) <= 1e-6
        else:
            same = got == want
        if not same:
            wrong.append(f"{key} {got!r} (wanted {want!r})")
    return wrong
