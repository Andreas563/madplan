"""Vegetarian and vegan food, read from names and ingredient lists.

A diet is checked like an allergy: ``"vegetar"`` or ``"vegansk"`` among the household's
restrictions means "nothing that breaks this diet". So plans, offers, the shop and the cart all
go through the same check. Too many hits is the safe way to be wrong.
"""

from __future__ import annotations

import re

# From the mildest to the strictest.
DIETS = ("pescetar", "vegetar", "vegansk")
NO_FISH = ("vegetar", "vegansk")
# What the app says is in the food.
CALLED = {"pescetar": "kød", "vegetar": "kød eller fisk", "vegansk": "noget fra dyr"}

# "Plantefars", "sojapølse" and "grøntsagsbouillon" are not from animals. Only the word itself is
# taken out, so "grøntsagssuppe med kylling" still names the chicken.
_PLANTS = re.compile(
    r"\b(?:plante|soja|tofu|seitan|ærte|vegetar|vegan|veggie|grøntsags?|grønsags?|svampe|bønne|linse|kikærte)"
    r"[\w-]*"
)
# "Vegansk bacon": the word after the claim is a copy of the real thing.
_COPY = re.compile(r"\b(?:vegansk|vegetarisk)(?:e|es)?\s+[^\s,.;()]+")
# Looks like meat or fish, and is not.
_NOT_MEAT = re.compile(
    r"(?:frugt|kokos|tomat|avocado|græskar|mango)kød\w*|kødfri\w*|okse(?:hjerte)?tomat\w*|okseøje\w*|"
    r"bøftomat\w*|gåsebær\w*|gåsefod\w*|kanelsnegl\w*|østershat\w*"
)
_MEAT = re.compile(
    r"kød|meat\b|\bokse|\w+okse\b|\bbeef|nötkött|\bkött|kalv|\bsvine|\bsvin\b|gris|\bpork|fläsk|flæsk|"
    r"kylling|kyckling|chicken|høne|høns(?!eæg)|poulard|kalkun|turkey|\bandebryst|andelår|andesteg|andeconfit|"
    r"andefedt|\bberberi|gås|\blam\b|lamme|\blamb\b|vildt|hjort|rådyr|fasan|kanin|struds|bacon|skinke|\bham\b|"
    r"salami|chorizo|pepperoni|pølse(?!brød)|medister|frikadelle|\bfars\b|\w+fars\b|farsbrød|bøf|mørbrad|"
    r"kotelet|schnitzel|culotte|cuvette|ribben|ribeye|entrec[oô]te|steak|roast|\w*steg(?:en)?\b|nakkefilet|"
    r"inderfilet|leverpostej|\blever\b|\bpat[eé]\b|kebab|gyros|nugget|mortadella|serrano|prosciutto|pancetta|"
    r"speck|spæk|hamburgerryg|spareribs|\bribs\b|wiener|bratwurst|sausage|merguez|guanciale|"
    r"lardon|bresaola|nduja|foie gras|magret|escargot|blodpudding|\btalg\b|svinefedt|fedtegrever|\blard\b|animalsk|gelatin|husblas|isinglass|karmin|carmin|"
    r"\be\s?(?:120|441|542|904)\b|shellac|osteløbe|parmesan|parmigiano|grana padano|pecorino|sardel"
)
# Fish cakes and tuna steak are no meat. "Lakseskinke" is pork, so only these endings count.
_FISH_FOOD = re.compile(
    r"\b(?:fiske?|lakse?|torske?|tun|reje|sej|ørred|krabbe|muslinge|hummer)\w*?"
    r"(?:frikadelle|fars|bøf|steak|pølse|kød)\w*|\bsardel\w*"
)
_ANIMAL = re.compile(
    r"honning(?!melon)|\bhoney|bivoks|bipollen|royal jelly|lanolin|\be\s?(?:90[14]|966|1105)\b"
)
# May come from an animal, and a text seldom says which.
_MAYBE_MEAT = re.compile(
    r"\bost\b|\w+ost\b|\bost[ei]|mozzarella|cheddar|emmentaler|gruy|gouda|havarti|cheese|bouillon|\bfond\b|"
    r"\be\s?(?:47\d|48\d|49[0-5]|570|572|920|627|631|635)\b|mono-? (?:og|och) di-?gl[yi]cerid|f[ea]dtsyr|fettsyr|kimchi|karrypasta|pesto|vingummi|skumfidus|marshmallow"
)
_MAYBE_ANIMAL = re.compile(r"vitamin d|d-?vitamin|\bd3\b|\b(?:vin|øl|cider)\b|\w+vin\b|margarine")
_RENNET_FREE = re.compile(r"(?:mikrobiel|vegetabilsk)\w*\s+(?:oste)?løbe")


def _plain(text: str) -> str:
    return _NOT_MEAT.sub(" ", _PLANTS.sub(" ", _COPY.sub(" ", text.lower())))


def claimed(text: str) -> set[str]:
    """The diets a product's name or mark says it follows."""
    low = text.lower()
    if re.search(r"\bvegan(?:sk|ske)?\b", low):
        return set(DIETS)
    return {"vegetar", "pescetar"} if re.search(r"\bvegetar(?:isk|iske)?\b", low) else set()


def broken(text: str, dairy_or_egg: bool) -> set[str]:
    """The diets a text surely breaks. ``dairy_or_egg``: it names milk or egg."""
    low = _plain(text)
    if _MEAT.search(_FISH_FOOD.sub(" ", low)):
        return set(DIETS)
    if _MEAT.search(low):  # only fish
        return set(NO_FISH)
    return {"vegansk"} if dairy_or_egg or _ANIMAL.search(low) else set()


def doubtful(text: str) -> set[str]:
    """The diets a text may break."""
    low = _RENNET_FREE.sub(" ", text.lower())
    plain = _plain(low)
    if _MAYBE_MEAT.search(plain) and not _RENNET_FREE.search(text.lower()):
        return set(DIETS)
    return {"vegansk"} if _MAYBE_ANIMAL.search(plain) else set()
