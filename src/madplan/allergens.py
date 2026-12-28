"""The EU's 14 allergens (regulation 1169/2011, annex II), read from a recipe's ingredients.

This is a guide for choosing a dish. It cannot see the product that is bought, so the app always
says that the label decides. ``often`` holds what many products of that kind contain, such as
celery in stock. Gluten follows the app's own gluten check, never this table.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import get_args

from pydantic import BaseModel, Field

from . import diet
from .gluten import GlutenStatus, classify
from .profile import Allergen
from .recipes import Ingredient, Recipe

ALLERGENS = list(get_args(Allergen))
# What can be asked for, in the order it is said.
RESTRICTIONS = [*ALLERGENS, *diet.DIETS]

# Looks like an allergen, but is not one.
_NOT = re.compile(
    r"kokos(?:mælk|fløde|smør|nød)\w*|kakaosmør|shea\s?smør|smørbønne\w*|muskatnød\w*|æggeplante\w*|"
    r"mandelkartof\w*|(?:havre|ris)(?:mælk|drik)\w*|smørsalat|mælkesyre\w*|mælkebøtte\w*|"
    r"østershat\w*|kanelsnegl\w*|frost|(?:æble|pære|drue|frugt)most|\bmost\b|\bkost\w*|kompost\w*|"
    r"lakserød\w*|butternut\w*|eggplant"
)
# Nut milk and nut butter hold nuts and no milk.
_PLANT = re.compile(
    r"(mandel|soja|cashew|hasselnødde|jordnødde|peanut)(?:mælk|drik|smør|yoghurt|\s?butter)"
)

# Names of food, and the words of ingredient lists: also Swedish, Norwegian, German and English,
# which stand on shared packs. Too many hits is the safe way to be wrong.
_HAS: dict[str, str] = {
    "krebsdyr": r"reje|krabbe|hummer|krebs|krill|scampi|languster|skaldyr|shrimp|prawn|\bcrab|lobster|"
    r"crustacean|räkor|reker\b",
    "æg": r"\bæg\b|\bægge|\bæggul|(?:høns|hønse|hel|vagtel|frilands|skrabe|spejl|kyllinge|ande|gåse|påske)æg|mayonnaise|\bmayo|"
    r"remoulade|aioli|marengs|\beggs?\b|\bägg|\beier\b|\bvollei|\bægpulver|ovalbumin|lysozym|e1105",
    "fisk": r"laks|torsk|\bsej(?:en)?\b|sejfilet|rødspætte|\btun(?:en)?\b|tunfisk|tunbøf|makrel|sild|ansjos|klipfisk|"
    r"fisk|ørred(?!e\b|e[^r])|\bkuller|kaviar|rogn\b|worcester|helleflynder|havtaske|pangasius|tilapia|sardin|"
    r"\bål(?:en)?\b|fish|salmon|tuna|anchov|\bcod\b",
    "jordnødder": r"jordnød|peanut|satay|jordnöt|erdn[uü]ss|arachi[ds]",
    "soja": r"soja|soya|\bsoy\b|tamari\b|tofu|\bmiso|edamame|gochujang|hoisin|teriyaki|tempeh",
    "mælk": r"mælk|fløde|smør\b|smørr|yoghurt|yogurt|skyr|\bost\b|\w+ost\b|\bost[ei]|feta|mozzarella|"
    r"parmesan|parmigiano|cheddar|emmentaler|gruy[eè]re|ricotta|mascarpone|halloumi|paneer|raclette|"
    r"creme fraiche|crème|vaniljeis|flødeis|kvark|ghee|\bbrie|gouda|manchego|pecorino|\bgrana\b|"
    r"camembert|gorgonzola|valle(?:pulver|protein)?\b|kasein|[ck]asein|laktose|lactose|\bmilk|mjölk|"
    r"\bmelk|milch|\bwhey|\bbutter\b|cheese|\bcream\b|dulce de leche",
    "nødder": r"mandel|mandl|valnød|pistac|hassel|cashew|pekan|pecan|macadamia|paranød|marcipan|"
    r"nougat|praline|(?<!jord)nødder|\bnødd|\bnød\b|pesto|almond|walnut|\bnuts?\b|\bnötter|amandel",
    "selleri": r"selleri|celery|celeriac|selderi",
    "sennep": r"sennep|remoulade|mustard|\bsenap|\bsenf",
    "sesam": r"sesam|tahin|hummus|\bhumus",
    "sulfitter": r"(?<!s)vin(?:en)?\b|balsamico|vineddike|sulfit|sulphit|svovldioxid|\be\s?22[0-8]\b",
    "lupin": r"lupin",
    "bløddyr": r"musling|blæksprut|østers|snegl|calamar|skaldyr|mollus|\bsquid|octopus|mussel|oyster",
}  # fmt: skip
_OFTEN: dict[str, str] = {
    "krebsdyr": r"karrypasta|kimchi",
    "æg": r"gnocchi|lasagneplader|glutenfri(?:t|e)? (?:brød|rugbrød|burgerboller|pølsebrød|pizzabund|kiks)|vaniljeis",
    "fisk": r"kimchi|karrypasta",
    "soja": r"østers|worcester|chokolade|glutenfri(?:t|e)? (?:brød|burgerboller|pølsebrød)|pølse(?!brød)",
    "mælk": r"chokolade|pølse(?!brød)|chorizo|medister|"
    r"glutenfri(?:t|e)? (?:brød|burgerboller|pølsebrød|rasp|kiks|melblanding|butterdej|pizza)",
    "nødder": r"chokolade",
    "selleri": r"bouillon|\bfond\b|karry(?!pasta)|pølse(?!brød)|medister|garam masala",
    "sennep": r"mayonnaise|karry(?!pasta)|garam masala|syltede agurker|barbecue|pølse(?!brød)|wasabi",
    "sesam": r"hoisin",
    "sulfitter": r"rosiner|tørrede|svesker|dadler|eddike|rejer|klipfisk|sauerkraut|surkål",
    "lupin": r"glutenfri(?:t|e)? (?:brød|burgerboller|pølsebrød|melblanding|pizza|pasta)",
}  # fmt: skip
_HAS_RE = {a: re.compile(p) for a, p in _HAS.items()}
_OFTEN_RE = {a: re.compile(p) for a, p in _OFTEN.items()}


class Allergens(BaseModel):
    has: list[str] = Field(description="Følger af ingredienserne.")
    often: list[str] = Field(description="Er tit i den slags varer: læs etiketten.")


def _plain(text: str) -> str:
    return _PLANT.sub(r"\1", _NOT.sub(" ", text.lower()))


def named(text: str) -> set[str]:
    """The allergens and broken diets a text names, for the name or the ingredient list of a
    product. Gluten is left out: only the gluten check decides about that."""
    low = _plain(text)
    found = {a for a, p in _HAS_RE.items() if p.search(low)}
    # Fish and shellfish are only an allergen's words, so the diet hears them from here. The
    # plant words go first, as "plantefløde" is no milk to a vegan.
    own = {a for a, p in _HAS_RE.items() if p.search(_plain(diet._plain(text)))}
    animal = diet.broken(text, bool(own & {"mælk", "æg"}))
    if own & {"fisk", "krebsdyr", "bløddyr"}:
        animal = set(diet.DIETS)
    return found | animal


def often_in(text: str) -> set[str]:
    """What many products of that kind contain."""
    low = _plain(text)
    return {a for a, p in _OFTEN_RE.items() if p.search(low)} | diet.doubtful(text)


@lru_cache(maxsize=4000)
def _of_name(name: str, shop_as: str | None) -> tuple[frozenset[str], frozenset[str]]:
    text = f"{name} {shop_as or ''}"
    has = named(text)
    if classify(shop_as or name).status == GlutenStatus.CONTAINS:
        has.add("gluten")
    return frozenset(has), frozenset(often_in(text) - has)


def of_ingredient(ing: Ingredient) -> tuple[frozenset[str], frozenset[str]]:
    """What an ingredient holds, and what such products often hold. A plan asks for hundreds of
    dishes, so each name is only read once."""
    return _of_name(ing.name, ing.shop_as)


def of(recipe: Recipe) -> Allergens:
    has: set[str] = set()
    often: set[str] = set()
    for ing in recipe.ingredients:
        more, maybe = of_ingredient(ing)
        has |= more
        often |= maybe
    return Allergens(
        has=[a for a in RESTRICTIONS if a in has],
        often=[a for a in RESTRICTIONS if a in often - has],
    )


def conflicts(recipe: Recipe, allergies: list[str]) -> list[str]:
    """The household's allergens that a dish holds. One with any of them is never planned."""
    if not allergies:
        return []
    has = of(recipe).has
    return [a for a in allergies if a in has]
