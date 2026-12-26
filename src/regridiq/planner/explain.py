"""Plain-English reasons for each step, built from the plan's own numbers (build step 5).

No language model here: these sentences fill the app's plan table and are the fallback when
the agent is off. The agent (step 6) rewrites them in English or Urdu, but every number it
uses comes from StepReason.
"""

from __future__ import annotations

from regridiq.domain import Plan, PlanStep, Station
from regridiq.steps import NotBuiltYet


def describe_step(step: PlanStep, station: Station) -> str:
    """One sentence, e.g. "Feeder 3 at minute 12: waited 5 min for the hot spot to cool;
    predicted peak 114 °C, 6 °C under the limit."
    """
    raise NotBuiltYet(5, "the explanation of a step")


def describe_plan(plan: Plan, station: Station) -> list[str]:
    """One sentence per step, plus a first line when no safe plan was found."""
    raise NotBuiltYet(5, "the explanation of a plan")
