from pathlib import Path

import pytest
from pydantic import ValidationError

from regridiq.config import Settings, load_config

ROOT = Path(__file__).resolve().parents[1]


def test_config_files_load_and_match_the_plan():
    config = load_config(ROOT / "configs")
    assert config.network.limits.hot_spot_c == 120
    assert config.network.limits.load_pu == 1.5
    assert config.network.feeders.count == 10
    assert config.network.feeders.local_transformers_per_feeder == 5
    assert config.network.loading.busy_peak_pu == (0.75, 0.88)
    assert config.network.loading.mode == "full"  # step 3: the busy station had nothing to plan
    assert config.surge.source == "measured"  # step 1, on the May-Sep Lahore outages
    assert config.surge.peak_after_long_outage == (1.22, 1.66)
    assert config.surge.hold_min == 12
    assert config.surge.fade_min == 170
    assert config.simulation.outages_per_set == 1000
    assert config.simulation.breach_rate_max == 0.02
    assert config.simulation.fixed_delay_min == 15
    assert config.simulation.planner.safety_margin == 0.5
    assert len(config.simulation.sensitivity) == 7
    assert config.simulation.prediction_error == 0.29  # measured in step 4


def test_priority_feeders_must_exist(tmp_path):
    for name in ("network.yaml", "surge.yaml", "simulation.yaml"):
        text = (ROOT / "configs" / name).read_text(encoding="utf-8")
        (tmp_path / name).write_text(
            text.replace("priority: []", "priority: [11]"), encoding="utf-8"
        )
    with pytest.raises(ValidationError, match="do not exist"):
        load_config(tmp_path)


def test_unknown_settings_in_a_config_file_are_errors(tmp_path):
    for name in ("network.yaml", "surge.yaml", "simulation.yaml"):
        (tmp_path / name).write_text(
            (ROOT / "configs" / name).read_text(encoding="utf-8"), encoding="utf-8"
        )
    with (tmp_path / "surge.yaml").open("a", encoding="utf-8") as file:
        file.write("hold_mins: 30\n")  # a typo must not pass silently
    with pytest.raises(ValidationError, match="hold_mins"):
        load_config(tmp_path)


def test_database_defaults_to_a_sqlite_file_in_data(tmp_path, monkeypatch):
    monkeypatch.delenv("REGRIDIQ_DATABASE_URL", raising=False)
    settings = Settings(root_dir=tmp_path, _env_file=None)
    expected = f"sqlite:///{(tmp_path / 'data' / 'regridiq.db').as_posix()}"
    assert settings.resolved_database_url == expected


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("REGRIDIQ_LLM_EFFORT", "high")
    assert Settings(_env_file=None).llm_effort == "high"


def test_the_agent_defaults_to_claude_opus_5_5(monkeypatch):
    monkeypatch.delenv("REGRIDIQ_LLM_MODEL", raising=False)
    assert Settings(_env_file=None).llm_model == "claude-opus-5-5"


def test_a_local_model_server_can_stand_in_for_claude(monkeypatch):
    assert Settings(_env_file=None).llm_base_url == ""  # empty: Claude's own API
    monkeypatch.setenv("REGRIDIQ_LLM_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("REGRIDIQ_LLM_MODEL", "qwen3:8b")
    settings = Settings(_env_file=None)
    assert (settings.llm_base_url, settings.llm_model) == ("http://localhost:11434", "qwen3:8b")


def test_the_claude_key_can_come_from_the_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=sk-test\n")
    key = Settings(_env_file=env_file).anthropic_api_key
    assert key is not None
    assert key.get_secret_value() == "sk-test"
    assert "sk-test" not in repr(Settings(_env_file=env_file))  # never printed in logs
