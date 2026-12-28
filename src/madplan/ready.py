"""Dinners that are a ready meal from the store, for as many days as the household asks for.

The dish is made from one product in the night's catalogue, and the plan keeps what it needs of it
(``Recipe.ready``, ``WeekPlan.ready``). So an old plan can be read when the store no longer sells
it. The list asks for the meal by name, and ``WeekPlan.picks`` for exactly that product in the store
it was chosen in. The other stores find their own, and every product goes through the full check in
``basket.py`` as usual.

What the app suggests must be sure: gluten-free, and without their allergies. ``menus.meals`` finds
them. What the household chooses itself may also be one where the label must be read.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from . import sides
from .gluten import GlutenStatus, classify
from .recipes import Ingredient, Protein, ReadyMeal, Recipe
from .units import parse_size

PREFIX = "faerdig"
SERVING = 400  # g or ml of a pack that is for more than one
ONE = (250, 600)  # a pack of this size is for one

# What is dinner by itself. "Kødboller" and "hamburgerryg" are ready to eat, but no meal.
_MEAL = re.compile(
    r"suppe|pizza|gryde|masala|curry|karry|panang|lasagne|bolognese|carbonara|stroganoff|bou?rgui?gnon"
    r"|chili (?:con|sin)|gullasch|biksemad|thaibox|butter chicken|korma|teriyaki|sweet & sour|wok"
    r"|risret|risotto|paella|nudler med|pasta med|tærte|quiche|omelet|asparges|moussaka|middagsret"
    r"|med (?:ris|kartof|mos|pasta|nudler)|m\. (?:ris|kartof|mos|pasta|nudler|jasminris)|ovnret"
)
_NO_MEAL = re.compile(
    r"hyldebær|(?<!rod)frugtsuppe|fyld|a la mande|dessert|bouillon|fond\b|bund|sauce$|krydderi|dej\b"
)
_PROTEIN: tuple[tuple[Protein, re.Pattern[str]], ...] = (
    ("fisk", re.compile(r"fisk|laks|torsk|reje|hummer|tun\b|\bsej\b|skaldyr|muslinge")),
    ("fjerkræ", re.compile(r"kylling|chicken|høns|\band\b|kalkun")),
    (
        "rødt kød",
        re.compile(
            r"okse|gris|svin|kalv|\bkød|beef|beuf|boeuf|bolognese|salam|pepperoni|skinke|bacon"
            r"|con carne|lasagne|gullasch|mørbrad|biksemad|pølse|lam\b|pork"
        ),
    ),
    ("bælgfrugter", re.compile(r"linse|kikært|bønne|falafel|sin carne|soja|vegan|vegetar")),
)


def is_ready(recipe_id: str) -> bool:
    return recipe_id.startswith(f"{PREFIX}.")


def is_meal(product: Mapping[str, Any]) -> bool:
    """Whether the app may suggest it as a dinner."""
    text = f"{product['name']} {product['size'] or ''}".lower()
    size = parse_size(product["size"])
    enough = size is not None and (size[1] == "stk" or size[0] >= ONE[0])
    return enough and bool(_MEAL.search(text)) and not _NO_MEAL.search(product["name"].lower())


def _protein(product: Mapping[str, Any]) -> Protein:
    """What the day counts as: by the name, else by the ingredient list."""
    for text in (product["name"], product.get("declaration") or ""):
        for protein, words in _PROTEIN:
            if words.search(text.lower()):
                return protein
    return "æg og mejeri"


def meal_of(product: Mapping[str, Any], title: str, brand: str | None, offer: bool) -> ReadyMeal:
    return ReadyMeal(
        store=product["store"], id=str(product["id"]), name=title[:100], brand=(brand or "")[:60] or None,
        size=(product["size"] or "")[:200] or None, price=str(product["price"]),
        offer_text=((product["offer_text"] or "")[:200] or None) if offer else None,
        protein=_protein(product), needs=sides.needed(product["name"], product.get("declaration")),
    )  # fmt: skip


def recipe_id(meal: ReadyMeal) -> str:
    return f"{PREFIX}.{meal.store}.{meal.id}"


def recipe_of(meal: ReadyMeal) -> Recipe:
    """The dish: the meal is all there is in it."""
    name = meal.name
    if classify(name).status == GlutenStatus.CONTAINS:  # "lasagne": the other stores must know
        name = f"glutenfri {name[:1].lower()}{name[1:]}"
    amount, unit = parse_size(meal.size) or (1.0, "stk")
    if unit == "stk":
        amount = 1.0
    elif amount > ONE[1] or amount < ONE[0]:
        amount = SERVING
    soup = "suppe" in meal.name.lower()
    return Recipe(
        id=recipe_id(meal), name=meal.name, minutes=10 if soup else 20, protein=meal.protein,
        # Not counted as so much meat or fish: nobody can tell how much there is in it.
        ingredients=[Ingredient(name=name, amount=4 * amount, unit=unit, group="stivelse")],
        steps=["Varm retten, som der står på pakken."],
        tags=["færdigret"], dish="suppe" if soup else "færdigret", ready=meal,
    )  # fmt: skip


def offer_of(recipe: Recipe) -> dict[str, Any] | None:
    """What the plan says of a meal on offer."""
    m = recipe.ready
    if m is None or not m.offer_text:
        return None
    return {
        "ingredient": recipe.ingredients[0].name, "store": m.store, "product": m.name,
        "price": m.price, "offer_text": m.offer_text, "brand": m.brand,
    }  # fmt: skip
