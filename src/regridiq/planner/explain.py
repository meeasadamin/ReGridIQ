"""Plain-English reasons for each step, built from the plan's own numbers (build step 5).

No language model here: these sentences fill the app's plan table and are the fallback when
the agent is off. The agent (step 6) rewrites them in English or Urdu, but every number it
uses comes from StepReason.
"""

from __future__ import annotations

from regridiq.domain import Plan, PlanStep, Station

HELD_BACK_BY = {"hot_spot": "the hot spot to cool", "load": "the load to come down"}


def describe_step(step: PlanStep, station: Station) -> str:
    """One sentence, e.g. "Feeder 3 at minute 12: waited 5 min for the hot spot to cool;
    predicted peak 114 °C, 6 °C under the limit."
    """
    customers = {feeder.id: feeder.customers for feeder in station.feeders}
    who = f"Feeder {step.feeder_id}"
    if step.feeder_id in customers:
        who += f" ({customers[step.feeder_id]:,} customers)"
    text = f"{who} at minute {step.switch_at_min:g}"
    reason = step.reason
    if reason is None:  # the simpler methods follow a timetable and give no numbers
        return text + "."
    if reason.held_back_by == "nothing":  # the planner only waits when a limit holds it back
        why = "safe straight away"
    else:
        why = f"waited {reason.waited_min:g} min for {HELD_BACK_BY[reason.held_back_by]}"
    headroom = (
        f"{reason.hot_spot_headroom_c:.0f} °C under the limit"
        if round(reason.hot_spot_headroom_c) > 0
        else "at the limit"
    )
    text += (
        f": {why}; predicted peak {reason.predicted_peak_hot_spot_c:.0f} °C, {headroom}, "
        f"and {reason.predicted_peak_load_pu:.2f} times rated load."
    )
    if step.local_transformers_to_check:
        text += f" Check local transformers {', '.join(step.local_transformers_to_check)}."
    return text


def describe_plan(plan: Plan, station: Station) -> list[str]:
    """One sentence per step, plus a first line when no safe plan was found."""
    lines = [describe_step(step, station) for step in plan.steps]
    if not plan.safe_plan_found:
        lines.insert(0, f"No safe plan: {plan.note or 'no timing keeps within both limits.'}")
    return lines
