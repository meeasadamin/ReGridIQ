"""The experiments behind each build step, run from the command line.

services.py answers one situation at a time for the app; these functions do the heavy,
once-per-step work that writes data/, artifacts/ and results/.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from regridiq.config import Settings
from regridiq.steps import NotBuiltYet

# pandas and matplotlib load inside the functions, so `regridiq --help` stays quick.
if TYPE_CHECKING:
    import pandas as pd

    from regridiq.config import ModelConfig
    from regridiq.data.surge import SurgeShape
    from regridiq.domain import Station


def _save(tables: dict[Path, pd.DataFrame]) -> list[Path]:
    for path, table in tables.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        table.to_parquet(path)
    return list(tables)


def prepare_data(settings: Settings) -> list[Path]:
    """Step 1: read the downloaded homes and weather into data/interim, and save
    artifacts/house_profiles.parquet.
    """
    from regridiq.data.precon import house_profiles, load_all, load_metadata
    from regridiq.data.sources import WEATHER
    from regridiq.data.weather import load_lahore_temperature

    precon_dir = settings.raw_dir / "precon"
    houses = load_all(precon_dir)
    temperature = load_lahore_temperature(settings.raw_dir / WEATHER.group / WEATHER.filename)
    return _save(
        {
            settings.interim_dir / "precon.parquet": houses,
            settings.interim_dir / "precon_metadata.parquet": load_metadata(
                precon_dir / "metadata.csv"
            ),
            settings.interim_dir / "lahore_temperature.parquet": temperature.to_frame(),
            settings.artifacts_dir / "house_profiles.parquet": house_profiles(houses),
        }
    )


@dataclass(frozen=True)
class SurgeReport:
    """What `regridiq data surge` measured, for the command to print."""

    written: list[Path]
    outages: int  # home outages kept by the outage rule (one load shedding hits several homes)
    peaks: pd.Series  # the highest load / normal load in each outage-length bucket
    counts: pd.Series  # how many outages each bucket's curve is measured on
    control: float  # load / normal load on days without an outage: about 1 if normal is right
    # May-Sep outages up to 2 h and over 2 h: how many, and the plan's shape fitted to them
    shapes: dict[str, tuple[int, SurgeShape | None]]


def measure_surge(settings: Settings) -> SurgeReport:
    """Step 1: find the outages, measure the surge, save artifacts/surge_curve.csv and
    results/surge_chart.png. The command prints the checkpoint: normal or busy stations?
    """
    import pandas as pd

    from regridiq.data.outages import find_outages
    from regridiq.data.surge import (
        control_ratio,
        peak_ratio,
        plot_surge_chart,
        shapes_by_length,
        surge_after_outages,
        surge_curve,
    )

    prepared = settings.interim_dir / "precon.parquet"
    if not prepared.exists():
        raise FileNotFoundError(f"{prepared} is missing: run `regridiq data prepare` first")
    houses = pd.read_parquet(prepared)
    outages = find_outages(houses)
    if outages.empty:
        raise ValueError("No outages found: check the outage rule in docs/DATA.md")
    events = surge_after_outages(houses, outages)
    curve = surge_curve(events)
    written = _save(
        {
            settings.processed_dir / "outages.parquet": outages,
            settings.processed_dir / "surge_events.parquet": events,
        }
    )
    curve_path = settings.artifacts_dir / "surge_curve.csv"
    curve_path.parent.mkdir(parents=True, exist_ok=True)
    curve.to_csv(curve_path, index=False)
    chart = plot_surge_chart(houses, outages, settings.results_dir / "surge_chart.png")
    return SurgeReport(
        written=[*written, curve_path, chart],
        outages=len(outages),
        peaks=peak_ratio(curve),
        counts=curve.groupby("outage_bucket", sort=False)["outages"].max(),
        control=control_ratio(houses, outages),
        shapes=shapes_by_length(events),
    )


def check_physics(settings: Settings) -> float:
    """Step 2: our thermal model against the reference library over 20 hours of random
    loads; returns the largest difference in °C (target: under 0.1).

    Both transformers, top oil and hot spot. The load jumps to a new level between 0.2 and
    1.6 times rated every 15 minutes, through a warm afternoon (30 to 38 °C). Needs the
    development dependencies (`uv sync`), which hold the reference library.
    """
    import numpy as np

    from regridiq.config import load_config
    from regridiq.physics.reference import simulate_reference
    from regridiq.physics.thermal import cold_start, simulate

    network = load_config(settings.config_dir).network
    steps = 20 * 60 + 1  # the library's first row is its starting state
    rng = np.random.default_rng(network.seed)
    load = np.repeat(rng.uniform(0.2, 1.6, steps // 15 + 1), 15)[:steps]
    ambient = 30 + 8 * np.sin(np.linspace(0, np.pi, steps))

    gaps = []
    for transformer in (network.grid_transformer, network.local_transformer):
        reference = simulate_reference(load, ambient, transformer)
        ours = simulate(load[1:], ambient[1:], transformer, start=cold_start(ambient[0]))
        for column, ours_c in (("top_oil_c", ours.top_oil_c), ("hot_spot_c", ours.hot_spot_c)):
            gaps.append(float(np.max(np.abs(ours_c - reference[column].to_numpy()[1:]))))
    return max(gaps)


def tune_methods(settings: Settings) -> Path:
    """Step 3: tune the fixed delay, the lookup table and the safety margin on 1,000
    outages; save artifacts/tuning.json.
    """
    from regridiq.simulation.scenarios import sample_scenarios
    from regridiq.simulation.tune import save_tuned, tune

    config, station, temperatures = _simulation_inputs(settings)
    scenarios = sample_scenarios(
        config.simulation.outages_per_set,
        seed=config.simulation.seed_tune,
        station=station,
        surge=config.surge,
        simulation=config.simulation,
        temperatures=temperatures,
    )
    return save_tuned(tune(scenarios, station, config), settings.artifacts_dir / "tuning.json")


def compare_methods(settings: Settings) -> Path:
    """Step 3: all four methods on 1,000 new outages; save results/methods_test.csv and .md.

    Checkpoint: the planner must give a shorter wait than the lookup table, and go over a
    limit no more often, before any screens get built.
    """
    from regridiq.simulation.evaluate import run_methods, summarise, write_table
    from regridiq.simulation.scenarios import sample_scenarios
    from regridiq.simulation.tune import load_tuned

    config, station, temperatures = _simulation_inputs(settings)
    tuned = load_tuned(settings.artifacts_dir / "tuning.json", config.simulation)
    scenarios = sample_scenarios(
        config.simulation.outages_per_set,
        seed=config.simulation.seed_test,
        station=station,
        surge=config.surge,
        simulation=config.simulation,
        temperatures=temperatures,
    )
    results = run_methods(scenarios, station, config, tuned)
    gave_up = int(results["no_safe_plan"].sum())
    note = (
        f"The planner found no safe plan in {gave_up:,} of {len(scenarios):,} outages; those "
        f"count with the feeders it left switched {config.simulation.planner.max_wait_min} "
        "minutes apart."
        if gave_up
        else ""
    )
    return write_table(summarise(results), settings.results_dir / "methods_test.csv", note=note)


def run_sensitivity(settings: Settings) -> Path:
    """Step 3: the six "when the assumptions change" cases; save results/sensitivity.csv."""
    from regridiq.simulation.evaluate import write_table
    from regridiq.simulation.tune import load_tuned
    from regridiq.simulation.tune import run_sensitivity as sensitivity_table

    config, station, temperatures = _simulation_inputs(settings)
    tuned = load_tuned(settings.artifacts_dir / "tuning.json", config.simulation)
    table = sensitivity_table(config, station, tuned, temperatures=temperatures)
    return write_table(table, settings.results_dir / "sensitivity.csv")


def _simulation_inputs(settings: Settings) -> tuple[ModelConfig, Station, pd.Series | None]:
    """The config, the simulated station, and Lahore's hourly temperature if downloaded.

    Without the temperature history, outages get any time of day and a temperature from the
    range in configs/simulation.yaml.
    """
    import pandas as pd

    from regridiq.config import load_config
    from regridiq.data.precon import load_house_profiles
    from regridiq.network.station import build_station

    config = load_config(settings.config_dir)
    profiles = settings.artifacts_dir / "house_profiles.parquet"
    if not profiles.exists():
        raise FileNotFoundError(f"{profiles} is missing: run `regridiq data prepare` first")
    station = build_station(config.network, load_house_profiles(profiles))
    weather = settings.interim_dir / "lahore_temperature.parquet"
    temperatures = pd.read_parquet(weather)["temperature_c"] if weather.exists() else None
    return config, station, temperatures


def train_surge_model(settings: Settings) -> Path:
    """Step 4: train LightGBM on earlier months, compare with the bucket average on later
    months, save artifacts/surge_model.txt and results/surge_prediction.csv.
    """
    raise NotBuiltYet(4, "training the surge model")


def evaluate_agent(settings: Settings) -> Path:
    """Step 6: the 40 questions in evals/agent_questions.yaml; save results/agent_eval.md."""
    raise NotBuiltYet(6, "the agent's 40-question test")
