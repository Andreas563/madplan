"""Calories and nutrients per person.

The numbers per 100 g come from the stores' own product pages, read by the night's work
(``night.py``), and for raw foods without a label from ``nutrition_raw.py``. What we do not know
is said to be unknown: an ingredient without numbers never counts as nothing.
"""

from __future__ import annotations

import re
import time
from typing import Any

from pydantic import BaseModel

from .catalogue import Catalogue
from .nutrition_raw import RAW
from .recipes import Ingredient, Recipe
from .units import PIECE_GRAMS

Values = dict[str, float]  # per 100 g: kcal, and grams of the others

KEEP = 3600.0
MOST_KEPT = 3000
NEGLIGIBLE = 15  # grams of a spice that may be unknown without the calories being wrong
# What one piece weighs where ``units.PIECE_GRAMS`` says nothing. A piece we cannot weigh is unknown.
_PIECES = {
    "æg": 55, "ananas": 1000, "aubergine": 300, "mango": 300, "pærer": 150, "tomater": 100,
    "hjertesalat": 100, "hvidkål": 1500, "icebergsalat": 400, "kinakål": 700, "knoldselleri": 700,
    "granatæble": 250, "pak choi": 150, "glutenfri burgerboller": 80,
    "majstortillas glutenfri": 30,
}  # fmt: skip
# The part of a whole chicken that is eaten: the rest is bone.
_EATEN = {"hel kylling": (1200, 0.65)}
# Other names for a raw food in the table.
_SAME = {
    "bagekartofler": "kartofler", "løg i tern": "løg", "revet gulerod": "gulerødder",
    "snittet hvidkål": "hvidkål", "broccoli buketter": "broccoli",
}  # fmt: skip
# Dry spices and herbs: a pinch holds nothing worth counting, and a store search for them finds
# other things ("karry" is also a herring salad, "paprika" also crisps).
_SPICES = {
    "paprika", "røget paprika", "karry", "karry (ren krydderiblanding)", "kanel", "kardemomme",
    "spidskommen", "nelliker", "timian", "tørret timian", "oregano", "gurkemeje",
    "stødt koriander", "muskatnød", "allehånde", "rosmarin", "garam masala", "chilipulver",
    "laurbærblade", "kommen", "safran", "stjerneanis", "fennikelfrø", "estragon", "sumak",
}  # fmt: skip
_NOTHING = {"vand", "kogende vand", "isterninger"}

_LABELS = {
    "energi": "kcal", "mættede": "sat", "fedt": "fat", "kulhydrat": "carbs",
    "sukker": "sugar", "protein": "protein", "salt": "salt", "kostfib": "fibre",
}  # fmt: skip
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_KCAL = re.compile(r"(\d+(?:[.,]\d+)*)\s*kcal", re.IGNORECASE)


# Reading the stores' tables ------------------------------------------------------------------


def _number(text: str) -> float | None:
    """A Danish number: "1.246" is a thousand and more, "0,7" is less than one."""
    found = _NUMBER.search(text)
    if not found:
        return None
    digits = found[0]
    if "," in digits:
        digits = digits.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[1-9]\d?(?:\.\d{3})+", digits):
        digits = digits.replace(".", "")
    try:
        return float(digits)
    except ValueError:
        return None


def from_rows(rows: list[tuple[str, str]]) -> Values:
    """(name, value) as printed. Empty when there are no calories, or a number cannot be right."""
    found: Values = {}
    for name, value in rows:
        name, value = str(name).lower(), str(value)
        key = next((k for word, k in _LABELS.items() if word in name), None)
        if key == "kcal":
            kcal = _KCAL.search(value) or _KCAL.search(f"{value} {name}")
            number = _number(kcal[1]) if kcal else None
        else:
            number = _number(value) if key else None
        if key and number is not None and key not in found:
            if not 0 <= number <= (950 if key == "kcal" else 100):
                return {}
            found[key] = number
    return found if "kcal" in found else {}


def from_rema(hit: dict[str, Any]) -> Values:
    return from_rows([(r.get("name"), r.get("value")) for r in hit.get("nutrition_info") or []])


