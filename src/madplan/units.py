"""Amounts and pack sizes.

The household asked for logic like this: if the last person is 50 g short, do not buy one
more whole bag; just eat a little less. ``packs_needed`` does that with a tolerance
(``PlanRules.pack_tolerance``, 15 % by default).
"""

from __future__ import annotations

import math
import re

# Rough weight of one piece, to compare vegetables in grams (kostråd check only).
PIECE_GRAMS: dict[str, float] = {
    "broccoli": 400, "blomkål": 700, "peberfrugt": 150, "løg": 100, "rødløg": 100,
    "squash": 300, "salat": 300, "agurk": 350, "tomater": 100, "avocado": 150, "spidskål": 700,
    "rødkål": 1000, "porrer": 200, "bladselleri": 400, "forårsløg": 100, "æble": 150,
    "æbler": 150, "citron": 100, "lime": 60, "appelsiner": 200, "banan": 120, "pære": 150,
    "klementin": 70, "hvidløg": 10, "chili": 10, "dild": 20, "persille": 20, "rosmarin": 10,
    "purløg": 20, "søde kartofler": 250,
}  # fmt: skip

_SIZE = re.compile(
    r"(?:(?P<count>\d+)\s*[x×]\s*)?(?:ca\.?\s*)?(?P<num>\d+(?:[.,]\d+)?)"
    r"(?:\s*-\s*\d+(?:[.,]\d+)?)?\s*"
    r"(?P<unit>kg|g|gr|l|ltr|liter|dl|cl|ml|stk|stk\.)(?!\w)",
    re.IGNORECASE,
)
_FACTOR = {
    "kg": (1000, "g"), "g": (1, "g"), "gr": (1, "g"), "l": (1000, "ml"), "ltr": (1000, "ml"),
    "liter": (1000, "ml"), "dl": (100, "ml"), "cl": (10, "ml"), "ml": (1, "ml"),
    "stk": (1, "stk"), "stk.": (1, "stk"),
}  # fmt: skip


def parse_size(text: str | None, unit: str | None = None) -> tuple[float, str] | None:
    """Pack size as (amount, unit) in g, ml or stk. "2 x 400 g" is 800 g. None if unknown.

    A range counts as its low end ("700-800 g" is 700 g), so we never plan with food that may
    not be there. "400 g / 240 g" is a can with 240 g drained, so with ``unit`` the lowest counts. ``unit`` picks the matching part when the text has several, as nemlig's
    "4 stk. / ca. 500 g" does; without it, or when none matches, the first part counts.
    """
    sizes = []
    for match in _SIZE.finditer(text or ""):
        factor, found = _FACTOR[match["unit"].lower()]
        amount = float(match["num"].replace(",", ".")) * factor
        if match["count"]:
            amount *= int(match["count"])
        sizes.append((amount, found))
    fitting = [s for s in sizes if s[1] == unit]
    return min(fitting) if fitting else (sizes[0] if sizes else None)


def packs_needed(needed: float, pack: float, tolerance: float) -> int:
    """Whole packs to buy. One pack less when it covers at least (1 - tolerance) of the need."""
    if needed <= 0:
        return 0
    if pack <= 0:
        return 1
    packs = math.ceil(needed / pack - 1e-9)
    if packs > 1 and (packs - 1) * pack >= needed * (1 - tolerance):
        packs -= 1
    return max(packs, 1)


def round_amount(amount: float, unit: str, tolerance: float) -> float:
    """Round a summed amount for the shopping list. Pieces follow the same tolerance rule."""
    if unit == "stk":
        return float(packs_needed(amount, 1, tolerance))
    step = 10 if amount < 500 else 50
    return float(math.ceil(amount / step) * step)


def piece_grams(name: str) -> float | None:
    """What one piece weighs, roughly. The whole name first: "søde kartofler" are no "søde"."""
    name = name.lower()
    return PIECE_GRAMS.get(name) or PIECE_GRAMS.get(name.split()[0].rstrip(","))


def grams(name: str, amount: float, unit: str) -> float:
    """An ingredient's rough weight in grams (ml counts as g)."""
    if unit in ("g", "ml"):
        return amount
    return amount * (piece_grams(name) or 100)


def format_line(name: str, amount: float, unit: str) -> str:
    """A shopping list line in the form handle-mcp reads, e.g. "kartofler 1000 g"."""
    shown = int(amount) if float(amount).is_integer() else round(amount, 1)
    return f"{name} {shown} {unit}"
