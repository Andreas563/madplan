"""What to buy instead when a store has sold out: spinach that is not baby spinach.

Only near kinds that work in the same dish, and never by themselves: the app suggests, the household
chooses, and the product is then checked for gluten and allergies like any other (see ``/picks``).
"""

from __future__ import annotations

from typing import Any

from . import groceries
from .gluten import GlutenStatus
from .matching import is_variant, right_aisle, same_food

SHOWN = 3  # enough to choose from, and still one look

# Best first. Anything gluten-free is only replaced by something that is also asked for as such.
_NEAR: dict[str, tuple[str, ...]] = {
    "babyspinat": ("spinat", "hakket spinat", "rucola"),
    "spinat": ("babyspinat", "hakket spinat", "grønkål"),
    "hjertesalat": ("romainesalat", "icebergsalat"),
    "icebergsalat": ("hjertesalat", "romainesalat"),
    "cherrytomater": ("tomater",),
    "tomater": ("cherrytomater",),
    "hakkede tomater": ("flåede tomater",),
    "løg": ("rødløg", "skalotteløg"),
    "rødløg": ("løg", "skalotteløg"),
    "forårsløg": ("purløg", "porrer"),
    "purløg": ("forårsløg",),
    "porrer": ("forårsløg", "løg"),
    "hvidkål": ("spidskål", "kinakål"),
    "spidskål": ("hvidkål", "kinakål"),
    "kinakål": ("spidskål", "pak choi"),
    "pak choi": ("kinakål", "spidskål"),
    "grønkål": ("spinat", "spidskål"),
    "broccoli": ("blomkål",),
    "blomkål": ("broccoli",),
    "squash": ("aubergine",),
    "aubergine": ("squash",),
    "pastinak": ("persillerod", "gulerødder"),
    "knoldselleri": ("pastinak", "persillerod"),
    "champignon": ("brune champignon", "portobello"),
    "kartofler": ("bagekartofler",),
    "bagekartofler": ("kartofler",),
    "ærter": ("sukkerærter",),
    "lime": ("citron",),
    "citron": ("lime",),
    "jasmin ris": ("basmati ris", "ris"),
    "basmati ris": ("jasmin ris", "ris"),
    "ris": ("jasmin ris", "basmati ris"),
    "hvide bønner": ("kikærter", "kidneybønner"),
    "sorte bønner": ("kidneybønner",),
    "kidneybønner": ("sorte bønner",),
    "letmælk": ("minimælk", "sødmælk"),
    "sødmælk": ("letmælk",),
    "græsk yoghurt": ("skyr naturel", "yoghurt naturel"),
    "yoghurt naturel": ("græsk yoghurt", "skyr naturel"),
    "skyr naturel": ("græsk yoghurt", "yoghurt naturel"),
    "madlavningsfløde": ("piskefløde",),
    "piskefløde": ("madlavningsfløde",),
    "torskefilet": ("sejfilet", "rødspættefilet"),
    "sejfilet": ("torskefilet",),
    "rødspættefilet": ("torskefilet", "sejfilet"),
    "kyllingebryst": ("kyllingeoverlår", "kalkunbryst"),
    "kyllingeoverlår": ("kyllingebryst",),
    "hakket oksekød": ("hakket kalvekød", "hakket svinekød"),
    "hakket svinekød": ("hakket oksekød",),
    "glutenfri pasta": ("glutenfri spaghetti", "glutenfri penne", "glutenfri fusilli"),
}


def near(name: str) -> tuple[str, ...]:
    """``name`` is a line on the list without its amount, e.g. "hakket oksekød 8-12%"."""
    words = name.lower().split()
    if words and words[-1].endswith("%"):
        words.pop()
    return _NEAR.get(" ".join(words), ())


def pick_out(wanted: str, found: list[groceries.Found]) -> list[groceries.Found]:
    """The products that are ``wanted``, the ones that surely fit first, then the cheapest."""

    def fits(f: groceries.Found) -> bool:
        product: dict[str, Any] = f.model_dump(include={"name", "brand", "size", "category"})
        return (
            f.available
            and not (f.gluten and f.gluten.status == GlutenStatus.CONTAINS)
            and same_food(wanted, f.name)
            and not is_variant(wanted, product)
            and right_aisle(wanted, f.name, f.category)
        )

    def unsure(f: groceries.Found) -> bool:
        return bool(f.gluten and f.gluten.status != GlutenStatus.SAFE)

    return sorted(filter(fits, found), key=lambda f: (unsure(f), f.price))
