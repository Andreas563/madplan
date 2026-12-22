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

from .allergens import ALLERGENS, named, often_in
from .gluten import (
    GlutenStatus,
    GlutenVerdict,
    is_plain_food,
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


class Found(NamedTuple):
    has: list[str]
    unsure: list[str]
    declared: bool = False  # it rests on the store's ingredient list


def _in_order(found: set[str]) -> list[str]:
    return [a for a in ALLERGENS if a in found]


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
    maybe = named(warnings) | ((named(label) | named(body)) - in_label - in_list)
    if not whole:
        maybe |= often_in(label) if is_plain_food(product) else asked
    return Found(_in_order(has), _in_order((asked & maybe) - has), bool(has & in_list) or whole)


def words(allergens: list[str]) -> str:
    """ "mælk, æg og nødder"."""
    return " og ".join(filter(None, [", ".join(allergens[:-1]), *allergens[-1:]]))


def rate(
    store: str, product: dict[str, Any], profile: Profile, only_known: bool = False
) -> GlutenVerdict:
    """The verdict on a product for this household. ``only_known``: leave out what surely holds
    an allergen, and keep quiet about the rest. For lists of offers, where no ingredient list has
    been read yet. What is put in a cart is always checked fully."""
    verdict = rate_product(store, product, profile.approvals())
    allergies = profile.allergies()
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
    if only_known or not unsure:
        return verdict
    return verdict.model_copy(update={
        "status": GlutenStatus.UNCERTAIN, "allergens": unsure,
        "reason": f"{verdict.reason} Tjek også for {words(unsure)}."
        if verdict.status == GlutenStatus.UNCERTAIN
        else f"Tjek etiketten for {words(unsure)}.",
    })  # fmt: skip
