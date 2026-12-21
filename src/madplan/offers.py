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

log = logging.getLogger(__name__)

# The offer categories a dinner plan needs (handle-mcp's names).
PLAN_CATEGORIES = ["kød og fisk", "frugt og grønt", "mejeri og æg", "kolonial", "frost"]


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
            verdict = classify(p.get("name", ""), p.get("category"))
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

    async def one(cat: str) -> dict[str, Any]:
        try:
            return await st.list_offers(gw, list(profile.stores), category=cat)
        except st.StoreError as exc:
            return {"_": {"error": f"{cat}: {exc}"}}

    answers = await asyncio.gather(*(one(c) for c in cats))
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


_WORD = re.compile(r"[a-zæøå]+")
_IGNORED = {"glutenfri", "glutenfrit", "frisk", "dåse", "frost", "naturel", "pillede", "sorte"}


def _words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _IGNORED]


def offers_for(ingredient: Ingredient, offers: list[OfferProduct]) -> list[OfferProduct]:
    """Offers that fit an ingredient: every word of its shop name is in the product name, the
    product is in stock and not known to contain gluten."""
    words = _words(ingredient.shop_name)
    if not words:
        return []
    hits = []
    for offer in offers:
        name = offer.name.lower()
        if offer.available and offer.gluten.status != "contains" and all(w in name for w in words):
            hits.append(offer)
    return hits
