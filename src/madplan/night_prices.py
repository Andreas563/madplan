"""Prices for the shopping list from the night's catalogue, to look at while the stores are asked.

The stores take up to a minute to price a list (``basket.compare``), and this takes a moment. It is
only a first look: it is never saved, so nothing can be put in a cart from it. The gluten check is
the usual one, and stricter in one way: a product whose ingredient list was not read lately is
never called gluten-free here, but "tjek", as nobody reads it again.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from . import favourites
from .basket import (
    ChosenProduct,
    StoreQuote,
    analyse,
    for_days,
    item_name,
    settle,
    usual_queries,
    with_counts,
)
from .catalogue import FRESH, Catalogue
from .matching import BOTTLES
from .profile import Profile
from .shelves import forms
from .shopping import ShoppingList

MOST = 300  # products to choose from for one line


class NightLine(BaseModel):
    item: str
    product: ChosenProduct
    check: bool = Field(False, description="Etiketten skal tjekkes, før varen er glutenfri.")


class NightQuote(BaseModel):
    store: str
    prices_from: datetime
    lines: list[NightLine] = Field(default_factory=list)
    products_total: Decimal = Field(description="Uden levering og daglivarer.")
    estimated_total: Decimal = Field(description="Med et skøn for det, vi ikke fandt.")
    not_found: list[str] = Field(default_factory=list)


class NightPrices(BaseModel):
    """Never an order: the prices, the stock and the gluten are checked in the stores first."""

    stores: list[NightQuote] = Field(default_factory=list)


def candidates(goods: Catalogue, store: str, name: str, profile: Profile) -> list[dict[str, Any]]:
    wish = favourites.wish_for(name, profile)
    # By the name alone, unless what they have chosen or the wine for the pot is called otherwise.
    ids = goods.same_food(store, name)
    found = {
        pid: p
        for n in range(0, len(ids), 200)
        for pid, p in goods.get(store, ids[n : n + 200]).items()
    }
    searches = favourites.searches(wish, store) if wish else []
    if name.lower().strip() in BOTTLES:
        searches += [name, *usual_queries(name)]
    for query in dict.fromkeys(searches):
        words = [w for w in re.findall(r"[^\W_]+", query) if len(w) > 1][:6]
        if words:
            for p in goods.find([store], [forms(w) for w in words], most=MOST):
                found.setdefault(p["id"], p)
    # Those with an ingredient list from the last night first. The others only when there are none.
    return sorted(found.values(), key=lambda p: "checked" not in p)


def _quote(goods: Catalogue, store: str, lines: list[str], profile: Profile) -> StoreQuote:
    asked = []
    unread: set[str] = set()
    for item in lines:
        products = candidates(goods, store, item_name(item), profile)
        unread |= {p["id"] for p in products if "checked" not in p}
        asked.append({"item": item, "candidates": products})
    quote = analyse({"stores": {store: {"lines": asked}}}, profile).stores[0]
    if profile.ordinary and not profile.allergies():
        return quote
    for n, ln in enumerate(quote.lines):
        if ln.status == "ok" and ln.product and ln.product.id in unread:
            read = [p for p in asked[n]["candidates"] if p["id"] not in unread]
            again = analyse(
                {"stores": {store: {"lines": [{"item": ln.item, "candidates": read}]}}}, profile
            ).stores[0].lines[0]  # fmt: skip
            if again.status == "ok":
                quote.lines[n] = again
            else:
                ln.status = "tjek"
    return quote


def prices(
    goods: Catalogue,
    shopping: ShoppingList,
    profile: Profile,
    days: int,
    only: str | None = None,
    counts: dict[str, dict[str, int]] | None = None,
) -> NightPrices:
    """The stores we have products from last night, or ``only`` one. Slow enough to run in a thread."""
    now, fetched = time.time(), goods.fetched()
    stores = [s for s in profile.stores if only in (None, s)]
    ready = [s for s in stores if now - fetched.get(s, 0) < FRESH]
    if not ready:
        return NightPrices()
    quotes = [_quote(goods, s, shopping.lines, profile) for s in ready]
    with_counts(quotes, counts or {})
    settle(quotes, for_days(profile, days), None)
    return NightPrices(stores=[
        NightQuote(
            store=q.store, prices_from=datetime.fromtimestamp(fetched[q.store], UTC),
            products_total=q.products_total, estimated_total=q.estimated_total,
            not_found=[*q.missing, *q.not_gluten_free],
            lines=[NightLine(item=ln.item, product=ln.product, check=ln.status == "tjek")
                   for ln in q.lines if ln.status in ("ok", "tjek") and ln.product],
        )
        for q in quotes
    ])  # fmt: skip
