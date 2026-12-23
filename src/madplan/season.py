"""How well a dish fits the time of year in Denmark: stews in the winter, salads in the summer.

A preference only, from what is in season here and from the kind of dish. What is the same all year
(onions, rice, tinned tomatoes, frozen peas, spices) says nothing, and so does a dish we know
nothing about."""

from __future__ import annotations

import re
from datetime import date
from functools import lru_cache

from . import foodwords
from .recipes import Recipe

# How much it is the time for warm, slow food (1) or light, cold food (-1), by month.
_WARM = (1, 1, 0.6, 0, -0.5, -1, -1, -0.8, 0, 0.6, 1, 1)

# The kind of dish: 1 belongs to the winter, -1 to the summer. The rest are for all year.
_KINDS = {
    "gryderet": 0.6, "suppe": 0.7, "risotto": 0.4, "ovnret": 0.3,
    "grill": -1.0, "salat": -0.8, "koldt": -0.6, "tacos": -0.3, "skål": -0.3,
}  # fmt: skip
# Words in a name or tag. They go before the kind: a cold soup is for the summer.
_COLD = {"kold", "koldt", "kolde", "sommer", "gazpacho"}
_GRILL = re.compile(r"^grill|grillet$")
_SIMMERED = re.compile(r"^(simre|brais|langtids)|(gullasch|gryde|gryderet|stuvning|ragout)$")
_SOUP = re.compile(r"suppe[nr]?$")
_SALAD = re.compile(r"salat(en|er)?$")

# What is grown here: the first and the last month it is in season, and how much it says.
_SEASONS: dict[str, tuple[int, int, float]] = {
    "asparges": (5, 6, 1), "rabarber": (4, 6, 1), "nye kartofler": (5, 7, 1),
    "radiser": (4, 9, 0.7), "jordbær": (6, 7, 1), "hindbær": (6, 9, 0.7),
    "sukkerærter": (6, 8, 0.7), "sugarsnaps": (6, 8, 0.5), "salat": (5, 9, 0.7),
    "agurk": (5, 9, 0.7), "tomat": (6, 9, 0.8), "squash": (6, 9, 0.7),
    "aubergine": (7, 9, 0.6), "peberfrugt": (7, 10, 0.4), "majskolbe": (8, 9, 1),
    "grønne bønner": (7, 9, 0.6), "spidskål": (5, 10, 0.6), "spinat": (5, 10, 0.3),
    "blomkål": (6, 10, 0.4), "broccoli": (6, 10, 0.3), "kantareller": (7, 10, 1),
    "æble": (8, 12, 0.3), "pære": (8, 12, 0.4), "græskar": (9, 12, 1),
    "søde kartofler": (9, 2, 0.4), "pastinak": (9, 4, 0.8), "persillerod": (9, 4, 0.8),
    "knoldselleri": (9, 4, 0.8), "jordskokker": (10, 4, 1), "rødbeder": (8, 4, 0.7),
    "porre": (8, 4, 0.5), "hvidkål": (9, 4, 0.5), "rødkål": (9, 3, 0.9),
    "savojkål": (9, 3, 0.9), "rosenkål": (10, 3, 1), "grønkål": (10, 3, 1),
    "surkål": (10, 3, 0.8), "appelsin": (11, 3, 0.5), "svesker": (10, 2, 0.6),
}  # fmt: skip
# Kept food is the same all year, and so is one part of a plant used as a spice.
_KEPT = re.compile(
    r"^(hakkede|flåede|syltede|tørrede|soltørrede|frosne|frost|dåse\w*|dåse|henkogte)$"
    r"|puré$|pure$|ketchup$|juice$|saft$|sauce$|marmelade$|eddike$|skal$"
)


@lru_cache(maxsize=4096)
def _season(name: str) -> tuple[int, int, float] | None:
    if any(_KEPT.search(w) for w in re.findall(r"\w+", name.lower())):
        return None
    word = foodwords.found_in(name, _SEASONS)
    return _SEASONS[word] if word else None


def _in_season(first: int, last: int, month: int) -> int:
    """1 in the season, 0 the month before and after, else -1."""
    length = (last - first) % 12
    into = (month - first) % 12
    return 1 if into <= length else 0 if into in (length + 1, 11) else -1


def _kind(recipe: Recipe) -> float:
    # "Laks med kold sauce" is no cold dish: what comes after "med" is only what goes with it.
    main = re.split(r"\b(?:med|og|i)\b", recipe.name.lower())[0]
    words = re.findall(r"\w+", main)
    tags = {t.lower() for t in recipe.tags}
    if _COLD & (tags | set(words)):
        return -1.0
    if recipe.dish != "grill" and any(_GRILL.search(w) for w in words):
        return _KINDS["grill"]
    if recipe.dish:
        return _KINDS.get(recipe.dish, 0.0)
    # Their own recipes do not say what kind they are.
    for pattern, kind in ((_SOUP, "suppe"), (_SIMMERED, "gryderet"), (_SALAD, "salat")):
        if any(pattern.search(w) for w in words):
            return _KINDS[kind]
    return 0.0


def fit(recipe: Recipe, day: date) -> float:
    """From -1 (out of season) to 1 (the season for it). 0: any time, or we do not know."""
    grown = [s for i in recipe.ingredients if not i.pantry and (s := _season(i.name))]
    said = sum(w * _in_season(a, b, day.month) for a, b, w in grown)
    # One thing alone says less than two that agree.
    plants = said / max(1.5, sum(w for *_, w in grown)) if grown else 0.0
    return max(-1.0, min(1.0, 0.8 * _kind(recipe) * _WARM[day.month - 1] + 0.6 * plants))
