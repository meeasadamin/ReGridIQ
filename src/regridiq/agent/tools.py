"""The agent's four tools: predict surge, make plan, compare plans, explain step.

The schemas below are what Claude sees. Every tool runs ReGridIQ's own code through
services.py, so the agent quotes the same numbers the app shows. Every property is
required and no others are allowed, so a call is either complete or rejected.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pandas as pd

from regridiq import services
from regridiq.domain import METHODS, Plan, PlanStep, Situation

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


def read_arguments(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """The arguments with numbers sent as text read as numbers: "6" as 6, "[2, 5]" as [2, 5].

    Small local models write them that way; Claude's strict tool calls never do. Only text
    that is plainly a number is changed, so run_tool still refuses "six" or "8 pm".
    """
    schema = next((tool["input_schema"] for tool in TOOLS if tool["name"] == name), None)
    if schema is None:
        return arguments
    kinds = {key: prop["type"] for key, prop in schema["properties"].items()}
    return {key: _read_text(value, kinds.get(key, "")) for key, value in arguments.items()}


def _read_text(value: Any, kind: str) -> Any:
    """value as the kind of thing the schema asks for, or unchanged if it isn't plainly one."""
    if kind == "array":
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                return value
            return _read_text(parsed, kind) if isinstance(parsed, list) else value
        items = [_read_text(item, "integer") for item in value] if isinstance(value, list) else []
        return items if items and all(isinstance(item, int) for item in items) else value
    if kind not in ("number", "integer") or not isinstance(value, str):
        return value
    try:
        number = int(value) if kind == "integer" else float(value)
    except ValueError:
        return value
    return number if math.isfinite(number) else value


