"""The app's charts, drawn with Altair (build step 5).

Colours follow a validated colour-blind-safe palette: the first two categorical slots, with
their own steps for dark mode. Each plan keeps its colour on every chart. A limit is a
dashed line in the secondary text colour, never a series colour, named at its end. Each
plan's highest value is left to the page to state: a label at the peak lands on the limit
line whenever the peak is near it, which is just when it matters.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

import altair as alt
import pandas as pd

from regridiq.domain import Plan, Station

Theme = Literal["light", "dark"]

SERIES_COLOURS: dict[Theme, tuple[str, ...]] = {
    "light": ("#257de0", "#f47230"),  # blue, orange
    "dark": ("#338ced", "#e76624"),
}
SECONDARY_TEXT: dict[Theme, str] = {"light": "#666666", "dark": "#9c9c9c"}
GRIDLINE: dict[Theme, str] = {"light": "#e7e7e7", "dark": "#303030"}
PRIMARY_TEXT: dict[Theme, str] = {"light": "#191919", "dark": "#efefef"}
BASELINE: dict[Theme, str] = {"light": "#c2c2c2", "dark": "#474747"}
SURFACE: dict[Theme, str] = {"light": "#ffffff", "dark": "#0f131a"}  # the app's backgrounds
# The methods a chart does not pick out: grey, still 3:1 against the surface.
MUTED_BAR: dict[Theme, str] = {"light": "#8f949c", "dark": "#646a73"}
# Switch-on time, early to late: one blue ramp, its first step still clear of the surface.
SWITCH_TIME_RAMP: dict[Theme, tuple[str, str]] = {
    "light": ("#84b9f3", "#0e3d7e"),
    "dark": ("#1757ac", "#cce3fd"),
}
# How a caption says "later" on that ramp: it darkens on a light page and lightens on a dark one.
LATER_SHADE: dict[Theme, str] = {"light": "darker", "dark": "lighter"}
DIAGRAM_ROWS = {"name": -1.0, "customers": -1.35, "when": -1.7, "check": -2.05}
DIAGRAM_TOP = 2.4  # room above the transformer for its name
DIAGRAM_PIXELS_PER_UNIT = 77  # so the diagram grows or shrinks with its rows, never squashes
DIAGRAM_ROW_LABELS = {
    "name": "Feeder",
    "customers": "Customers",
    "when": "Switch on at",
    "check": "Locals to check",
}
ICONS = "app/static/icons"  # the 3D icons, at the address Streamlit serves them from


def course_chart(
    courses: Mapping[str, pd.DataFrame],
    column: str,
    *,
    limit: float,
    limit_label: str,
    title: str,
    value_format: str = ".2f",
    zero: bool = True,
    theme: Theme = "light",
) -> alt.LayerChart:
    """One measure (a column of planner.course.predicted_course) for each plan over time.

    courses: the plan's name (as the legend shows it) to its course; at most two plans.
    Hovering shows every plan's value at that minute.
    """
    names = list(courses)
    colours = SERIES_COLOURS[theme]
    if len(names) > len(colours):
        raise ValueError(f"At most {len(colours)} plans on one chart, not {len(names)}")
    data = pd.concat(
        [course.assign(plan=name, hours=course["minute"] / 60) for name, course in courses.items()],
        ignore_index=True,
    )
    secondary = SECONDARY_TEXT[theme]
    hours = alt.X(
        "hours:Q",
        title="Hours after supply can come back",
        axis=alt.Axis(format="~g", tickMinStep=1),
    )
    value = alt.Y(f"{column}:Q", title=title, scale=alt.Scale(zero=zero))
    colour = alt.Color(
        "plan:N",
        scale=alt.Scale(domain=names, range=list(colours[: len(names)])),
        legend=alt.Legend(title=None, orient="top"),
    )
    base = alt.Chart(data)
    lines = base.mark_line(strokeWidth=2).encode(hours, value, colour)

    # Hover: a crosshair at the nearest minute, a dot on each line, and every plan's value.
    nearest = alt.selection_point(
        fields=["minute"], nearest=True, on="pointerover", clear="pointerout", empty=False
    )
    crosshair = (
        base.transform_pivot("plan", value=column, groupby=["minute", "hours"])
        .mark_rule(color=GRIDLINE[theme], strokeWidth=1.5)
        .encode(
            x="hours:Q",
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=[alt.Tooltip("minute:Q", title="Minute")]
            + [alt.Tooltip(f"{name}:Q", format=value_format) for name in names],
        )
        .add_params(nearest)
    )
    dots = base.mark_point(filled=True, size=80, stroke=SURFACE[theme], strokeWidth=2).encode(
        hours, value, colour, opacity=alt.condition(nearest, alt.value(1), alt.value(0))
    )

    limit_frame = pd.DataFrame(
        {"limit": [limit], "label": [limit_label], "hours": [data["hours"].max()]}
    )
    limit_line = (
        alt.Chart(limit_frame)
        .mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color=secondary)
        .encode(y="limit:Q")
    )
    limit_name = (
        alt.Chart(limit_frame)
        .mark_text(align="right", baseline="bottom", dy=-4, color=secondary)
        .encode(x="hours:Q", y="limit:Q", text="label:N")
    )
    return alt.LayerChart(layer=[limit_line, limit_name, lines, crosshair, dots], height=260)


def surge_chart(curve: pd.DataFrame, *, theme: Theme = "light") -> alt.LayerChart:
    """The measured surge (services.surge_curve): one line per outage length.

    Outage length is an order, not a set of names, so the lines go from light blue (short)
    to dark blue (long) on the switch-time ramp, and the legend lists them shortest first.
    Hovering shows every line's value at that minute.
    """
    lengths = sorted(curve["outage_bucket"].unique(), key=_first_number)
    secondary = SECONDARY_TEXT[theme]
    minute = alt.X("minute:Q", title="Minutes after supply came back")
    ratio = alt.Y("ratio:Q", title="Load ÷ normal load")
    colour = alt.Color(
        "outage_bucket:N",
        title="Outage length",
        scale=alt.Scale(domain=lengths, range=_ramp(*SWITCH_TIME_RAMP[theme], len(lengths))),
        legend=alt.Legend(orient="top"),
    )
    base = alt.Chart(curve)
    lines = base.mark_line(strokeWidth=2).encode(minute, ratio, colour)

    nearest = alt.selection_point(
        fields=["minute"], nearest=True, on="pointerover", clear="pointerout", empty=False
    )
    crosshair = (
        base.transform_pivot("outage_bucket", value="ratio", groupby=["minute"])
        .mark_rule(color=GRIDLINE[theme], strokeWidth=1.5)
        .encode(
            x="minute:Q",
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=[alt.Tooltip("minute:Q", title="Minute")]
            + [alt.Tooltip(f"{length}:Q", format=".2f") for length in lengths],
        )
        .add_params(nearest)
    )
    dots = base.mark_point(filled=True, size=80, stroke=SURFACE[theme], strokeWidth=2).encode(
        minute, ratio, colour, opacity=alt.condition(nearest, alt.value(1), alt.value(0))
    )

    normal = pd.DataFrame({"ratio": [1.0], "label": ["normal"], "minute": [curve["minute"].max()]})
    normal_line = (
        alt.Chart(normal)
        .mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color=secondary)
        .encode(y="ratio:Q")
    )
    normal_name = (
        alt.Chart(normal)
        .mark_text(align="right", baseline="top", dy=4, color=secondary)
        .encode(x="minute:Q", y="ratio:Q", text="label:N")
    )
    # The whole chart, legend and axis titles included, when Streamlit stretches it to fit.
    return alt.LayerChart(layer=[normal_line, normal_name, lines, crosshair, dots], height=420)


def _first_number(label: str) -> int:
    """30 for "30-75 min": the shortest outage in the bucket."""
    return int(label.split("-")[0])


def _ramp(start: str, end: str, steps: int) -> list[str]:
    """steps colours from start to end, evenly in between (both ends included)."""
    a, b = (tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5)) for colour in (start, end))
    share = [i / (steps - 1) for i in range(steps)] if steps > 1 else [0.0]
    return [
        "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b, strict=True))
        for t in share
    ]


def method_bars(
    frame: pd.DataFrame,
    column: str,
    *,
    value_format: str,
    highlight: str,
    theme: Theme = "light",
) -> alt.LayerChart:
    """One bar per method (frame["method"], kept in the order given), the highlight method in
    the planner's series colour and the rest in grey, each value written at its bar's end.

    The values are written out, so the bars need no axis: two of these side by side, one per
    measure, show which method keeps both low.
    """
    order = frame["method"].tolist()
    ink, size = PRIMARY_TEXT[theme], 13  # the names read like the values beside them
    method = alt.Y(
        "method:N",
        sort=order,
        title=None,
        axis=alt.Axis(
            domain=False,
            ticks=False,
            labelPadding=8,
            labelLimit=260,
            labelColor=ink,
            labelFontSize=size,
        ),
    )
    # Room past the longest bar for its value.
    value = alt.X(
        f"{column}:Q",
        axis=None,
        scale=alt.Scale(domain=[0, float(frame[column].max()) * 1.3 or 1.0]),
    )
    colour = alt.condition(
        alt.datum.method == highlight,
        alt.value(SERIES_COLOURS[theme][0]),
        alt.value(MUTED_BAR[theme]),
    )
    tooltip = [
        alt.Tooltip("method:N", title="Method"),
        alt.Tooltip(f"{column}:Q", title="Value", format=value_format),
    ]
    base = alt.Chart(frame)
    bars = base.mark_bar(cornerRadiusEnd=4, height={"band": 0.62}).encode(
        value, method, color=colour, tooltip=tooltip
    )
    values = base.mark_text(align="left", dx=6, color=ink, fontSize=size).encode(
        value, method, text=alt.Text(f"{column}:Q", format=value_format)
    )
    return alt.LayerChart(layer=[bars, values], height=44 * len(order)).configure_view(stroke=None)


def diagram_rows(station: Station, plan: Plan) -> pd.DataFrame:
    """One row per feeder of the station: what the station diagram writes under it.

    status is "switched on" (at switch_at_min), "stayed on" (not shed) or "left" (shed, but
    the plan stopped before it: the engineer decides).
    """
    step_for = {step.feeder_id: step for step in plan.steps}
    rows = []
    for position, feeder in enumerate(station.feeders, start=1):
        step = step_for.get(feeder.id)
        if step is not None:
            status, when = "switched on", plan.situation.clock(step.switch_at_min)
        elif feeder.id in plan.situation.shed_feeders:
            status, when = "left", "engineer decides"
        else:
            status, when = "stayed on", "stayed on"
        pinned = feeder.id in plan.situation.pinned_first
        to_check = step.local_transformers_to_check if step is not None else ()
        rows.append(
            {
                "feeder_id": feeder.id,
                "x": position,
                "name": f"F{feeder.id}",
                "customers": f"{feeder.customers:,}",
                "status": status,
                "switch_at_min": step.switch_at_min if step is not None else None,
                "when": when,
                "check": str(len(to_check)) if to_check else "",
                "check_ids": ", ".join(to_check),
                "picture": f"{ICONS}/{'hospital' if pinned else 'houses'}.png",
            }
        )
    return pd.DataFrame(rows)


def station_diagram(station: Station, plan: Plan, *, theme: Theme = "light") -> alt.LayerChart:
    """A one-line diagram of the station: the grid transformer, its 11 kV busbar and a
    breaker on each feeder, coloured by when the plan switches it on.

    A schematic, not a map: the simulated station has no feeder locations.
    """
    rows = diagram_rows(station, plan)
    count = len(rows)
    ink, secondary, baseline = PRIMARY_TEXT[theme], SECONDARY_TEXT[theme], BASELINE[theme]
    # The "Locals to check" row only when some feeder has one: an empty row reads as missing.
    shown = [field for field in DIAGRAM_ROWS if field != "check" or rows["check"].ne("").any()]
    bottom = min(DIAGRAM_ROWS[field] for field in shown) - 0.25  # just below the last row
    x_scale = alt.Scale(domain=[-1.2, count + 0.6], nice=False)
    y_scale = alt.Scale(domain=[bottom, DIAGRAM_TOP], nice=False)

    def x(field: str = "x") -> alt.X:
        return alt.X(f"{field}:Q", scale=x_scale, axis=None)

    def y(field: str) -> alt.Y:
        return alt.Y(f"{field}:Q", scale=y_scale, axis=None)

    middle = (count + 1) / 2
    top = pd.DataFrame(
        {
            "x": [middle],
            "y": [1.75],
            "bus": [1.0],
            "label": [f"{station.transformer.name}, {station.transformer.rated_kva / 1000:g} MVA"],
        }
    )
    bus = pd.DataFrame({"x": [0.6], "x2": [count + 0.4], "y": [1.0], "label": ["11 kV busbar"]})
    lines = rows.assign(top=1.0, bottom=-0.25)

    transformer_drop = (
        alt.Chart(top).mark_rule(color=ink, strokeWidth=2).encode(x(), y("y"), y2="bus:Q")
    )
    transformer = (
        alt.Chart(top.assign(picture=f"{ICONS}/bolt.png"))
        .mark_image(width=46, height=46)
        .encode(x(), y("y"), url="picture:N")
    )
    homes = (
        alt.Chart(rows.assign(y=-0.5))
        .mark_image(width=44, height=44)
        .encode(x(), y("y"), url="picture:N")
    )
    transformer_name = (
        alt.Chart(top)
        .mark_text(baseline="bottom", dy=-24, color=ink, fontWeight="bold", fontSize=14)
        .encode(x(), y("y"), text="label:N")
    )
    busbar = alt.Chart(bus).mark_rule(color=ink, strokeWidth=6).encode(x(), x2="x2:Q", y=y("y"))
    busbar_name = (
        alt.Chart(bus)
        .mark_text(align="right", dx=-8, color=secondary, fontSize=13)
        .encode(x(), y("y"), text="label:N")
    )
    feeder_lines = (
        alt.Chart(lines)
        .mark_rule(color=baseline, strokeWidth=2)
        .encode(x(), y("top"), y2="bottom:Q")
    )

    tooltip = [
        alt.Tooltip("name:N", title="Feeder"),
        alt.Tooltip("customers:N", title="Customers"),
        alt.Tooltip("when:N", title="Switch on at"),
        alt.Tooltip("check_ids:N", title="Local transformers to check"),
    ]
    breaker = alt.Chart(lines.assign(y=0.35)).mark_square(size=420, opacity=1)
    latest = max(float(rows["switch_at_min"].max(skipna=True) or 0.0), 1.0)
    switched = breaker.transform_filter(alt.datum.status == "switched on").encode(
        x(),
        y("y"),
        color=alt.Color(
            "switch_at_min:Q",
            scale=alt.Scale(domain=[0, latest], range=list(SWITCH_TIME_RAMP[theme])),
            legend=None,
        ),
        tooltip=tooltip,
    )
    stayed = (
        breaker.transform_filter(alt.datum.status == "stayed on")
        .mark_square(size=420, opacity=1, color=baseline)
        .encode(x(), y("y"), tooltip=tooltip)
    )
    left = (
        breaker.transform_filter(alt.datum.status == "left")
        .mark_square(
            size=420,
            opacity=1,
            fill=SURFACE[theme],
            stroke=secondary,
            strokeDash=[3, 2],
            strokeWidth=1.5,
        )
        .encode(x(), y("y"), tooltip=tooltip)
    )

    labels = []
    for field in shown:
        bold = field == "name"
        labels.append(
            alt.Chart(rows.assign(y=DIAGRAM_ROWS[field]))
            .mark_text(
                color=ink if bold else secondary,
                fontWeight="bold" if bold else "normal",
                fontSize=14 if bold else 13,
            )
            .encode(x(), y("y"), text=f"{field}:N")
        )
    row_labels = (
        alt.Chart(
            pd.DataFrame(
                {
                    "x": [0.45] * len(shown),
                    "y": [DIAGRAM_ROWS[field] for field in shown],
                    "label": [DIAGRAM_ROW_LABELS[field] for field in shown],
                }
            )
        )
        .mark_text(align="right", color=secondary, fontSize=13)
        .encode(x(), y("y"), text="label:N")
    )

    return alt.LayerChart(
        layer=[
            transformer_drop,
            transformer,
            transformer_name,
            busbar,
            busbar_name,
            feeder_lines,
            switched,
            stayed,
            left,
            homes,
            *labels,
            row_labels,
        ],
        height=round(DIAGRAM_PIXELS_PER_UNIT * (DIAGRAM_TOP - bottom)),
    ).configure_view(stroke=None)
