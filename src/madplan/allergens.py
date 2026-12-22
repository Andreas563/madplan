"""The EU's 14 allergens (regulation 1169/2011, annex II), read from a recipe's ingredients.

This is a guide for choosing a dish. It cannot see the product that is bought, so the app always
says that the label decides. ``often`` holds what many products of that kind contain, such as
celery in stock. Gluten follows the app's own gluten check, never this table.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from .gluten import GlutenStatus, classify
from .recipes import Recipe

ALLERGENS = [
    "gluten", "krebsdyr", "æg", "fisk", "jordnødder", "soja", "mælk", "nødder", "selleri",
    "sennep", "sesam", "sulfitter", "lupin", "bløddyr",
]  # fmt: skip

# Looks like an allergen, but is not one.
_NOT = re.compile(
    r"kokosmælk|kokosfløde|kakaosmør|smørbønne|muskatnød\w*|kokosnød\w*|æggeplante|mandelkartof\w*|"
    r"(?:havre|ris)(?:mælk|drik)|smørsalat"
)
# Nut milk and nut butter hold nuts and no milk.
_PLANT = re.compile(r"(mandel|soja|cashew|hasselnødde|jordnødde|peanut)(?:mælk|drik|smør|yoghurt)")

_HAS: dict[str, str] = {
    "krebsdyr": r"reje|krabbe|hummer|krebs|scampi|languster",
    "æg": r"\bæg\b|\bæggeb|\bæggeh|mayonnaise|remoulade|aioli|marengs",
    "fisk": r"laks|torsk|\bsej\b|sejfilet|rødspætte|\btun\b|tunbøf|makrel|sild|ansjos|klipfisk|fisk|"
    r"ørred|kuller|kaviar|rogn|worcester",
    "jordnødder": r"jordnød|peanut|satay",
    "soja": r"soja|soya|tamari\b|tofu|miso|edamame|gochujang|hoisin|teriyaki|tempeh",
    "mælk": r"mælk|fløde|smør\b|yoghurt|skyr|\bost\b|\w+ost\b|\bost\s|feta|mozzarella|parmesan|cheddar|"
    r"emmentaler|ricotta|mascarpone|halloumi|paneer|raclette|creme fraiche|vaniljeis|kvark|ghee|"
    r"brie|gouda|manchego|pecorino|grana",
    "nødder": r"mandel|mandler|valnød|pistacie|hasselnød|cashew|pekan|macadamia|paranød|marcipan|nougat|"
    r"\bnødder|pesto",
    "selleri": r"selleri",
    "sennep": r"sennep|remoulade",
    "sesam": r"sesam|tahin|hummus",
    "sulfitter": r"\w*vin\b|balsamico|vineddike",
    "lupin": r"lupin",
    "bløddyr": r"musling|blæksprutte|østers|snegl|kammusling",
}  # fmt: skip
_OFTEN: dict[str, str] = {
    "krebsdyr": r"karrypasta|kimchi",
    "æg": r"gnocchi|glutenfri(?:t|e)? (?:brød|rugbrød|burgerboller|pølsebrød|pizzabund|kiks)|vaniljeis",
    "fisk": r"kimchi|karrypasta",
    "soja": r"østers|worcester|chokolade|glutenfri(?:t|e)? (?:brød|burgerboller|pølsebrød)|pølse(?!brød)",
    "mælk": r"chokolade|pølse(?!brød)|chorizo|medister|"
    r"glutenfri(?:t|e)? (?:brød|burgerboller|pølsebrød|rasp|kiks|melblanding|butterdej)",
    "nødder": r"chokolade",
    "selleri": r"bouillon|\bfond\b|karry(?!pasta)|pølse(?!brød)|medister|garam masala",
    "sennep": r"mayonnaise|karry(?!pasta)|garam masala|syltede agurker|barbecue|pølse(?!brød)|wasabi",
    "sesam": r"hoisin",
    "sulfitter": r"rosiner|tørrede|svesker|dadler|eddike|rejer|klipfisk|sauerkraut|surkål",
    "lupin": r"glutenfri(?:t|e)? (?:brød|burgerboller|pølsebrød|melblanding|pizzabund|pasta)",
}  # fmt: skip
_HAS_RE = {a: re.compile(p) for a, p in _HAS.items()}
_OFTEN_RE = {a: re.compile(p) for a, p in _OFTEN.items()}


class Allergens(BaseModel):
    has: list[str] = Field(description="Følger af ingredienserne.")
    often: list[str] = Field(description="Er tit i den slags varer: læs etiketten.")


def of(recipe: Recipe) -> Allergens:
    has: set[str] = set()
    often: set[str] = set()
    for ing in recipe.ingredients:
        if classify(ing.shop_name).status == GlutenStatus.CONTAINS:
            has.add("gluten")
        text = _PLANT.sub(r"\1", _NOT.sub(" ", f"{ing.name} {ing.shop_as or ''}".lower()))
        has |= {a for a, p in _HAS_RE.items() if p.search(text)}
        often |= {a for a, p in _OFTEN_RE.items() if p.search(text)}
    return Allergens(
        has=[a for a in ALLERGENS if a in has],
        often=[a for a in ALLERGENS if a in often - has],
    )
