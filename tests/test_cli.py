from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from regridiq import pipelines
from regridiq.cli import app
from regridiq.config import get_settings
from regridiq.data.surge import SurgeShape
from regridiq.steps import NotBuiltYet
from regridiq.surge.predict import Lead

runner = CliRunner()


def test_help_lists_every_command():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("info", "plan", "data", "physics", "simulate", "surge", "agent", "serve"):
        assert command in result.output


def test_info_shows_the_setup(isolated_db):
    result = runner.invoke(app, ["info"])
    assert result.exit_code == 0, result.output
    assert "Build steps" in result.output


def test_info_never_shows_the_database_password(monkeypatch):
    monkeypatch.setenv(
        "REGRIDIQ_DATABASE_URL", "postgresql://regridiq:s3cret@db.example.org/regridiq"
    )
    get_settings.cache_clear()
    try:
        result = runner.invoke(app, ["info"])
    finally:
        get_settings.cache_clear()
    assert result.exit_code == 0, result.output
    assert "db.example.org" in result.output
    assert "s3cret" not in result.output


def test_data_surge_prints_each_bucket_the_control_check_and_the_checkpoint(monkeypatch):
    report = pipelines.SurgeReport(
        written=[Path("artifacts") / "surge_curve.csv"],
        outages=1585,
        peaks=pd.Series({"30-75 min": 1.58, "240-720 min": 1.83}),
        counts=pd.Series({"30-75 min": 1314, "240-720 min": 155}),
        control=0.973,
        shapes={
            "up to 2 h": (768, SurgeShape(peak=1.39, hold_min=14, fade_min=130)),
            "over 2 h": (48, SurgeShape(peak=1.44, hold_min=12, fade_min=170)),
        },
    )
    monkeypatch.setattr(pipelines, "measure_surge", lambda settings: report)
    result = runner.invoke(app, ["data", "surge"])
    assert result.exit_code == 0, result.output
    for shown in ("30-75 min", "1,314", "1.58", "240-720 min", "155", "1.83", "0.97"):
        assert shown in result.output
    for shown in ("768", "1.39", "130", "48", "1.44", "170", "configs/surge.yaml"):
        assert shown in result.output  # the May-Sep shapes that configs/surge.yaml takes
    assert "loading.mode" in result.output  # the checkpoint rule, to read against the table
    assert "fitted peak" in result.output  # read against the fitted shape, not one noisy minute
    assert "surge_curve.csv" in result.output


def test_download_list_shows_the_precon_archives():
    result = runner.invoke(app, ["data", "download", "--list"])
    assert result.exit_code == 0, result.output
    assert "precon-1-10" in result.output


def test_an_unknown_data_group_is_refused():
    result = runner.invoke(app, ["data", "download", "--group", "nope", "--list"])
    assert result.exit_code != 0


def test_physics_check_says_pass():
    pytest.importorskip("transformer_thermal_model")
    result = runner.invoke(app, ["physics", "check"])
    assert result.exit_code == 0, result.output
    assert "pass" in result.output


def test_unbuilt_steps_say_which_step_they_need():
    result = runner.invoke(app, ["agent", "ask", "Which feeder first?"])
    assert isinstance(result.exception, NotBuiltYet)
    assert result.exception.step == 6


def test_surge_train_prints_both_errors_and_the_comparison(monkeypatch):
    report = pipelines.SurgeModelReport(
        written=[Path("artifacts") / "surge_model.txt"],
        comparison=pd.DataFrame(
            {"model": ["bucket average", "LightGBM"], "mae": [0.354, 0.331], "events": [100, 100]}
        ),
        train_events=194,
        test_from="2019-01-01",
        small_group_error=0.71,
        feeder_error=0.17,
        lead=Lead(gain=0.023, low=-0.010, high=0.055, share_won=0.874),
        bias={"bucket average": -0.038, "LightGBM": -0.137},
    )
    monkeypatch.setattr(pipelines, "train_surge_model", lambda settings: report)
    result = runner.invoke(app, ["surge", "train"])
    assert result.exit_code == 0, result.output
    for shown in ("bucket average", "0.354", "LightGBM", "0.331", "194", "2019-01-01"):
        assert shown in result.output
    for shown in ("87%", "-0.010", "0.055", "-0.038", "-0.137"):
        assert shown in result.output  # how sure the lead is, and each model's bias
    for shown in ("71%", "17%", "prediction_error", "surge_model.txt"):
        assert shown in result.output
