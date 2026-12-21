"""This week's offers from handle-mcp, with a gluten verdict on each product."""

from __future__ import annotations

import asyncio
import logging
import re
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from . import stores as st
from .gluten import GlutenVerdict, classify, product_key
from .profile import Profile
from .recipes import Ingredient
from .units import parse_size

log = logging.getLogger(__name__)

# The offer categories a dinner plan needs (handle-mcp's names).
PLAN_CATEGORIES = ["kød og fisk", "frugt og grønt", "mejeri og æg", "kolonial", "frost"]


# handle-mcp's page size and highest offset for list_offers.
PAGE = 60
MAX_OFFSET = 900


class OfferProduct(BaseModel):
    store: str
    id: str
    name: str
    price: Decimal
    before_price: Decimal | None = None
    offer_text: str | None = None
    offer_until: str | None = None
    size: str | None = None
    category: str | None = None
    available: bool = True
    gluten: GlutenVerdict


def parse_offers(raw: dict[str, Any], profile: Profile) -> tuple[list[OfferProduct], list[str]]:
    """Products and per-store errors from a list_offers answer ({store: [product] | {error}})."""
    approved, blocked = profile.approved_keys(), set(profile.blocked_products)
    products: list[OfferProduct] = []
    errors: list[str] = []
    for store, value in raw.items():
        if isinstance(value, dict) and "error" in value:
            errors.append(str(value["error"]))
            continue
        for p in value if isinstance(value, list) else []:
            key = product_key(store, str(p.get("id")))
            if key in blocked:
                continue
            verdict = classify(p.get("name", ""), p.get("category"), p.get("size"))
            if key in approved:
                verdict = GlutenVerdict(
                    status="safe", reason="Godkendt af jer efter tjek af etiket."
                )
            products.append(
                OfferProduct(
                    store=store,
                    id=str(p.get("id")),
                    name=p.get("name", ""),
                    price=Decimal(str(p.get("price", "0"))),
                    before_price=p.get("before_price"),
                    offer_text=p.get("offer_text"),
                    offer_until=p.get("offer_until"),
                    size=p.get("size"),
                    category=p.get("category"),
                    available=p.get("available", True),
                    gluten=verdict,
                )
            )
    return products, errors


async def fetch_plan_offers(
    gw: st.StoreGateway, profile: Profile, categories: list[str] | None = None
) -> tuple[list[OfferProduct], list[str]]:
    """All offers in the categories a meal plan uses, in the household's stores."""
    cats = categories or PLAN_CATEGORIES

    async def one(cat: str) -> list[dict[str, Any]]:
        """Every page of a category: handle-mcp gives at most PAGE offers per store per call."""
        pages: list[dict[str, Any]] = []
        left = list(profile.stores)
        for offset in range(0, MAX_OFFSET + 1, PAGE):
            try:
                raw = await st.list_offers(gw, left, category=cat, limit=PAGE, offset=offset)
            except st.StoreError as exc:
                return [*pages, {"_": {"error": f"{cat}: {exc}"}}]
            pages.append(raw)
            left = [s for s in left if isinstance(raw.get(s), list) and len(raw[s]) >= PAGE]
            if not left:
                break
        return pages

    answers = [raw for pages in await asyncio.gather(*(one(c) for c in cats)) for raw in pages]
    seen: set[tuple[str, str]] = set()
    products: list[OfferProduct] = []
    errors: list[str] = []
    for raw in answers:
        found, errs = parse_offers(raw, profile)
        errors.extend(errs)
        for p in found:
            if (p.store, p.id) not in seen:
                seen.add((p.store, p.id))
                products.append(p)
    return products, sorted(set(errors))


_WORD = re.compile(r"[a-zæøåé]+")
_IGNORED = {"glutenfri", "glutenfrit", "frisk", "dåse", "frost", "naturel", "pillede", "bundt"}
# The same food may be written "kyllingebryst" or "Kyllingebrystfilet", "agurk" or "agurker".
_ENDINGS = ("", "e", "r", "er", "n", "en", "ne", "s", "filet", "filetter")
# Another form of the food, or another animal: only fits when the ingredient asks for it.
_OTHER_FORM = re.compile(
    r"hakke|flåe|sylte|soltørre|kogte|granulat|pulver|tørre|grise|svine|okse|kalve|lamme"
)


def _words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _IGNORED]


def _same_food(wanted: str, product_name: str) -> bool:
    """Whole words only: "ris" is not in "grisekød", and "løg" is not "hvidløg"."""
    words, found = _words(wanted), _WORD.findall(product_name.lower())
    if not words or not all(any(f == w + e for f in found for e in _ENDINGS) for w in words):
        return False
    return set(_OTHER_FORM.findall(product_name.lower())) <= set(
        _OTHER_FORM.findall(wanted.lower())
    )


def price_per_unit(offer: OfferProduct) -> Decimal:
    """Price per g, ml or piece, to compare packs of different sizes."""
    size = parse_size(offer.size)
    return offer.price / Decimal(str(size[0])) if size and size[0] > 0 else offer.price


def offers_for(ingredient: Ingredient, offers: list[OfferProduct]) -> list[OfferProduct]:
    """Offers that fit an ingredient: the same food, in stock and not known to contain gluten.

    When the ingredient is a plain food, the offer must be one too: "Butter Chicken m. jasmin
    ris" is not an offer on rice.
    """
    plain = classify(ingredient.shop_name).status == "safe"
    return [
        o
        for o in offers
        if o.available
        and o.gluten.status != "contains"
        and (o.gluten.status == "safe" or not plain)
        and _same_food(ingredient.shop_name, o.name)
    ]
