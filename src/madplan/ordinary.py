"""Ordinary goods for a household where nobody avoids gluten.

Every recipe is written gluten-free, and that is what a household gets until it has said that it
does not need it (``Profile.ordinary``). Then the dishes are read here with the ordinary goods
instead: pasta for gluten-free pasta. Only the reading changes: plans, own recipes and saved
choices keep the gluten-free words, so everything is gluten-free again the moment someone in the
household must avoid it.

Nothing here may be used without asking the profile first.
"""

from __future__ import annotations

import re
from functools import lru_cache

from .profile import Profile
from .recipes import Ingredient, Recipe, find

# What the gluten-free kind stands for, where it is not just the word "glutenfri" less.
_TERMS = (
    (re.compile(r"\btamari\b(?:\s*\(glutenfri soja\))?(?:\s+glutenfri)?", re.IGNORECASE), "sojasauce"),
    (re.compile(r"\b(?:glutenfri\s+)?melblanding(en)?\b", re.IGNORECASE), "hvedemel"),
)  # fmt: skip
# "mærket glutenfrit." stays, as there is no food after it.
_WORD = re.compile(
    r"\bglutenfri(?:t|e)?\s+(?=[^\W\d_])|(?<=majstortillas)\s+glutenfri\b", re.IGNORECASE
)
# Only about keeping gluten away: "(egen brødrister eller pose)".
_ASIDE = re.compile(r"\s*\((?=[^)]*(?:egen brødrister|ikke almindelig))[^)]*\)", re.IGNORECASE)
_REMINDER = re.compile(r"\s*🌾 (?:Skal være glutenfri|Trinnet nævner)[^🌾]*$")


def term(text: str) -> str:
    """ "glutenfri pasta" is "pasta", and "tamari glutenfri" is "sojasauce"."""
    out = _ASIDE.sub("", _REMINDER.sub("", text))
    for pattern, word in _TERMS:
        out = pattern.sub(word, out)
    out = _WORD.sub("", out)
    return out[:1].upper() + out[1:] if text[:1].isupper() else out


def _guide(text: str) -> str:
    return "\n".join(term(ln) for ln in text.split("\n") if not ln.startswith("🌾"))


def _ingredient(ing: Ingredient) -> Ingredient:
    shop_as = term(ing.shop_as) if ing.shop_as else None
    return ing.model_copy(update={"name": term(ing.name), "shop_as": shop_as})


def _read(recipe: Recipe) -> Recipe:
    return recipe.model_copy(update={
        "name": term(recipe.name), "about": recipe.about and term(recipe.about),
        "ingredients": [_ingredient(i) for i in recipe.ingredients],
        "steps": [term(s) for s in recipe.steps], "guides": [_guide(g) for g in recipe.guides],
        "leftovers_guide": recipe.leftovers_guide and _guide(recipe.leftovers_guide),
    })  # fmt: skip


@lru_cache(maxsize=2000)
def _built_in(recipe_id: str) -> Recipe | None:
    recipe = find(recipe_id)
    return _read(recipe) if recipe else None


def dish(recipe: Recipe, profile: Profile) -> Recipe:
    """The recipe as this household cooks it."""
    if not profile.ordinary:
        return recipe
    kept = None if recipe.own else _built_in(recipe.id)
    return kept if kept and find(recipe.id) is recipe else _read(recipe)


def find_dish(recipe_id: str, extra: list[Recipe] | None, profile: Profile) -> Recipe | None:
    recipe = find(recipe_id, extra)
    return dish(recipe, profile) if recipe else None
