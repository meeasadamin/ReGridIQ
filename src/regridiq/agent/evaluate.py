"""The agent's test: 40 questions with known answers (build step 6).

Target from the plan: the right tool in 36 or more, and no invented numbers. The "known
answer" to a question is what its tool returns for those arguments, so the check is that the
agent called the right tool, with the right situation, and quoted it faithfully.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field

from regridiq.agent.graph import AgentReply
from regridiq.domain import Record
from regridiq.steps import NotBuiltYet

RIGHT_TOOL_TARGET = 36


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
class EvalReport:
    total: int
    right_tool: int
    with_invented_numbers: int
    failures: tuple[str, ...]  # one line per failed question, for the report

    @property
    def passed(self) -> bool:
        return self.right_tool >= RIGHT_TOOL_TARGET and self.with_invented_numbers == 0


def run_eval(
    questions: Sequence[Question], ask: Callable[[str], AgentReply] | None = None
) -> EvalReport:
    """Ask every question and score the replies. ask defaults to agent.graph.ask."""
    raise NotBuiltYet(6, "running the agent's 40-question test")
