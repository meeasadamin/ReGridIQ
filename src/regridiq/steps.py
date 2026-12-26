"""The seven build steps, and the error that marks code a later step will write.

Every unfinished function raises NotBuiltYet. The command line, the app and the API catch it
and say "coming in step N" instead of crashing, and the tests use it to tell "not built yet"
apart from "broken" (see tests/conftest.py and docs/BUILD_ORDER.md).
"""

from __future__ import annotations

BUILD_STEPS: dict[int, str] = {
    1: "Data: Lahore homes, outages and the real surge",
    2: "Physics: transformer temperatures, 10 feeders and 50 local transformers",
    3: "Planner: safety margin and the three simpler methods",
    4: "Surge prediction with LightGBM",
    5: "Streamlit app: map, plan, what-if and approval",
    6: "FastAPI backend and AI agent",
    7: "Tests, README, video and engineer review",
}


class NotBuiltYet(NotImplementedError):  # noqa: N818 - reads as a sentence: raise NotBuiltYet(3, ...)
    """Raised by code that a later build step will write."""

    def __init__(self, step: int, what: str) -> None:
        if step not in BUILD_STEPS:
            raise ValueError(f"There is no build step {step}")
        self.step = step
        self.what = what
        super().__init__(f"Build step {step} ({BUILD_STEPS[step]}): {what} is not written yet.")
