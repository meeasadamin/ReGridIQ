"""Settings and the model configuration files.

Two kinds of configuration live here:

* Settings change from machine to machine: where the project folder and the database are,
  and which Claude model the agent uses. They come from environment variables that start
  with REGRIDIQ_, or from a .env file (see .env.example).
* The model configuration is the engineering: transformer sizes, the assumed surge, how many
  outages to simulate. It lives in configs/*.yaml, so every number sits in one reviewed place
  and docs/ASSUMPTIONS.md can point at it.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from regridiq.domain import Limits, Record, Transformer

Effort = Literal["low", "medium", "high", "xhigh", "max"]
LoadingMode = Literal["normal", "busy", "full"]


def _default_root() -> Path:
    """The project folder: the source checkout when running from one, else the working folder."""
    checkout = Path(__file__).resolve().parents[2]
    return checkout if (checkout / "pyproject.toml").is_file() else Path.cwd()


class Settings(BaseSettings):
    """Machine-specific settings, from REGRIDIQ_* environment variables or a .env file."""

    model_config = SettingsConfigDict(env_prefix="REGRIDIQ_", env_file=".env", extra="ignore")

    root_dir: Path = Field(default_factory=_default_root)
    # Empty means a SQLite file at data/regridiq.db. When deployed, use PostgreSQL.
    database_url: str = ""
    # The agent's Claude model and how hard it thinks (build step 6).
    llm_model: str = "claude-opus-5-5"
    llm_effort: Effort = "medium"
    # Empty means Claude's own API. To test the agent for free, point it at a model server on
    # your machine that speaks the same Messages API, like Ollama at http://localhost:11434,
    # and set llm_model to one of its models (qwen3:8b). The answers then come from that
    # model, not from Claude.
    llm_base_url: str = ""
    # The Claude API key, read as ANTHROPIC_API_KEY (no REGRIDIQ_ prefix) from the environment
    # or .env. Leave it unset to use the sign-in from `ant auth login` instead.
    anthropic_api_key: SecretStr | None = Field(None, validation_alias="ANTHROPIC_API_KEY")
    # If set, the API saves plans and decisions only with the header X-ReGridIQ-Key: <write_key>.
    write_key: str = ""
    # With no write_key the API refuses to save, unless this is turned on. Your own machine only.
    allow_open_writes: bool = False

    @property
    def config_dir(self) -> Path:
        return self.root_dir / "configs"

    @property
    def data_dir(self) -> Path:
        return self.root_dir / "data"

    @property
    def raw_dir(self) -> Path:
        """Downloads, exactly as they arrived."""
        return self.data_dir / "raw"

    @property
    def interim_dir(self) -> Path:
        """Downloads read into tables, before any judgement (like which gaps are outages)."""
        return self.data_dir / "interim"

    @property
    def processed_dir(self) -> Path:
        """Tables ready for analysis: outages, surge events."""
        return self.data_dir / "processed"

    @property
    def artifacts_dir(self) -> Path:
        """Small derived files the app needs; committed so the deployed app has them."""
        return self.root_dir / "artifacts"

    @property
    def results_dir(self) -> Path:
        """Evaluation tables and charts; committed and linked from the README."""
        return self.root_dir / "results"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'regridiq.db').as_posix()}"


# --- configs/network.yaml ---------------------------------------------------------------


class FeederLayout(Record):
    count: int = Field(ge=1)
    local_transformers_per_feeder: int = Field(ge=1)
    customers_per_feeder: tuple[int, int]
    priority: tuple[int, ...] = ()


class Loading(Record):
    mode: LoadingMode = "normal"
    normal_peak_pu: float = Field(gt=0)
    busy_peak_pu: tuple[float, float]
    full_peak_pu: float = Field(gt=0)
    local_peak_utilisation: tuple[float, float]
    power_factor: float = Field(gt=0, le=1)


class NetworkConfig(Record):
    grid_transformer: Transformer
    local_transformer: Transformer
    limits: Limits
    feeders: FeederLayout
    loading: Loading
    seed: int
    map_center: tuple[float, float]

    @model_validator(mode="after")
    def _priority_feeders_exist(self) -> Self:
        unknown = set(self.feeders.priority) - set(range(1, self.feeders.count + 1))
        if unknown:
            raise ValueError(f"priority names feeders that do not exist: {sorted(unknown)}")
        return self


# --- configs/surge.yaml -----------------------------------------------------------------


class SurgeConfig(Record):
    source: Literal["assumed", "measured"]
    peak_after_long_outage: tuple[float, float]
    full_surge_after_h: float = Field(gt=0)
    hold_min: float = Field(ge=0)
    fade_min: float = Field(gt=0)
    heat_gain_per_c: float = Field(ge=0)
    heat_base_c: float
    model_test_from: str = Field(
        description="Step 4's model trains on outages before this date and is tested on the rest"
    )


# --- configs/simulation.yaml ------------------------------------------------------------


class LookupBins(Record):
    outage_h: tuple[float, ...]
    ambient_c: tuple[float, ...]


class PlannerSettings(Record):
    safety_margin: float = Field(ge=0)
    decision_step_min: int = Field(ge=1)
    max_wait_min: int = Field(ge=1)
    horizon_min: int = Field(ge=1)


class SensitivityCase(Record):
    name: str
    surge_scale: float = 1.0
    fade_min: float | None = None
    prediction_error: float | None = None
    forecast_bias: float = Field(
        0.0, description="Added to every forecast peak; negative means too low every time"
    )
    station_peak_pu: float | None = Field(
        None,
        gt=0,
        description="The station's busiest hour / rating, in place of the configured one",
    )


class SimulationConfig(Record):
    step_min: int = Field(ge=1)
    warmup_h: float = Field(ge=0)
    tail_min: int = Field(ge=0)
    outages_per_set: int = Field(ge=1)
    seed_tune: int
    seed_test: int
    outage_h: tuple[float, float]
    shed_feeders: tuple[int, int]
    ambient_c: tuple[float, float]
    prediction_error: float = Field(ge=0)
    worst_case_prediction_error: float | None = Field(
        None, ge=0, description="The forecast error of the worst case, with the margin tuned again"
    )
    breach_rate_max: float = Field(gt=0, lt=1)
    fixed_delay_min: float = Field(ge=0)
    lookup_bins: LookupBins
    planner: PlannerSettings
    sensitivity: tuple[SensitivityCase, ...] = ()


class ModelConfig(Record):
    network: NetworkConfig
    surge: SurgeConfig
    simulation: SimulationConfig


def _read_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} should hold a mapping of settings")
    return data


def load_config(config_dir: Path) -> ModelConfig:
    """Read and check configs/network.yaml, surge.yaml and simulation.yaml."""
    return ModelConfig(
        network=NetworkConfig.model_validate(_read_yaml(config_dir / "network.yaml")),
        surge=SurgeConfig.model_validate(_read_yaml(config_dir / "surge.yaml")),
        simulation=SimulationConfig.model_validate(_read_yaml(config_dir / "simulation.yaml")),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def get_config() -> ModelConfig:
    return load_config(get_settings().config_dir)
