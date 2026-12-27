"""Measure the real surge after outages on the Lahore homes (build step 1).

The surge is the load after supply comes back, divided by the load the same home would
normally draw at that time of day. One home is noisy, so the curve uses a ratio of sums:
the total load after restoration over the total normal load, across all the outages in a
bucket. That is what a feeder full of homes would see.

Normal load is the home's average at the same time on nearby days, not its median: a
feeder draws the sum of its homes' averages, and household load is skewed, so a median
sits below the average. (At times with no outage, load over a median reads 1.09; over the
average, 0.97: docs/DATA.md.) It leaves out the two hours after each of the home's gaps.
Load shedding comes at the same hours day after day, so "the same time on nearby days" is
often just after another outage too; counting those surges as normal would hide the surge
we are measuring.

Step 1's checkpoint reads the plan's surge shape fitted to this curve after long outages
(fit_shape): about 1.5 times or more: model normal stations; less: model busier stations
(75-88% loaded). The fitted peak was 1.44, so busy (docs/DATA.md).
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import matplotlib
import numpy as np
import numpy.typing as npt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator

from regridiq.data.precon import HOT_MONTHS
from regridiq.data.runs import true_runs
from regridiq.data.weather import temperature_at
from regridiq.surge.shape import surge_multiplier

FloatArray = npt.NDArray[np.float64]

DAY_MIN = 24 * 60
# Outage lengths in minutes. An hour of load shedding lasts 59 to 64 minutes in the data,
# so the first bucket, 30-75, holds it whole instead of splitting it at exactly 60.
OUTAGE_BUCKETS_MIN = (30, 75, 120, 240, 720)
EVENT_COLUMNS = ("house", "outage_start", "outage_min", "minute", "load_kw", "normal_kw")
CURVE_COLUMNS = ("outage_bucket", "minute", "ratio", "outages")
SETTLE_MIN = 120  # after a gap a home may still be surging this long: not "normal" load
BEFORE_MIN = 60  # the chart shows this much load before each outage


def bucket_labels(buckets_min: tuple[int, ...] = OUTAGE_BUCKETS_MIN) -> list[str]:
    """The name of each outage-length bucket, such as "30-75 min"."""
    return [f"{low}-{high} min" for low, high in pairwise(buckets_min)]


def surge_after_outages(
    houses: pd.DataFrame,
    outages: pd.DataFrame,
    *,
    window_min: int = 120,
    baseline_days: int = 7,
) -> pd.DataFrame:
    """Load and normal load, minute by minute, after each outage.

    houses has one row per minute, as load_all makes it. Normal load is the same home's
    average load at the same minute of the day over the baseline_days before and after. It
    leaves out minutes with no reading, and the SETTLE_MIN minutes after any gap in that
    home's readings, when the home may still be surging. One row per outage and minute after
    restoration (minute 0 is the first minute back), with the columns in EVENT_COLUMNS.
    """
    return _around_outages(
        houses, outages, anchor="end", first_minute=0, length=window_min, days=baseline_days
    )


def _around_outages(
    houses: pd.DataFrame,
    outages: pd.DataFrame,
    *,
    anchor: str,
    first_minute: int,
    length: int,
    days: int,
) -> pd.DataFrame:
    """Load and normal load over `length` minutes from first_minute after each outage's
    anchor: "end" (supply back) or "start" (supply off; a negative first_minute is before).
    """
    parts = []
    for house, its_outages in outages.groupby("house", sort=False):
        usage = houses[house].to_numpy(dtype=float)
        settled = _settled(usage)
        for start, end, minutes in zip(
            its_outages["start"], its_outages["end"], its_outages["minutes"], strict=True
        ):
            at = int(houses.index.searchsorted(end if anchor == "end" else start)) + first_minute
            if at < 0:
                continue
            load = usage[at : at + length]
            parts.append(
                pd.DataFrame(
                    {
                        "house": house,
                        "outage_start": start,
                        "outage_min": minutes,
                        "minute": np.arange(first_minute, first_minute + len(load)),
                        "load_kw": load,
                        "normal_kw": _normal(settled, at, len(load), days),
                    }
                )
            )
    if not parts:
        return pd.DataFrame(columns=list(EVENT_COLUMNS))
    return pd.concat(parts, ignore_index=True)[list(EVENT_COLUMNS)]


# Step 4's surge model learns from shared outages: the homes that lost supply together in
# one load shedding, read together like a small feeder (one home alone is too noisy).
SURGE_FROM_MIN = 3  # as fit_shape: the first minutes back are only partly powered
FIRST_HOUR_MIN = 60
EVENT_TABLE_COLUMNS = (
    "start",  # when the first of the homes lost supply
    "homes",
    "outage_min",  # the homes' median outage length
    "hour",  # when supply came back (the homes' median), Pakistan time
    "month",
    "weekday",
    "ambient_c",
    "load_before_kw",  # load over normal load in the hour before the outage
    "first_hour",  # load over normal load in minutes 3 to 59 after supply came back
    "peak",  # first_hour read as the peak of step 1's surge shape
)


def shared_outage_events(
    houses: pd.DataFrame,
    outages: pd.DataFrame,
    temperatures: pd.Series,
    *,
    hold_min: float,
    fade_min: float,
    within_min: int = 15,
) -> pd.DataFrame:
    """One row per shared outage: the home outages that start within within_min minutes of
    the one before, as the outage rule found them. Columns in EVENT_TABLE_COLUMNS.

    The surge is a ratio of sums over all the event's homes, as surge_curve reads it, over
    minutes 3 to 59. An hour is far less noisy than the first 12 minutes. It becomes a peak
    through step 1's shape (hold_min, then a straight fade over fade_min): the first hour
    holds this share of the peak's excess on average, so peak = 1 + (first_hour - 1) / share.
    Events with no reading or normal load in their first hour are left out.
    """
    outages = outages.sort_values("start", ignore_index=True)
    event = (outages["start"].diff() > pd.Timedelta(minutes=within_min)).cumsum()
    keys = outages.assign(event=event).rename(columns={"start": "outage_start"})
    keys = keys[["house", "outage_start", "event"]]

    def ratio(frame: pd.DataFrame) -> pd.Series:
        measured = frame.dropna(subset=["load_kw", "normal_kw"]).merge(
            keys, on=["house", "outage_start"]
        )
        sums = measured.groupby("event")[["load_kw", "normal_kw"]].sum()
        return sums["load_kw"] / sums["normal_kw"]

    after = surge_after_outages(houses, outages, window_min=FIRST_HOUR_MIN)
    before = _around_outages(
        houses, outages, anchor="start", first_minute=-60, length=60, days=7
    )
    events = outages.groupby(event).agg(
        start=("start", "min"),
        back=("end", "median"),
        homes=("house", "nunique"),
        outage_min=("minutes", "median"),
    )
    events["first_hour"] = ratio(after[after["minute"] >= SURGE_FROM_MIN])
    events["load_before_kw"] = ratio(before)
    events = events.dropna(subset=["first_hour"])
    back = events["back"].dt
    events["hour"], events["month"], events["weekday"] = back.hour, back.month, back.day_of_week
    events["ambient_c"] = [temperature_at(temperatures, moment) for moment in events["back"]]
    minutes = np.arange(SURGE_FROM_MIN, FIRST_HOUR_MIN)
    share = float(np.mean(surge_multiplier(minutes, 2.0, hold_min, fade_min) - 1))
    events["peak"] = 1 + (events["first_hour"] - 1) / share
    return events.reset_index(drop=True)[list(EVENT_TABLE_COLUMNS)]


def _settled(usage: FloatArray) -> FloatArray:
    """The readings, with the SETTLE_MIN minutes after every gap blanked out too."""
    settled = usage.copy()
    for end in true_runs(np.isnan(usage))[1]:
        settled[end : end + SETTLE_MIN] = np.nan
    return settled


def _normal(settled: FloatArray, at: int, length: int, days: int) -> FloatArray:
    """The average settled load over the same minutes of the day, `days` days either side."""
    same_minutes = [
        settled[at + shift : at + shift + length]
        for day in range(1, days + 1)
        for shift in (-day * DAY_MIN, day * DAY_MIN)
        if at + shift >= 0 and at + shift + length <= len(settled)
    ]
    if not same_minutes:
        return np.full(length, np.nan)
    return pd.DataFrame(same_minutes).mean().to_numpy(dtype=float)  # skips NaN


def surge_curve(
    events: pd.DataFrame, buckets_min: tuple[int, ...] = OUTAGE_BUCKETS_MIN
) -> pd.DataFrame:
    """The surge curve: ratio of summed load to summed normal load, per bucket and minute.

    Only minutes with both a reading and a normal load count. Columns in CURVE_COLUMNS;
    "outages" counts the outages behind each point.
    """
    measured = events.dropna(subset=["load_kw", "normal_kw"])
    bucket = pd.cut(
        measured["outage_min"],
        bins=list(buckets_min),
        labels=bucket_labels(buckets_min),
        include_lowest=True,
    )
    sums = measured.groupby([bucket.rename("outage_bucket"), measured["minute"]], observed=True)
    curve = sums.agg(
        load=("load_kw", "sum"), normal=("normal_kw", "sum"), outages=("load_kw", "size")
    ).reset_index()
    curve["ratio"] = curve["load"] / curve["normal"]
    curve["outage_bucket"] = curve["outage_bucket"].astype(str)
    return curve[list(CURVE_COLUMNS)]


def peak_ratio(curve: pd.DataFrame) -> pd.Series:
    """The highest ratio in each outage-length bucket: one noisy minute, so read it with the
    fitted shape (fit_shape)."""
    return curve.groupby("outage_bucket", sort=False)["ratio"].max()


def control_ratio(
    houses: pd.DataFrame, outages: pd.DataFrame, *, shift_days: int = 3, window_min: int = 120
) -> float:
    """A check of normal load: load over normal load where there was no outage.

    For each outage, the same home at the same time shift_days later (or else earlier),
    if it had no gap from SETTLE_MIN minutes before that window to its end. If normal load is
    right, this reads about 1.0. NaN when no such window exists.
    """
    load_sum = normal_sum = 0.0
    for house, its_outages in outages.groupby("house", sort=False):
        usage = houses[house].to_numpy(dtype=float)
        settled = _settled(usage)
        for end in its_outages["end"]:
            back = int(houses.index.searchsorted(end))
            for at in (back + shift_days * DAY_MIN, back - shift_days * DAY_MIN):
                if at < SETTLE_MIN or at + window_min > len(usage):
                    continue
                if np.isnan(settled[at - SETTLE_MIN : at + window_min]).any():
                    continue  # a gap close by: not a quiet day
                normal = _normal(settled, at, window_min, days=7)
                measured = ~np.isnan(normal)
                load_sum += float(usage[at : at + window_min][measured].sum())
                normal_sum += float(normal[measured].sum())
                break
    return load_sum / normal_sum if normal_sum else float("nan")


class SurgeShape(NamedTuple):
    """The plan's surge shape (surge/shape.py): `peak` × normal load for hold_min minutes,
    then a straight line down to normal over fade_min minutes.
    """

    peak: float
    hold_min: int
    fade_min: int


def fit_shape(ratio: pd.Series, *, from_minute: int = 3) -> SurgeShape | None:
    """The plan's shape closest to a measured surge curve (ratio by minute), or None.

    The shape is 1 + (peak - 1) × g, where g is 1 during the hold, then falls in a straight
    line to 0 over the fade. For each hold (0 to 60 minutes) and fade (10 to 600, in steps
    of 10) the best peak follows from least squares; the hold and fade with the smallest
    error win. Minutes before from_minute are left out: the first minute back is only partly
    powered, and the load takes a few minutes to ramp up.
    """
    curve = ratio[(ratio.index >= from_minute) & ratio.notna()]
    if curve.empty:
        return None
    minutes = curve.index.to_numpy(dtype=float)
    excess = curve.to_numpy(dtype=float) - 1  # the part above normal load
    # Every hold and fade at once: holds on the first axis, fades on the second, minutes last.
    holds = np.arange(61)[:, np.newaxis, np.newaxis]
    fades = np.arange(10, 601, 10)[np.newaxis, :, np.newaxis]
    g = np.clip(1 - (minutes - holds) / fades, 0, 1)
    size = np.clip((g * excess).sum(axis=2) / (g * g).sum(axis=2), 0, None)  # peak - 1
    errors = ((excess - size[..., np.newaxis] * g) ** 2).sum(axis=2)
    hold, fade = np.unravel_index(errors.argmin(), errors.shape)
    return SurgeShape(
        round(1 + float(size[hold, fade]), 2), int(holds[hold, 0, 0]), int(fades[0, fade, 0])
    )


# --- The chart -------------------------------------------------------------------------

# The validated default palette (light): inks, gridlines, and the first two series slots.
SURFACE, INK, INK_SECONDARY = "#ffffff", "#191919", "#666666"
GRID, BASELINE = "#e7e7e7", "#c2c2c2"
SERIES = ("#257de0", "#f47230")
PX = 0.72  # points per screen pixel: drawn at 200 dpi, shown at about half that size
MIN_OUTAGES_TO_DRAW = 20  # fewer outages than this make too noisy a line
SEASONS = {
    "May to September": HOT_MONTHS,  # the months the simulator's typical day comes from
    "October to April": (10, 11, 12, 1, 2, 3, 4),
}
LENGTHS_MIN = (30, 120, 720)  # one line for outages up to 2 h, one for longer outages
LENGTH_NAMES = {"30-120 min": "up to 2 h", "120-720 min": "over 2 h"}
LONG_OUTAGES = "120-720 min"  # the outages step 1's checkpoint reads


def plot_surge_chart(houses: pd.DataFrame, outages: pd.DataFrame, path: Path) -> Path:
    """The step 1 chart: load before and after outages against normal load, one row per
    season and one line per outage length. Saved to results/surge_chart.png.
    """
    after = surge_after_outages(houses, outages)
    before = _around_outages(
        houses, outages, anchor="start", first_minute=-BEFORE_MIN, length=BEFORE_MIN, days=7
    )
    rows = {
        season: (
            surge_curve(_in_months(before, months), LENGTHS_MIN),
            surge_curve(_in_months(after, months), LENGTHS_MIN),
        )
        for season, months in SEASONS.items()
    }
    highest = [float(curve["ratio"].max()) for _, curve in rows.values() if len(curve)]
    top = max([2.0, *(value + 0.2 for value in highest)])
    with matplotlib.rc_context(
        {
            "font.family": "DejaVu Sans",
            "font.size": 11 * PX,
            "lines.scale_dashes": False,
            "axes.edgecolor": BASELINE,
            "xtick.color": BASELINE,
            "ytick.color": BASELINE,
            "xtick.labelcolor": INK_SECONDARY,
            "ytick.labelcolor": INK_SECONDARY,
        }
    ):
        figure = Figure(figsize=(8, 7.8), dpi=200, facecolor=SURFACE)
        grid = figure.add_gridspec(
            2,
            2,
            width_ratios=[BEFORE_MIN, 120],
            wspace=0.08,
            hspace=0.36,
            left=0.09,
            right=0.86,
            top=0.815,
            bottom=0.08,
        )
        for row, (season, (before_curve, after_curve)) in enumerate(rows.items()):
            left = figure.add_subplot(grid[row, 0])
            right = figure.add_subplot(grid[row, 1], sharey=left)
            counts = _draw_row(figure, left, right, before_curve, after_curve, top)
            shown = ", ".join(
                f"{int(counts.get(bucket, 0)):,} outages {name}"
                for bucket, name in LENGTH_NAMES.items()
            )
            left.set_title(
                f"{season}: {shown}",
                loc="left",
                color=INK,
                fontsize=11 * PX,
                fontweight="bold",
                pad=8 * PX,
            )
            if row == len(rows) - 1:
                left.set_xlabel("Minutes before supply went off", color=INK_SECONDARY)
                right.set_xlabel("Minutes after supply came back", color=INK_SECONDARY)
        _header(figure, homes=houses.shape[1], outages=len(outages))
        path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(path, facecolor=SURFACE)
    return path


def shapes_by_length(
    events: pd.DataFrame, months: tuple[int, ...] = HOT_MONTHS
) -> dict[str, tuple[int, SurgeShape | None]]:
    """For outages up to 2 h and over 2 h in these months (by default May to September,
    the months the simulator's typical day comes from): how many there are, and the plan's
    shape fitted to their surge curve. configs/surge.yaml takes its numbers from these.
    """
    curve = surge_curve(_in_months(events, months), LENGTHS_MIN)
    shapes: dict[str, tuple[int, SurgeShape | None]] = {}
    for bucket, name in LENGTH_NAMES.items():
        line = curve[curve["outage_bucket"] == bucket]
        count = int(line["outages"].max()) if len(line) else 0
        shapes[name] = (count, fit_shape(line.set_index("minute")["ratio"]))
    return shapes


def _in_months(events: pd.DataFrame, months: tuple[int, ...]) -> pd.DataFrame:
    if events.empty:
        return events
    return events[events["outage_start"].dt.month.isin(months)]


def _draw_row(
    figure: Figure,
    left: Axes,
    right: Axes,
    before: pd.DataFrame,
    after: pd.DataFrame,
    top: float,
) -> pd.Series:
    """One season: load before the outages on the left, after them on the right.

    Returns how many outages are behind each line.
    """
    for axes in (left, right):
        _style_axes(axes, top)
    counts = after.groupby("outage_bucket")["outages"].max()
    for bucket, colour in zip(LENGTH_NAMES, SERIES, strict=True):
        if counts.get(bucket, 0) < MIN_OUTAGES_TO_DRAW:
            continue
        for axes, curve in ((left, before), (right, after)):
            line = curve[curve["outage_bucket"] == bucket]
            axes.plot(
                line["minute"],
                line["ratio"],
                color=colour,
                lw=2 * PX,
                zorder=3,
                solid_joinstyle="round",
                solid_capstyle="round",
            )
    # Mark the highest minute after long outages.
    long = after[after["outage_bucket"] == LONG_OUTAGES]
    if counts.get(LONG_OUTAGES, 0) >= MIN_OUTAGES_TO_DRAW:
        peak = long.loc[long["ratio"].idxmax()]
        right.plot(
            peak["minute"],
            peak["ratio"],
            "o",
            ms=8 * PX,
            mfc=SERIES[1],
            mec=SURFACE,
            mew=2 * PX,
            zorder=4,
        )
        right.annotate(
            f"peak {peak['ratio']:.2f}×",
            (peak["minute"], peak["ratio"]),
            xytext=(7 * PX, 5 * PX),
            textcoords="offset points",
            va="bottom",
            color=INK,
            fontsize=10.5 * PX,
        )
    for axes in (left, right):
        axes.axhline(1.0, color=INK_SECONDARY, lw=1.5 * PX, dashes=(6 * PX, 4 * PX), zorder=2)
    right.annotate(
        "normal",
        xy=(1, 1.0),
        xycoords=right.get_yaxis_transform(),
        xytext=(6 * PX, 0),
        textcoords="offset points",
        ha="left",
        va="center",
        color=INK_SECONDARY,
        fontsize=10 * PX,
    )
    left.set_xlim(-BEFORE_MIN, 0)
    right.set_xlim(0, 120)
    for axes in (left, right):
        axes.xaxis.set_major_locator(MultipleLocator(30))
    left.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{abs(value):.0f}"))
    left.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.1f}×"))
    left.set_ylabel("Load ÷ normal load", color=INK_SECONDARY)
    right.tick_params(axis="y", labelleft=False)
    gap = left.get_position(), right.get_position()
    figure.text(
        0.5 * (gap[0].x1 + gap[1].x0),
        0.5 * (gap[1].y0 + gap[1].y1),
        "outage",
        rotation=90,
        ha="center",
        va="center",
        color=INK_SECONDARY,
        fontsize=10 * PX,
    )
    return counts


def _header(figure: Figure, *, homes: int, outages: int) -> None:
    figure.text(
        0.09,
        0.975,
        "Load after load shedding, against normal load",
        color=INK,
        fontsize=15 * PX,
        fontweight="bold",
        va="top",
    )
    figure.text(
        0.09,
        0.938,
        f"{homes} Lahore homes (PRECON, 2018-19), {outages:,} home outages that 3 or more homes"
        " started within 15 minutes.\nEach line: the homes' total load ÷ their average load"
        " at that time on the 7 days before and after.",
        color=INK_SECONDARY,
        fontsize=10 * PX,
        va="top",
        linespacing=1.45,
    )
    figure.legend(
        handles=[Line2D([], [], color=colour, lw=2 * PX) for colour in SERIES],
        labels=[f"Outages {name}" for name in LENGTH_NAMES.values()],
        loc="upper left",
        bbox_to_anchor=(0.083, 0.885),
        ncol=len(SERIES),
        frameon=False,
        labelcolor=INK_SECONDARY,
        fontsize=10.5 * PX,
        handlelength=1.6,
        columnspacing=1.8,
    )


def _style_axes(axes: Axes, top: float) -> None:
    axes.set_facecolor(SURFACE)
    axes.set_ylim(0, top)
    axes.yaxis.set_major_locator(MultipleLocator(0.5))
    axes.grid(axis="y", color=GRID, lw=1 * PX)
    axes.set_axisbelow(True)
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_linewidth(1 * PX)
    axes.tick_params(axis="y", length=0)
    axes.tick_params(axis="x", length=3 * PX, width=1 * PX)


def load_surge_curve(path: Path) -> pd.DataFrame:
    """Read artifacts/surge_curve.csv back, for the app."""
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: run `regridiq data surge` (build step 1)")
    return pd.read_csv(path)
