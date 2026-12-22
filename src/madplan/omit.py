"""Ingredients the household never buys, such as coriander ("Undgå").

A dish keeps its place in the plan: the ingredient is left out of it, and is never put on the
shopping list or in a cart. Only when the dish makes no sense without it does the planner leave the
dish out (see ``spoils``).

This is taste, not safety. An allergy (``allergy.py``) still rules out the whole dish, also when the
ingredient with the allergen is one that is left out here: nothing in this module is ever used to
clear a dish or a product.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache
from typing import TYPE_CHECKING

from .matching import _stem

if TYPE_CHECKING:
    from .recipes import Ingredient, Recipe

_WORD = re.compile(r"[^\W\d_]+")
# "Korianderfrø" and "chilipulver" are the same food in another form. "Peberfrugt" is not pepper.
_FORMS = (
    r"(?:s|e)?(?:frø|blade?|stilke?|kviste?|pulver|flager?|filet|fileter|fed|knolde?|kerner?|"
    r"stykker|bryst|lår|overlår|vinger|kød|olie|juice|saft|skal|puré|pure|pasta|bundt|skiver?|tern|ringe)"
)
# "Løg" is also "rødløg", and "selleri" is "knoldselleri". These only end like another food.
_OTHER_FOOD = {
    "løg": {"hvidløg", "purløg"},
    "nødder": {"muskatnød"},
    "ærter": {"kikærter", "flækærter"},
    "mælk": {"kokosmælk", "mandelmælk", "sojamælk", "havremælk", "rismælk"},
    "æble": {"granatæble"},
    "smør": {"jordnøddesmør", "kakaosmør", "mandelsmør", "nøddesmør"},
    "ris": {"lakris"},
    "vin": {"svin"},
}
_SAME = {"svampe": ("champignon",), "soja": ("tamari",)}
_MAIN = ("fisk", "fjerkræ", "rødt kød", "bælgfrugter", "æg")


@lru_cache(maxsize=1000)
def _pattern(word: str) -> re.Pattern[str]:
    whole = re.escape(word)
    return re.compile(rf"{whole}{_FORMS}?")


_OTHER_STEMS = {_stem(w): {_stem(o) for o in others} for w, others in _OTHER_FOOD.items()}
_SAME_STEMS = {_stem(w): {_stem(o) for o in others} for w, others in _SAME.items()}


def _is(word: str, token: str) -> bool:
    asked, stem = _stem(word), _stem(token)
    return (
        stem == asked
        or stem in _SAME_STEMS.get(asked, ())
        or _pattern(word).fullmatch(token) is not None
        or (
            len(asked) >= 3
            and (stem.endswith(asked) or token.endswith(word))
            and stem not in _OTHER_STEMS.get(asked, ())
        )
    )


@lru_cache(maxsize=50_000)
def _names(word: str, text: str) -> bool:
    tokens = _WORD.findall(text.lower())
    parts = _WORD.findall(word.lower())
    return bool(parts) and all(any(_is(p, t) for t in tokens) for p in parts)


def found_in(text: str, words: Iterable[str]) -> str | None:
    """The first of ``words`` that ``text`` names."""
    return next((w for w in words if _names(w, text)), None)


def leaves_out(ing: Ingredient, words: Iterable[str]) -> bool:
    return found_in(f"{ing.name} {ing.shop_as or ''}", words) is not None


def left_out(recipe: Recipe, words: list[str]) -> list[str]:
    """The dish's ingredients that are neither bought nor used."""
    return [i.name for i in recipe.ingredients if leaves_out(i, words)] if words else []


def spoils(recipe: Recipe, words: list[str]) -> bool:
    """Whether the dish makes no sense without what is left out: it is named in the dish, it is the
    meat, fish, beans or eggs the dish is about, or the rice, pasta or potatoes it is served with."""
    if not words:
        return False
    if found_in(recipe.name, words) or (recipe.base and found_in(recipe.base, words)):
        return True
    main = [i for i in recipe.ingredients if i.group in _MAIN]
    first = next((i for i in main if i.group == recipe.protein), main[0] if main else None)
    return first is not None and leaves_out(first, words)


@lru_cache(maxsize=1)
def known() -> list[str]:
    """Every ingredient in the app's recipes, to choose from."""
    from .recipes import all_recipes

    return sorted({i.name for r in all_recipes() for i in r.ingredients})


def hits(word: str) -> list[str]:
    """What a word leaves out, so they can see it and catch a misspelling."""
    return [name for name in known() if found_in(name, [word])]
