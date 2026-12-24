"""Easy versions made by rule, for the dishes without a hand-written one in ``nem.txt``.

The recipe is the same: only something that is peeled, cut or grated is bought that way. A thing is
only swapped when the steps treat it so, so the steps still fit."""

from __future__ import annotations

import re
from typing import NamedTuple


class Swap(NamedTuple):
    name: str
    ready: str  # its name in varer.txt
    grams: int  # one piece of it
    when: re.Pattern[str] | None


# (ingredient, what is bought, grams per piece, what the steps must say: None for always)
SWAPS = (
    Swap("salat", "salatblanding", 200, None),
    Swap("broccoli", "broccolibuketter", 300, None),
    Swap("løg", "hakkede løg", 100, re.compile(r"\bhak\w*\b[^.]{0,30}\bløg", re.IGNORECASE)),
    Swap(
        "gulerødder",
        "revne gulerødder",
        1,
        re.compile(r"\briv\w*\b[^.]{0,30}gulerød", re.IGNORECASE),
    ),
    Swap("hvidkål", "snittet hvidkål", 800, re.compile(r"\bsnit\w*\b[^.]{0,30}kål", re.IGNORECASE)),
)


def swaps_for(names: dict[str, float], steps: list[str]) -> list[Swap]:
    """The shortcuts that fit a recipe with these ingredients and steps."""
    text = " ".join(steps)
    return [s for s in SWAPS if s.name in names and (s.when is None or s.when.search(text))]