def run_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run one tool through services.py and return a JSON-ready result.

    Every result repeats the situation and the limits, so the answer can quote them, and
    rounds its numbers the way the app shows them. Raise ValueError for bad arguments; the
    graph turns it into an is_error tool result.
    """
    runner = _RUNNERS.get(name)
    if runner is None:
        raise ValueError(f"No tool {name!r}: the tools are {', '.join(TOOL_NAMES)}")
    return runner(arguments)


def _predict_surge(arguments: dict[str, Any]) -> dict[str, Any]:
    situation = _situation(arguments)
    forecasts = sorted(services.predict_surge(situation), key=lambda f: f.feeder_id)
    return {
        **_context(situation),
        "about": (
            "peak is the feeder's highest load after switch-on divided by its normal load, and "
            "extra_percent the same as a percentage over normal; peak_with_margin adds the "
            "safety margin and is what the planner plans for."
        ),
        "safety_margin": services.tuned().safety_margin,
        "feeders": [
            {
                "feeder": forecast.feeder_id,
                "peak": round(forecast.peak, 2),
                "peak_with_margin": round(forecast.peak_with_margin, 2),
                "extra_percent": round(100 * (round(forecast.peak, 2) - 1)),
                "hold_min": _minutes(forecast.hold_min),
                "fade_min": _minutes(forecast.fade_min),
            }
            for forecast in forecasts
        ],
    }


def _make_plan(arguments: dict[str, Any]) -> dict[str, Any]:
    method = _get(arguments, "method")
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}, not {method!r}")
    situation = _situation(arguments, pinned_first=_integers(arguments, "pinned_first"))
    plan = services.make_plan(situation, method)
    [course] = services.predicted_courses([plan])
    return {
        **_context(situation),
        **_outcome(plan, course),
        "steps": [_step(plan, step) for step in plan.steps],
        "note": plan.note,
    }


def _compare_plans(arguments: dict[str, Any]) -> dict[str, Any]:
    situation = _situation(arguments)
    plans = services.compare_plans(situation)
    courses = services.predicted_courses(plans)  # one shared end, as on the Compare page
    rows = [_outcome(plan, course) for plan, course in zip(plans, courses, strict=True)]
    planner = next(row for row in rows if row["method"] == "planner")
    for row in rows:  # from the rounded numbers, so they agree with what the agent quotes
        row |= {
            "wait_minus_planner_min": _difference(row, planner, "mean_customer_wait_min", 1),
            "hot_spot_minus_planner_c": _difference(row, planner, "predicted_peak_hot_spot_c", 1),
            "load_minus_planner_pu": _difference(row, planner, "predicted_peak_load_pu", 2),
        }
    return {**_context(situation), "plans": rows}


def _explain_step(arguments: dict[str, Any]) -> dict[str, Any]:
    order = _integer(arguments, "step")
    situation = _situation(arguments)
    plan = services.make_plan(situation)
    step = next((s for s in plan.steps if s.order == order), None)
    if step is None:
        raise ValueError(f"The plan has no step {order}: its steps are 1 to {len(plan.steps)}")
    result = {**_context(situation), **_step(plan, step)}
    if step.reason is not None:
        reason = step.reason
        result |= {
            "waited_min": _minutes(reason.waited_min),
            "held_back_by": reason.held_back_by,
            "predicted_peak_hot_spot_c": round(reason.predicted_peak_hot_spot_c, 1),
            "predicted_peak_load_pu": round(reason.predicted_peak_load_pu, 2),
            "hot_spot_headroom_c": round(reason.hot_spot_headroom_c, 1),
            "load_headroom_pu": round(reason.load_headroom_pu, 2),
        }
    return result


_RUNNERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "predict_surge": _predict_surge,
    "make_plan": _make_plan,
    "compare_plans": _compare_plans,
    "explain_step": _explain_step,
}


def _context(situation: Situation) -> dict[str, Any]:
    """The situation as the tool understood it, and the limits every plan keeps to."""
    limits = services.get_station().limits
    return {
        "situation": {
            "outage_hours": situation.outage_min / 60,
            "ambient_c": situation.ambient_c,
            "hour_of_day": situation.restore_at.hour,
            "feeders": list(situation.shed_feeders),
            "pinned_first": list(situation.pinned_first),
            "supply_back_at": clock_time(situation, 0),
        },
        "limits": {"hot_spot_c": limits.hot_spot_c, "load_pu": limits.load_pu},
    }


def _outcome(plan: Plan, course: pd.DataFrame) -> dict[str, Any]:
    """What a plan costs customers and what it does to the shared transformer."""
    limits = services.get_station().limits
    hot_spot = float(course["hot_spot_c"].max())
    load = float(course["load_pu"].max())
    wait = plan.mean_customer_wait_min
    return {
        "method": plan.method,
        "mean_customer_wait_min": None if wait is None else round(wait, 1),
        "last_switch_min": _minutes(max((s.switch_at_min for s in plan.steps), default=0.0)),
        "predicted_peak_hot_spot_c": round(hot_spot, 1),
        "predicted_peak_load_pu": round(load, 2),
        "within_limits": (
            hot_spot <= limits.hot_spot_c + 1e-6
            and load <= limits.load_pu + 1e-6
            and not plan.left_off
        ),
    } | ({"feeders_left_off": list(plan.left_off)} if plan.left_off else {})


def _step(plan: Plan, step: PlanStep) -> dict[str, Any]:
    return {
        "step": step.order,
        "feeder": step.feeder_id,
        "switch_at_min": _minutes(step.switch_at_min),
        "switch_at_clock": clock_time(plan.situation, step.switch_at_min),
        "why": services.explain_step(plan, step.order),
        "local_transformers_to_check": list(step.local_transformers_to_check),
    }


def clock_time(situation: Situation, minute: float) -> str:
    """Minutes after supply returns as Pakistan time both ways: "21:52 (9:52 pm)"."""
    at = situation.restore_at + timedelta(minutes=minute)
    minutes = f":{at.minute:02d}" if at.minute else ""
    text = f"{at:%H:%M} ({at.hour % 12 or 12}{minutes} {'am' if at.hour < 12 else 'pm'})"
    return f"{text}, next day" if at.date() > situation.restore_at.date() else text


def _difference(
    row: dict[str, Any], planner: dict[str, Any], key: str, digits: int
) -> float | None:
    if row[key] is None or planner[key] is None:  # no average wait: a feeder is left off
        return None
    return round(row[key] - planner[key], digits) + 0.0  # + 0.0 turns -0.0 into 0.0


def _situation(arguments: dict[str, Any], *, pinned_first: list[int] | None = None) -> Situation:
    outage_hours = _number(arguments, "outage_hours")
    if outage_hours <= 0:
        raise ValueError(f"outage_hours must be more than 0, not {outage_hours:g}")
    return services.make_situation(
        outage_hours,
        _number(arguments, "ambient_c"),
        _integer(arguments, "hour_of_day"),
        _integers(arguments, "feeders"),
        pinned_first or (),
    )


def _get(arguments: dict[str, Any], key: str) -> Any:
    if key not in arguments:
        raise ValueError(f"Missing argument {key}")
    return arguments[key]


def _number(arguments: dict[str, Any], key: str) -> float:
    value = _get(arguments, key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{key} must be a number, not {value!r}")
    return float(value)


def _integer(arguments: dict[str, Any], key: str) -> int:
    value = _get(arguments, key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be a whole number, not {value!r}")
    return value


def _integers(arguments: dict[str, Any], key: str) -> list[int]:
    value = _get(arguments, key)
    if not isinstance(value, list) or any(
        isinstance(item, bool) or not isinstance(item, int) for item in value
    ):
        raise ValueError(f"{key} must be a list of feeder numbers, not {value!r}")
    return value


def _minutes(value: float) -> float | int:
    """Whole minutes as ints (112, not 112.0), anything else to one decimal."""
    return int(value) if float(value).is_integer() else round(value, 1)
