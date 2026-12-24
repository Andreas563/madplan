"""Time in the oven is not time in the kitchen: a recipe's ``minutes`` is the work, and
``oven_minutes`` is what its steps say the oven takes."""

from __future__ import annotations

import re

LEAST_WORK = 10  # there is always something to do before it goes in

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÆØÅ])")  # not after "ca."
# "65 °C i midten" is the meat's temperature, not the oven's, so degrees count from 100.
_OVEN = re.compile(r"\b(?:ovn\w*|bag|bager|bages|bagt|bagte)\b|\b[1-9]\d\d ?°C", re.IGNORECASE)
_PAN = re.compile(r"pande|jern", re.IGNORECASE)  # "bag" is also done on a pan
_TIME = re.compile(r"(?:\d+\s*-\s*)?(\d+)?(½)?\s*(min\b|timer\b|time\b)")


def minutes_in_oven(steps: list[str]) -> int:
    """The upper end of every time in a sentence about the oven. 0: the steps do not say."""
    total = 0.0
    for sentence in (s for step in steps for s in _SENTENCE.split(step)):
        if not _OVEN.search(sentence) or (_PAN.search(sentence) and "ovn" not in sentence):
            continue
        for whole, half, unit in _TIME.findall(sentence):
            amount = int(whole or 0) + (0.5 if half else 0)
            total += amount * (1 if unit == "min" else 60)
    return round(total)


def split(minutes: int, steps: list[str]) -> tuple[int, int]:
    """(minutes of work, minutes in the oven). Together they are never more than ``minutes``."""
    oven = min(minutes_in_oven(steps), max(0, minutes - LEAST_WORK))
    return minutes - oven, oven
