"""The planner: switch on the next feeder as soon as both limits stay safe (build step 3).

At each decision minute, try switching on the next feeder in the order. Simulate the shared
transformer horizon_min ahead with every feeder switched so far drawing its predicted surge
plus the safety margin. If the hot spot stays at or under its limit and the load at or
under its limit, switch now; otherwise wait decision_step_min and try again.

If a feeder is still not safe after max_wait_min, stop and return the plan so far with
safe_plan_found=False: the engineer must decide (for example at 45 °C, when even the normal
load can push the hot spot past 120 °C).

Each step records its reason (StepReason): how long it waited, which limit held it back,
and the predicted peaks with the margin left. The explanations are built from those numbers.
"""

from __future__ import annotations

from collections.abc import Sequence

from regridiq.config import PlannerSettings
from regridiq.domain import Plan, Situation, Station, SurgeForecast
from regridiq.physics.thermal import ThermalState
from regridiq.steps import NotBuiltYet


def plan_restoration(
    situation: Situation,
    station: Station,
    forecasts: Sequence[SurgeForecast],
    settings: PlannerSettings,
    *,
    start: ThermalState | None = None,
) -> Plan:
    """The restoration plan for one situation.

    start: the transformer's state when supply can come back; None means
    network.station.state_at_restore with the warm-up from configs/simulation.yaml.
    """
    raise NotBuiltYet(3, "the restoration planner")