def from_nemlig(data: dict[str, Any]) -> Values:
    for block in data["product"].get("detailDeclaration") or []:
        head = " ".join(map(str, block.get("tableHeader") or [])).lower()
        rows = [tuple(r[:2]) for r in block.get("tableItems") or [] if len(r) > 1]
        if "100" in head and "tilberedt" not in head and (values := from_rows(rows)):
            return values
    return {}


def from_bilka(hit: dict[str, Any]) -> Values:
    for info in hit.get("infos") or []:
        if info.get("code") == "nutritional_100":
            return from_rows([(i.get("title"), i.get("value")) for i in info.get("items") or []])
    return {}


# A dish --------------------------------------------------------------------------------------


class Amounts(BaseModel):
    """One nutrient: per person, and per 100 g of the raw ingredients. None: unknown."""

    person: float | None = None
    per_100g: float | None = None


class Nutrition(BaseModel):
    kcal: int | None = None  # per person
    complete: bool = True  # False: at least so much, some ingredients are unknown
    nutrients: dict[str, Amounts] = {}
    ingredients: dict[str, int | None] = {}  # kcal per person, None: unknown
    unknown: list[str] = []


def grams(ingredient: Ingredient) -> float | None:
    name = ingredient.name.lower()
    if ingredient.unit != "stk":
        return ingredient.amount
    if name in _EATEN:
        weight, eaten = _EATEN[name]
        return ingredient.amount * weight * eaten
    piece = _PIECES.get(name) or PIECE_GRAMS.get(name)
    return ingredient.amount * piece if piece else None


class Table:
    """What 100 g of an ingredient holds: the middle one of the stores' products that are it."""

    def __init__(self, goods: Catalogue | None) -> None:
        self._goods = goods
        self._kept: dict[str, tuple[float, Values]] = {}

    def values(self, ingredient: Ingredient) -> Values:
        name = ingredient.shop_name.lower()
        if name in _NOTHING:
            return dict.fromkeys(_LABELS.values(), 0.0)
        for raw in (name, ingredient.name.lower()):
            if found := RAW.get(_SAME.get(raw, raw)):
                return found
        if self._goods is None:
            return {}
        at, values = self._kept.get(name, (-KEEP, {}))
        if time.monotonic() - at >= KEEP:
            found = sorted(self._goods.nutrition_of(name), key=lambda v: v["kcal"])
            values = found[len(found) // 2] if found else {}
            if len(self._kept) >= MOST_KEPT:  # households can write any name in their recipes
                self._kept.clear()
            self._kept[name] = (time.monotonic(), values)
        return values

    def of(self, recipe: Recipe, left_out: list[str] | None = None) -> Nutrition:
        people = max(recipe.servings, 1)
        sums = dict.fromkeys(_LABELS.values(), 0.0)
        lacking: set[str] = set()
        result = Nutrition()
        weight, known = 0.0, 0
        for i in recipe.ingredients:
            if i.name in (left_out or []):
                continue
            # "g" counts too: the table of raw foods has no spices.
            if i.shop_name.lower() in _SPICES and i.unit != "stk" and i.amount <= NEGLIGIBLE:
                continue
            g, values = grams(i), self.values(i)
            if g is None or not values:
                if i.to_taste or (i.group == "smag" and (g is None or g <= NEGLIGIBLE)):
                    continue
                result.unknown.append(i.name)
                result.ingredients[i.name] = None
                continue
            known += 1
            weight += g
            result.ingredients[i.name] = round(values["kcal"] * g / 100 / people)
            for key in sums:
                if key in values:
                    sums[key] += values[key] * g / 100
                else:
                    lacking.add(key)
        result.complete = not result.unknown
        if known == 0 or len(result.unknown) > known:
            result.complete = False
            return result
        result.kcal = round(sums.pop("kcal") / people / 10) * 10
        for key, total in sums.items():
            if key not in lacking:
                result.nutrients[key] = Amounts(
                    person=round(total / people, 1),
                    per_100g=round(total / weight * 100, 1) if weight else None,
                )
        return result
