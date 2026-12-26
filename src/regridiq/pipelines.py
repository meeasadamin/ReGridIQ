"""The experiments behind each build step, run from the command line.

services.py answers one situation at a time for the app; these functions do the heavy,
once-per-step work that writes data/, artifacts/ and results/.
"""

from __future__ import annotations

from pathlib import Path

from regridiq.config import Settings
from regridiq.steps import NotBuiltYet


def prepare_data(settings: Settings) -> list[Path]:
    """Step 1: read the downloaded homes and weather into data/interim, and save
    artifacts/house_profiles.parquet.
    """
    raise NotBuiltYet(1, "preparing the downloaded data")


def measure_surge(settings: Settings) -> Path:
    """Step 1: find the outages, measure the surge, save artifacts/surge_curve.csv and
    results/surge_chart.png, and print the checkpoint: normal or busy stations?
    """
    raise NotBuiltYet(1, "measuring the real surge")


def check_physics(settings: Settings) -> float:
    """Step 2: our thermal model against the reference library over 20 hours of random
    loads; returns the largest difference in °C (target: under 0.1).
    """
    raise NotBuiltYet(2, "the check against the reference library")


def tune_methods(settings: Settings) -> Path:
    """Step 3: tune the fixed delay, the lookup table and the safety margin on 1,000
    outages; save artifacts/tuning.json.
    """
    raise NotBuiltYet(3, "tuning on 1,000 outages")


def compare_methods(settings: Settings) -> Path:
    """Step 3: all four methods on 1,000 new outages; save results/methods_test.csv and .md.

    Checkpoint: the planner must give a shorter wait than the lookup table, and go over a
    limit no more often, before any screens get built.
    """
    raise NotBuiltYet(3, "comparing the methods on 1,000 new outages")


def run_sensitivity(settings: Settings) -> Path:
    """Step 3: the five "when the assumptions change" cases; save results/sensitivity.csv."""
    raise NotBuiltYet(3, "the sensitivity cases")


def train_surge_model(settings: Settings) -> Path:
    """Step 4: train LightGBM on earlier months, compare with the bucket average on later
    months, save artifacts/surge_model.txt and results/surge_prediction.csv.
    """
    raise NotBuiltYet(4, "training the surge model")


def evaluate_agent(settings: Settings) -> Path:
    """Step 6: the 40 questions in evals/agent_questions.yaml; save results/agent_eval.md."""
    raise NotBuiltYet(6, "the agent's 40-question test")
