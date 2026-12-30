"""Check that the agent invented no numbers (build step 6).

The rule: every number in an answer must appear in a tool result, in the question, or among
the fixed facts in the system prompt (the 120 °C and 1.5 times limits). Urdu answers may use
Urdu digits, so those are read as Western digits first.

The rounding rule: a number in the answer is found if some source value, rounded to as many
decimals as the answer writes, gives it. "12 minutes" matches 11.6 and "1.3 times" matches
1.25, but "131 °C" does not match 114.2. A number written with % is also found as a share:
"10%" matches a safety margin of 0.1. Signs are ignored, so "3-5" is read as 3 and 5.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

# Extended Arabic-Indic (Urdu) and Arabic-Indic digits, both mapped to 0-9, and the Arabic
# decimal and thousands marks.
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٬", "01234567890123456789.,")

FIXED_FACTS: tuple[float, ...] = (120.0, 1.5, 11.0)  # limits, and "11 kV"

# 2,407 or 12.5 or 7; a thousands comma needs exactly three digits after it.
_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_TOLERANCE = 1e-9


def numbers_in(text: str) -> list[float]:
    """Every number written in the text, in order: "wait 12.5 min, then ۲۰" -> [12.5, 20.0]."""
    return [float(match.replace(",", "")) for match in _NUMBER.findall(text.translate(DIGITS))]


def numbers_in_results(results: Iterable[Any]) -> set[float]:
    """Every number anywhere inside the tool results (nested dicts and lists), including the
    numbers written inside their sentences."""
    found: set[float] = set()
    stack: list[Any] = list(results)
    while stack:
        item = stack.pop()
        if isinstance(item, bool):  # True is an int to Python, but not a number to quote
            continue
        if isinstance(item, int | float):
            found.add(abs(float(item)))
        elif isinstance(item, str):
            found.update(numbers_in(item))
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list | tuple | set):
            stack.extend(item)
    return found


def invented_numbers(
    answer: str,
    *,
    question: str,
    tool_results: Sequence[Any],
    allowed: Iterable[float] = FIXED_FACTS,
) -> list[float]:
    """Numbers in the answer found nowhere they could have come from, in order."""
    sources = numbers_in_results(tool_results) | set(numbers_in(question)) | set(allowed)
    shares = {value * 100 for value in sources}
    text = answer.translate(DIGITS)
    invented = []
    for match in _NUMBER.finditer(text):
        written = match.group()
        number = float(written.replace(",", ""))
        decimals = len(written.partition(".")[2])
        is_percent = text[match.end() : match.end() + 2].lstrip().startswith("%")
        candidates = sources | shares if is_percent else sources
        if not any(_rounds_to(value, number, decimals) for value in candidates):
            invented.append(number)
    return invented


def _rounds_to(value: float, written: float, decimals: int) -> bool:
    """True if value, rounded to decimals places, could be written as written."""
    return abs(value - written) <= 0.5 * 10.0**-decimals + _TOLERANCE
