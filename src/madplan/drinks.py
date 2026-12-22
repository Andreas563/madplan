"""Drinks to choose from in one store: gluten-free beer, soda without sugar, red wine ...

The stores cannot list a shelf for us, only search, and a search gives at most 25 products. So each
group is a few searches, sorted by what ``drink_words`` and the gluten check say about each product.
The answers are kept like the offers, so a store is asked a few times a day at most.

A household that eats gluten-free only sees how many beers with gluten there are, until it asks to see
them (``WITH_GLUTEN``). They stand on their own and are never suggested.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from . import allergy, drink_words
from . import stores as st
from .declarations import DeclarationSource, add_to
from .gluten import GlutenStatus
from .groceries import beer_with_gluten
from .offers import OfferCache, OfferProduct, parse_answers
from .offers_tab import Section, TabOffer, view
from .omit import found_in
from .profile import Profile

LIMIT = 25  # handle-mcp's most
READ = 8  # ingredient lists to read for one group
AT_ONCE = 2  # searches in a store at the same time
AISLE = "drikkevarer"

_FREE_LABEL = re.compile(r"glutenfri|gluten[\s-]?free|u/\s?gluten|uden gluten")


class Drink(BaseModel):
    kind: str | None
    sugar_free: bool
    without_alcohol: bool
    gluten_free: bool  # sold as it, or brewed as it


class Group(BaseModel):
    key: str
    name: str


class _Group(Group):
    queries: tuple[str, ...]
    holds: Callable[[Drink], bool]
    ordinary: bool = False  # only for a household that eats gluten
    with_gluten: bool = False  # beer a gluten-free household asked to see


def _kind(*kinds: str) -> Callable[[Drink], bool]:
    return lambda d: d.kind in kinds


# Chosen by trying them on REMA 1000's whole shelf of drinks.
_BEERS = ("øl", "specialøl", "pilsner", "carlsberg", "ipa", "classic")

GROUPS = [
    _Group(key="ol", name="Øl", queries=_BEERS, ordinary=True,
           holds=lambda d: d.kind == "beer" and not d.without_alcohol),
    _Group(key="glutenfri-ol", name="Glutenfri øl",
           queries=("glutenfri øl", "daura", "specialøl", "alkoholfri øl"),
           holds=lambda d: d.kind == "beer" and d.gluten_free),
    _Group(key="alkoholfri-ol", name="Alkoholfri øl", queries=("alkoholfri øl", "tuborg"), ordinary=True,
           holds=lambda d: d.kind == "beer" and d.without_alcohol),
    _Group(key="sodavand", name="Sodavand", queries=("sodavand", "harboe", "cola", "faxe kondi", "brus"),
           holds=lambda d: d.kind == "soda" and not d.sugar_free),
    _Group(key="sukkerfri-sodavand", name="Sukkerfri sodavand",
           queries=("sodavand sukkerfri", "sodavand", "cola", "faxe kondi", "brus"),
           holds=lambda d: d.kind == "soda" and d.sugar_free),
    _Group(key="rodvin", name="Rødvin", queries=("rødvin", "cabernet", "merlot", "ripasso"), holds=_kind("red")),
    _Group(key="hvidvin", name="Hvidvin", queries=("hvidvin", "chardonnay", "riesling", "sauvignon"), holds=_kind("white")),
    _Group(key="rose", name="Rosévin", queries=("rosevin",), holds=_kind("rose")),
    _Group(key="bobler", name="Bobler", queries=("mousserende vin", "champagne", "prosecco"),
           holds=_kind("bubbles")),
    _Group(key="cider", name="Cider", queries=("cider", "somersby"), holds=_kind("cider")),
    _Group(key="danskvand", name="Danskvand og vand", queries=("danskvand", "kildevand"),
           holds=_kind("water")),
    _Group(key="juice", name="Juice og saft", queries=("juice", "saft"), holds=_kind("juice")),
    _Group(key="energidrik", name="Energidrik", queries=("energidrik",), holds=_kind("energy")),
]  # fmt: skip


WITH_GLUTEN = _Group(key="ol-med-gluten", name="Øl med gluten", with_gluten=True,
                     queries=(*_BEERS, "alkoholfri øl"), holds=_kind("beer"))  # fmt: skip


def groups(profile: Profile) -> list[Group]:
    """The groups this household can use."""
    return [Group(key=g.key, name=g.name) for g in GROUPS if profile.ordinary or not g.ordinary]


def find_group(key: str, profile: Profile) -> _Group | None:
    if key == WITH_GLUTEN.key:
        return None if profile.ordinary else WITH_GLUTEN
    return next((g for g in GROUPS if g.key == key and (profile.ordinary or not g.ordinary)), None)


def describe(name: str, details: str = "", category: str | None = None) -> Drink:
    text = f"{name} {details}".lower()
    return Drink(
        kind=drink_words.kind(name, details, category),
        sugar_free=drink_words.sugar_free(text),
        without_alcohol=drink_words.without_alcohol(text),
        gluten_free=bool(_FREE_LABEL.search(text) or drink_words.FREE_BEER.search(text)),
    )


class DrinkOffer(TabOffer):
    good: str = Field(description="Navnet på indkøbslisten: med mærke og størrelse.")
    query: str = Field(description="Det, vi leder efter i de andre butikker.")


class DrinkAnswer(BaseModel):
    store: str
    products: list[DrinkOffer] = Field(default_factory=list)
    hidden: int = Field(0, description="Varer med gluten eller allergener, som ikke vises.")
    more: bool = Field(False, description="Butikken gav så mange, som den kan. Der kan være flere.")
    failed: str | None = Field(None, description="Hvorfor butikken ikke svarede på det hele.")


# Asking the stores ---------------------------------------------------------------------------


async def ask(gw: st.StoreGateway, query: str, stores: list[str]) -> dict[str, Any]:
    raw = await st.search_products(gw, query, stores, limit=LIMIT)
    return {
        s: [{**p, "aisle": AISLE} for p in v] if isinstance(v, list) else v for s, v in raw.items()
    }


class DrinkCache(OfferCache):
    """The answers to our searches, kept as the offers are. The "category" is the search."""

    async def _ask(self, stores: list[str], cats: tuple[str, ...]) -> list[dict[str, Any]]:
        try:
            return [await ask(self._gw, cats[0], stores)]
        except st.StoreError as exc:
            return [{"_": {"error": str(exc)}}]


class OwnSearches:
    """The answers a household got with its own store login. In memory only, under the household's
    id, so no one else ever sees them."""

    KEPT = OfferCache.FRESH
    MOST = 500

    def __init__(self) -> None:
        self._kept: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}

    async def get(self, home: str, gw: st.StoreGateway, query: str, store: str) -> dict[str, Any]:
        now, key = time.time(), (home, store, query)
        kept = self._kept.get(key)
        if kept and now - kept[0] < self.KEPT:
            return kept[1]
        try:
            raw = await ask(gw, query, [store])
        except st.StoreError as exc:
            return {store: {"error": str(exc)}}
        if isinstance(raw.get(store), list):
            self._kept = {k: v for k, v in self._kept.items() if now - v[0] < self.KEPT}
            while len(self._kept) >= self.MOST:
                del self._kept[next(iter(self._kept))]
            self._kept[key] = (now, raw)
        return raw

    def forget(self, home: str) -> None:
        self._kept = {k: v for k, v in self._kept.items() if k[0] != home}


Look = Callable[[str], Any]  # a search -> (products, errors), awaited


def shared(cache: DrinkCache, store: str, profile: Profile) -> Look:
    only = profile.model_copy(update={"stores": [store]})
    return lambda query: cache.get(only, [query])


def own(kept: OwnSearches, home: str, gw: st.StoreGateway, store: str, profile: Profile) -> Look:
    async def look(query: str) -> tuple[list[OfferProduct], list[str]]:
        return parse_answers([await kept.get(home, gw, query, store)], profile)

    return look


# The answer ----------------------------------------------------------------------------------


_LABEL = {"id", "name", "size", "brand", "category", "aisle"}


def _details(o: OfferProduct) -> str:
    return f"{o.size or ''} {o.brand or ''}"


async def find(
    group: _Group,
    store: str,
    profile: Profile,
    look: Look,
    source: DeclarationSource | None = None,
) -> DrinkAnswer:
    """The store's drinks in one group, those that surely fit first."""
    turn = asyncio.Semaphore(AT_ONCE)

    async def one(query: str) -> tuple[list[OfferProduct], list[str]]:
        async with turn:
            return await look(query)

    answers = await asyncio.gather(*(one(q) for q in group.queries))
    out = DrinkAnswer(store=store)
    out.failed = next((st.for_the_app(e) for _, errors in answers for e in errors), None)
    out.more = any(len(found) >= LIMIT for found, _ in answers)
    omit = profile.omitted()
    fitting: dict[str, OfferProduct] = {}
    hidden: set[str] = set()
    for o in (o for found, _ in answers for o in found):
        if not o.available or o.price <= 0 or found_in(o.name, omit):
            continue
        drink = describe(o.name, _details(o), o.category)
        if group.with_gluten:
            if beer_with_gluten(o.model_dump(include=_LABEL), profile):
                fitting[o.id] = o
            continue
        if o.gluten.status == GlutenStatus.CONTAINS:
            # "12 beers are hidden" is said where they look for beer they can drink.
            if group.holds(drink) or group.key == "glutenfri-ol" and drink.kind == "beer":
                hidden.add(o.id)
        elif group.holds(drink):
            fitting[o.id] = o
    unsure = [o for o in fitting.values() if o.gluten.status == GlutenStatus.UNCERTAIN][:READ]
    if source and unsure and not profile.ordinary:
        products = [o.model_dump(include=_LABEL) for o in unsure]
        await add_to(source, store, products)
        for o, p in zip(unsure, products, strict=True):
            verdict = allergy.rate(store, p, profile, only_known=True)
            if verdict.status == GlutenStatus.CONTAINS:
                del fitting[o.id]
                hidden.add(o.id)
            else:
                fitting[o.id] = o.model_copy(update={"gluten": verdict})
    out.hidden = len(hidden)
    out.products = sorted(
        (_shown(o) for o in fitting.values()),
        key=lambda o: (o.gluten.status != GlutenStatus.SAFE, o.title.lower(), o.price),
    )
    used: set[str] = set()
    for p in sorted(out.products, key=lambda p: p.id):  # two products are never one good
        name, n = p.good, 1
        while p.good.lower() in used:
            n += 1
            p.good = f"{name} {n}"
        used.add(p.good.lower())
    return out


def _shown(o: OfferProduct) -> DrinkOffer:
    seen = view(o, Section.OTHER)
    title, brand = seen.title, seen.brand
    full = f"{brand} {title}" if brand and brand.lower() not in title.lower() else title
    # REMA 1000 writes the taste after the brand: "NORNIR, CITRUS".
    known = set(re.findall(r"\w+", full.lower()))
    rest = [w for w in (o.brand or "").lower().split() if set(re.findall(r"\w+", w)) - known]
    seen.title = " ".join([title, *rest]).rstrip(",")
    size = f" {seen.short_size}" if seen.short_size else ""
    # The size is part of the name: one can and six of them are two different goods.
    name = f"{' '.join([full, *rest]).rstrip(',')[: 57 - len(size)].strip()}{size}"[:57]
    query = full
    if _FREE_LABEL.search(f"{o.name} {_details(o)}".lower()) and "gluten" not in full.lower():
        query = f"{full[:49]} glutenfri"
    return DrinkOffer(**seen.model_dump(), good=name[:1].upper() + name[1:], query=query[:60])
