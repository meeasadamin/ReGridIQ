"""The agent's four tools: predict surge, make plan, compare plans, explain step.

The schemas below are what Claude sees. Every tool runs ReGridIQ's own code through
services.py, so the agent quotes the same numbers the app shows. Every property is
required and no others are allowed, so a call is either complete or rejected.
"""

from __future__ import annotations

from typing import Any

from regridiq.steps import NotBuiltYet

_SITUATION: dict[str, Any] = {
    "outage_hours": {
        "type": "number",
        "description": "How long the feeders were off, in hours.",
    },
    "ambient_c": {
        "type": "number",
        "description": "Air temperature now, in °C.",
    },
    "hour_of_day": {
        "type": "integer",
        "description": "Hour when supply returns, 0-23, Pakistan time.",
    },
    "feeders": {
        "type": "array",
        "items": {"type": "integer"},
        "description": "Feeder numbers that were shed. An empty list means all feeders.",
    },
}


def _schema(**extra: dict[str, Any]) -> dict[str, Any]:
    properties = {**_SITUATION, **extra}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "predict_surge",
        "description": (
            "Predict how much more than normal each feeder will draw when switched back on "
            "after an outage, with and without the safety margin."
        ),
        "input_schema": _schema(),
        "strict": True,
    },
    {
        "name": "make_plan",
        "description": (
            "Make a restoration plan: the order and the minute to switch on each feeder, the "
            "reason for each step, the average customer wait and the predicted transformer peaks."
        ),
        "input_schema": _schema(
            pinned_first={
                "type": "array",
                "items": {"type": "integer"},
                "description": "Feeders that must go first, such as a hospital; empty if none.",
            },
            method={
                "type": "string",
                "enum": ["planner", "all_at_once", "fixed_delay", "lookup_table"],
                "description": "Which method makes the plan. Use planner unless asked otherwise.",
            },
        ),
        "strict": True,
    },
    {
        "name": "compare_plans",
        "description": (
            "Compare all four methods (all at once, one fixed delay, lookup table, planner) "
            "for one situation: average customer wait and predicted transformer peaks."
        ),
        "input_schema": _schema(),
        "strict": True,
    },
    {
        "name": "explain_step",
        "description": (
            "The numbers behind one step of the planner's plan: how long it waited, which "
            "limit held it back, and how close it brings the transformer to each limit."
        ),
        "input_schema": _schema(
            step={"type": "integer", "description": "Step number in the plan, starting at 1."},
        ),
        "strict": True,
    },
]

TOOL_NAMES: tuple[str, ...] = tuple(tool["name"] for tool in TOOLS)


def run_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run one tool through services.py and return a JSON-ready result.

    Raise ValueError for bad arguments; the graph turns it into an is_error tool result.
    """
    raise NotBuiltYet(6, "running the agent's tools")
