"""Ingredients the household never buys, such as coriander ("Undgå").

A dish keeps its place in the plan: the ingredient is left out of it, and is never put on the
shopping list or in a cart. Only when the dish makes no sense without it does the planner leave the
dish out (see ``spoils``).

This is taste, not safety. An allergy (``allergy.py``) still rules out the whole dish, also when the
ingredient with the allergen is one that is left out here: nothing in this module is ever used to
clear a dish or a product.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from typing import TYPE_CHECKING

from .foodwords import found_in

if TYPE_CHECKING:
    from .recipes import Ingredient, Recipe

_MAIN = ("fisk", "fjerkræ", "rødt kød", "bælgfrugter", "æg")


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
    from .rye import TOPPINGS

    found = {i.name for r in all_recipes() for i in r.ingredients}
    return sorted(found | {t.name for t in TOPPINGS})


def hits(word: str) -> list[str]:
    """What a word leaves out, so they can see it and catch a misspelling."""
    return [name for name in known() if found_in(name, [word])]
