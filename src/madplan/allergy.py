"""The household's other allergens on a store's product, on top of the gluten check.

``rate`` starts from the gluten verdict and can only make it stricter, so nothing with gluten can
pass because of what is chosen here. With no allergies it is the gluten verdict, untouched.

A product is left out when its name or ingredient list names the allergen. It is only fine when
the store's whole ingredient list is free of it, or when it is one plain food with nothing added.
Everything else, also "kan indeholde spor af", asks for the label. The household's yes to traces
is about gluten, so it does not count here.

What the household is allergic to is private: never log it, and never send it anywhere.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from . import diet
from .allergens import RESTRICTIONS, named, often_in
from .gluten import (
    GlutenStatus,
    GlutenVerdict,
    classify,
    classify_product,
    is_plain_food,
    labelled_gluten_free,
    product_key,
    rate_product,
    whole_list,
)
from .ingredients import split_warnings
from .profile import Profile

# "Uden mælk", "mælkefri" and "fri for nødder" name what is not there. They never clear a product
# by themselves, as "uden æg, mælk" can be read in two ways.
_CLAIM = re.compile(
    r"\b(?:uden|fri for|free from|indeholder ikke|u\.)\s+[^\s,.;]+|\b(?!lakto)\w+(?:fri|frit|frie)\b"
)


_ORDINARY = "I har valgt almindelige varer."


class Found(NamedTuple):
    has: list[str]
    unsure: list[str]
    declared: bool = False  # it rests on the store's ingredient list


def _in_order(found: set[str]) -> list[str]:
    return [a for a in RESTRICTIONS if a in found]


def check(product: dict[str, Any], allergies: list[str]) -> Found:
    """Which of ``allergies`` a product holds, and which the store does not settle."""
    asked = set(allergies) - {"gluten"}  # the gluten check has decided about that
    if not asked:
        return Found([], [])
    label = " ".join(str(product.get(k) or "") for k in ("name", "size", "brand")).lower()
    body, warnings = split_warnings(product.get("declaration"))
    in_label, in_list = named(_CLAIM.sub(" ", label)), named(_CLAIM.sub(" ", body))
    has = asked & (in_label | in_list)
    whole = whole_list(product.get("declaration"))
    # "Kan indeholde spor af mælk" does not make a food less vegan.
    maybe = (named(warnings) - set(diet.DIETS)) | (
        (named(label) | named(body)) - in_label - in_list
    )
    if not whole:
        maybe |= often_in(label) if is_plain_food(product) else asked
    maybe -= diet.claimed(label)
    # Wine nearly always has sulfites, also when a short list leaves them out.
    shelf = f"{product.get('category') or ''} {product.get('aisle') or ''} {label}"
    if _WINE.search(shelf) and "sulfitter" in asked:
        maybe.add("sulfitter")
    if wanted := asked & set(diet.DIETS):
        maybe |= _diet_doubt(product, label, body, wanted, whole)
    return Found(_in_order(has), _in_order((asked & maybe) - has), bool(has & in_list) or whole)


_WINE = re.compile(
    r"> vin\b|\b(?:rød|hvid|rosé)?vin\b(?! og spiritus)|champagne|mousserende", re.IGNORECASE
)

# Shelves where a plain name says too little: "Culotte", "Rullet".
_MEAT_SHELF = re.compile(r"\bkød|fisk|fjerkræ|slagter|pålæg|delikatess|skaldyr", re.IGNORECASE)
_LAND_SHELF = re.compile(r"\bkød|fjerkræ|slagter|pålæg|delikatess", re.IGNORECASE)


def _diet_doubt(
    product: dict[str, Any], label: str, body: str, wanted: set[str], whole: bool
) -> set[str]:
    """What the diets need on top of the allergy rules. A mark such as "vegansk" settles it,
    unless the list itself says otherwise (that is in ``has`` already)."""
    marks = " ".join(map(str, product.get("labels") or []))
    clear = diet.claimed(f"{label} {marks}")
    doubt = diet.doubtful(f"{label} {body}") & wanted
    shelf = f"{product.get('category') or ''} {product.get('aisle') or ''}"
    if not whole and _MEAT_SHELF.search(shelf):
        doubt |= wanted if _LAND_SHELF.search(shelf) else wanted - {"pescetar"}
    return doubt - clear


def words(allergens: list[str]) -> str:
    """ "mælk, æg og nødder"."""
    said = [diet.CALLED.get(a, a) for a in allergens]
    return " og ".join(filter(None, [", ".join(said[:-1]), *said[-1:]]))


def _ordinary(product: dict[str, Any]) -> GlutenVerdict:
    """For a household where nobody avoids gluten. Says nothing about the gluten in it."""
    return GlutenVerdict(
        status=GlutenStatus.SAFE, reason=_ORDINARY,
        mixed=classify_product(product).status != GlutenStatus.SAFE,
    )  # fmt: skip


def name_verdict(name: str, profile: Profile) -> GlutenVerdict:
    """``rate`` for a good we only have the name of."""
    return _ordinary({"name": name}) if profile.ordinary else classify(name)


def second_best(
    wanted: str, product: dict[str, Any], verdict: GlutenVerdict, profile: Profile
) -> bool:
    """Whether another product goes before this one: when there is a doubt, and for ordinary goods
    when something is added to plain food, or it is a costly gluten-free one nobody asked for."""
    if verdict.status != GlutenStatus.SAFE:
        return True
    if profile.gluten_free:
        return False
    if classify(wanted).status == GlutenStatus.SAFE:
        return verdict.mixed
    label = f"{product.get('name')} {product.get('size')}".lower()
    return labelled_gluten_free(product) or "glutenfri" in label


def rate(
    store: str, product: dict[str, Any], profile: Profile, only_known: bool = False
) -> GlutenVerdict:
    """The verdict on a product for this household. ``only_known``: leave out what surely holds
    an allergen, and keep quiet about the rest. For lists of offers, where no ingredient list has
    been read yet. What is put in a cart is always checked fully."""
    verdict = _ordinary(product) if profile.ordinary else (
        rate_product(store, product, profile.approvals())
    )  # fmt: skip
    allergies = profile.allergies()
    needs = set(allergies) | (set() if profile.ordinary else {"gluten"})
    # Open Food Facts may only rule a product out, never approve it.
    said = [a for a in product.get("off") or [] if a in needs]
    if said and verdict.status != GlutenStatus.CONTAINS:
        return verdict.model_copy(update={
            "status": GlutenStatus.CONTAINS, "allergens": [a for a in said if a != "gluten"],
            "names": None, "declared": False,
            "reason": f"Indeholder {words(said)} ifølge Open Food Facts.",
        })  # fmt: skip
    if not allergies or verdict.status == GlutenStatus.CONTAINS:
        return verdict
    key = product_key(store, str(product.get("id")))
    checked = profile.checked_for(key)
    found = check(product, allergies)
    if found.has:
        where = " ifølge butikkens varedeklaration" if found.declared else ""
        return verdict.model_copy(update={
            "status": GlutenStatus.CONTAINS, "allergens": found.has, "names": None,
            "reason": f"Indeholder {words(found.has)}{where}.", "declared": found.declared,
            "withdrawn": set(found.has) <= checked,
        })  # fmt: skip
    unsure = [a for a in found.unsure if a not in checked]
    if "gluten" in allergies and verdict.trace and "gluten" not in checked:
        unsure = ["gluten", *unsure]
    if not unsure or (only_known and not set(unsure) & set(diet.DIETS)):
        return verdict
    return verdict.model_copy(update={
        "status": GlutenStatus.UNCERTAIN, "allergens": unsure,
        "reason": f"{verdict.reason} Tjek også for {words(unsure)}."
        if verdict.status == GlutenStatus.UNCERTAIN
        else f"Tjek etiketten for {words(unsure)}.",
    })  # fmt: skip
