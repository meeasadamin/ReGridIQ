"""Simulated outages, playing plans against the true surge, and the results table (step 3)."""

import shutil
from pathlib import Path

import pandas as pd
import pytest
import yaml

from regridiq import pipelines
from regridiq.config import Settings, load_config
from regridiq.planner.methods import all_at_once
from regridiq.simulation.evaluate import (
    RESULT_COLUMNS,
    SUMMARY_COLUMNS,
    play,
    summarise,
    write_table,
)
from regridiq.simulation.scenarios import Scenario, sample_scenarios, with_forecast_bias
from regridiq.simulation.tune import load_tuned, save_tuned


def scenarios(config, station, n=20, seed=1):
    return sample_scenarios(
        n, seed=seed, station=station, surge=config.surge, simulation=config.simulation
    )


def test_a_biased_forecast_is_too_low_by_the_same_amount_every_time(config, make_station):
    for scenario in scenarios(config, make_station(count=10), n=20):
        biased = with_forecast_bias(scenario, -0.14)
        assert biased.true_peaks == scenario.true_peaks  # only the forecast changes
        for feeder, peak in scenario.predicted_peaks.items():
            # never below normal load, as the forecasts themselves
            assert biased.predicted_peaks[feeder] == pytest.approx(max(peak - 0.14, 1.0))


def test_the_same_seed_gives_the_same_outages(config, make_station):
    station = make_station(count=10)
    first = scenarios(config, station)
    assert scenarios(config, station) == first
    assert scenarios(config, station, seed=2) != first


def test_outages_come_from_the_configured_ranges(config, make_station):
    simulation = config.simulation
    for scenario in scenarios(config, make_station(count=10), n=50):
        situation = scenario.situation
        assert simulation.outage_h[0] <= situation.outage_h <= simulation.outage_h[1]
        assert (
            simulation.shed_feeders[0] <= len(situation.shed_feeders) <= simulation.shed_feeders[1]
        )
        assert simulation.ambient_c[0] <= situation.ambient_c <= simulation.ambient_c[1]
        assert set(scenario.true_peaks) == set(situation.shed_feeders)
        assert set(scenario.predicted_peaks) == set(situation.shed_feeders)
        assert min(scenario.true_peaks.values()) >= 1.0


def test_forecasts_are_wrong_by_about_the_prediction_error(config, make_station):
    pairs = [
        (scenario.true_peaks[f], scenario.predicted_peaks[f])
        for scenario in scenarios(config, make_station(count=10), n=50)
        for f in scenario.situation.shed_feeders
    ]
    assert any(abs(true - predicted) > 1e-6 for true, predicted in pairs)


def heavy_surge(situation, peak):
    peaks = dict.fromkeys(situation.shed_feeders, peak)
    return Scenario(situation=situation, true_peaks=peaks, predicted_peaks=peaks)


def test_all_at_once_on_a_heavy_station_goes_over_a_limit(config, make_station, situation):
    station = make_station(peak_kva=9000)  # 4 x 9 MVA x 2.2 = 1.98x rated
    outcome = play(
        all_at_once(situation, station),
        heavy_surge(situation, 2.2),
        station,
        config.surge,
        config.simulation,
    )
    assert outcome.went_over_limit
    assert outcome.peak_load_pu > config.network.limits.load_pu


def test_all_at_once_on_a_light_station_is_fine(config, make_station, situation):
    station = make_station(peak_kva=1000)
    outcome = play(
        all_at_once(situation, station),
        heavy_surge(situation, 2.2),
        station,
        config.surge,
        config.simulation,
    )
    assert not outcome.went_over_limit
    assert outcome.mean_customer_wait_min == 0


def test_the_summary_has_one_row_per_method():
    rows = [
        (1, "all_at_once", 0.0, 125.0, 1.9, True),
        (2, "all_at_once", 0.0, 110.0, 1.4, False),
        (1, "planner", 4.0, 112.0, 1.3, False),
        (2, "planner", 2.0, 108.0, 1.2, False),
    ]
    summary = summarise(pd.DataFrame(rows, columns=list(RESULT_COLUMNS)))
    assert list(summary.columns) == list(SUMMARY_COLUMNS)
    by_method = summary.set_index("method")
    assert by_method.loc["all_at_once", "over_limit_share"] == pytest.approx(0.5)
    assert by_method.loc["planner", "mean_customer_wait_min"] == pytest.approx(3.0)
    assert by_method.loc["planner", "outages"] == 2


def test_the_table_is_saved_as_csv_and_markdown(tmp_path):
    summary = pd.DataFrame([("planner", 1000, 0.007, 3.2)], columns=list(SUMMARY_COLUMNS))
    path = write_table(summary, tmp_path / "methods_test.csv")
    assert path.exists()
    assert "|" in path.with_suffix(".md").read_text(encoding="utf-8")


def test_before_tuning_the_config_starting_values_are_used(config, tmp_path):
    tuned = load_tuned(tmp_path / "missing.json", config.simulation)
    assert tuned.fixed_delay_min == config.simulation.fixed_delay_min
    assert tuned.safety_margin == config.simulation.planner.safety_margin
    assert tuned.lookup.outage_edges_h == config.simulation.lookup_bins.outage_h
    assert len(tuned.lookup.waits_min) == len(config.simulation.lookup_bins.outage_h) + 1


def test_tuned_settings_survive_a_round_trip(config, tmp_path):
    tuned = load_tuned(tmp_path / "missing.json", config.simulation)
    path = save_tuned(tuned, tmp_path / "tuning.json")
    assert load_tuned(path, config.simulation) == tuned


ROOT = Path(__file__).resolve().parents[1]


def test_the_four_commands_write_their_tables(tmp_path):
    """tune, compare, sensitivity and the worst case on 3 outages per set, without the weather history."""
    shutil.copytree(ROOT / "configs", tmp_path / "configs")
    shutil.copytree(ROOT / "artifacts", tmp_path / "artifacts")
    simulation_yaml = tmp_path / "configs" / "simulation.yaml"
    simulation = yaml.safe_load(simulation_yaml.read_text(encoding="utf-8"))
    simulation["outages_per_set"] = 3
    simulation_yaml.write_text(yaml.safe_dump(simulation), encoding="utf-8")
    settings = Settings(root_dir=tmp_path)

    tuning = pipelines.tune_methods(settings)
    assert tuning == tmp_path / "artifacts" / "tuning.json"
    tuned = load_tuned(tuning, load_config(settings.config_dir).simulation)
    assert tuned.safety_margin >= 0

    table = pd.read_csv(pipelines.compare_methods(settings))
    assert list(table.columns) == list(SUMMARY_COLUMNS)
    assert list(table["method"]) == ["all_at_once", "fixed_delay", "lookup_table", "planner"]
    assert set(table["outages"]) == {3}
    assert (tmp_path / "results" / "methods_test.md").exists()

    cases = pd.read_csv(pipelines.run_sensitivity(settings))
    assert list(cases.columns) == ["case", *SUMMARY_COLUMNS]
    assert cases["case"].nunique() == len(simulation["sensitivity"])
    assert (tmp_path / "results" / "sensitivity.md").exists()

    worst = pd.read_csv(pipelines.compare_worst_case(settings))
    assert list(worst.columns) == list(SUMMARY_COLUMNS)
    assert set(worst["outages"]) == {3}
    assert (tmp_path / "results" / "methods_worst_case.md").exists()
