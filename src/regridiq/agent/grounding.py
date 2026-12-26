"""Check that the agent invented no numbers (build step 6).

The rule: every number in an answer must appear in a tool result, in the question, or among
the fixed facts in the system prompt (the 120 °C and 1.5 times limits). Urdu answers may use
Urdu digits, so those are read as Western digits first.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from regridiq.steps import NotBuiltYet

# Extended Arabic-Indic (Urdu) and Arabic-Indic digits, both mapped to 0-9.
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

FIXED_FACTS: tuple[float, ...] = (120.0, 1.5, 11.0)  # limits, and "11 kV"


def numbers_in(text: str) -> list[float]:
    """Every number written in the text, in order: "wait 12.5 min, then ۲۰" -> [12.5, 20.0]."""
    raise NotBuiltYet(6, "reading numbers out of text")


def numbers_in_results(results: Iterable[Any]) -> set[float]:
    """Every number anywhere inside the tool results (nested dicts and lists)."""
    raise NotBuiltYet(6, "collecting the numbers in tool results")


def invented_numbers(
    answer: str,
    *,
    question: str,
    tool_results: Sequence[Any],
    allowed: Iterable[float] = FIXED_FACTS,
) -> list[float]:
    """Numbers in the answer found nowhere they could have come from.

    A rounded number counts as found: "12 minutes" matches 11.6 from a tool. Step 6 decides
    the rounding rule.
    """
    raise NotBuiltYet(6, "checking the answer for invented numbers")
