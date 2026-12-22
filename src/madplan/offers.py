"""This week's offers from handle-mcp, with a gluten verdict on each product."""

from __future__ import annotations

import asyncio
import logging
import time
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from . import allergy
from . import stores as st
from .gluten import GlutenVerdict, classify, product_key
from .matching import same_food
from .profile import Profile
from .recipes import Ingredient
from .units import parse_size

log = logging.getLogger(__name__)

# The offer categories a dinner plan needs (handle-mcp's names).
PLAN_CATEGORIES = ["kød og fisk", "frugt og grønt", "mejeri og æg", "kolonial", "frost"]
# Everyday goods that are not food, for the offers tab. Never part of a plan.
HOME_CATEGORIES = ["husholdning", "pleje"]
# Coffee, juice ..., only for the everyday goods we suggest.
DRINK_CATEGORIES = ["drikkevarer"]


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
    aisle: str | None = None  # the handle-mcp category we asked for; nemlig gives no category
    brand: str | None = None
    max_per_order: int | None = None
    price_over_limit: Decimal | None = None  # what one costs above the limit
    available: bool = True
    layers: int | None = None  # toilet paper and kitchen roll, when the store says it
    gluten: GlutenVerdict

    def label(self) -> dict[str, Any]:
        """As the store gives a product, for ``favourites.py``."""
        page = f"antal lag: {self.layers}" if self.layers else ""
        return {**self.model_dump(include={"id", "name", "size", "brand", "available"}),
                **({"declaration": page} if page else {})}  # fmt: skip


def parse_offers(raw: dict[str, Any], profile: Profile) -> tuple[list[OfferProduct], list[str]]:
    """Products and per-store errors from a list_offers answer ({store: [product] | {error}})."""
    blocked = set(profile.blocked_products)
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
            verdict = allergy.rate(store, p, profile, only_known=True)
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
                    aisle=p.get("aisle"),
                    brand=p.get("brand"),
                    max_per_order=p.get("max_per_order"),
                    price_over_limit=p.get("price_over_limit"),
                    available=p.get("available", True),
                    gluten=verdict,
                )
            )
    return products, errors


async def fetch_raw_offers(
    gw: st.StoreGateway, stores: list[str], categories: list[str] | None = None
) -> list[dict[str, Any]]:
    """handle-mcp's answers for all offers in the categories a meal plan uses."""

    async def one(cat: str) -> list[dict[str, Any]]:
        """Every page of a category: handle-mcp gives at most PAGE offers per store per call."""
        pages: list[dict[str, Any]] = []
        left = list(stores)
        for offset in range(0, MAX_OFFSET + 1, PAGE):
            try:
                raw = await st.list_offers(gw, left, category=cat, limit=PAGE, offset=offset)
            except st.StoreError as exc:
                return [*pages, {"_": {"error": f"{cat}: {exc}"}}]
            pages.append(
                {
                    s: [{**p, "aisle": cat} for p in v] if isinstance(v, list) else v
                    for s, v in raw.items()
                }
            )
            left = [s for s in left if isinstance(raw.get(s), list) and len(raw[s]) >= PAGE]
            if not left:
                break
        return pages

    cats = categories or PLAN_CATEGORIES
    return [raw for pages in await asyncio.gather(*(one(c) for c in cats)) for raw in pages]


def parse_answers(
    answers: list[dict[str, Any]], profile: Profile
) -> tuple[list[OfferProduct], list[str]]:
    """The offers in handle-mcp's answers, each once, with our gluten verdicts."""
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


async def fetch_plan_offers(
    gw: st.StoreGateway, profile: Profile, categories: list[str] | None = None
) -> tuple[list[OfferProduct], list[str]]:
    """All offers in the categories a meal plan uses, in the household's stores."""
    return parse_answers(await fetch_raw_offers(gw, profile.stores, categories), profile)


class OfferCache:
    """Keeps the stores' answers for a while: fetching all offers takes about 25 seconds.

    Each store is kept on its own and shared by every household with this cache, so a store is
    asked once however many they are and whichever stores they have chosen.

    Only the raw answers are kept, so the gluten verdicts always follow the current profile.
    An answer with an error is never kept. After FRESH seconds the old answer is still given, and
    a new one is fetched in the background; after USABLE seconds we wait for the new one.
    """

    FRESH = 60 * 60
    USABLE = 12 * 60 * 60

    def __init__(self, gw: st.StoreGateway) -> None:
        self._gw = gw
        self._kept: dict[tuple, tuple[float, list[dict[str, Any]]]] = {}
        self._running: dict[tuple, asyncio.Task] = {}

    async def get(
        self, profile: Profile, categories: list[str] | None = None, refresh: bool = False
    ) -> tuple[list[OfferProduct], list[str]]:
        stores, cats = sorted(set(profile.stores)), tuple(categories or PLAN_CATEGORIES)
        found: dict[str, list[dict[str, Any]]] = {}
        old = []
        for store in stores:
            kept = self._kept.get((store, cats))
            age = time.monotonic() - kept[0] if kept else self.USABLE
            if kept and not refresh and age < self.USABLE:
                found[store] = kept[1]
                if age >= self.FRESH:
                    old.append(store)
        self._fetch(old, cats)
        missing = [s for s in stores if s not in found]
        # shield: the fetch goes on for the others when one phone gives up waiting
        for got in await asyncio.gather(*map(asyncio.shield, self._fetch(missing, cats))):
            found.update({s: a for s, a in got.items() if s in missing})
        answers = [raw for s in stores for raw in found[s]]
        # In a thread: thousands of gluten verdicts must not make the other phones wait.
        return await asyncio.to_thread(parse_answers, answers, profile)

    def warm(self, profile: Profile) -> None:
        """Fetch in the background if needed, so the offers are ready when someone asks.
        Food first: the household goods wait for it, so they never slow down a plan."""
        stores = sorted(set(profile.stores))
        stale = []
        for cats in (PLAN_CATEGORIES, HOME_CATEGORIES, DRINK_CATEGORIES):
            old = []
            for store in stores:
                kept = self._kept.get((store, tuple(cats)))
                if kept is None or time.monotonic() - kept[0] >= self.FRESH:
                    old.append(store)
            if old:
                stale.append((old, tuple(cats)))
        key = ("warm", *stores)
        if stale and key not in self._running:
            task = self._running[key] = asyncio.create_task(self._fetch_in_turn(stale))
            task.add_done_callback(lambda t: self._done(key, t))

    async def _fetch_in_turn(self, stale: list[tuple[list[str], tuple[str, ...]]]) -> None:
        for stores, cats in stale:
            await asyncio.gather(*map(asyncio.shield, self._fetch(stores, cats)))

    async def aclose(self) -> None:
        tasks = list(set(self._running.values()))
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _fetch(self, stores: list[str], cats: tuple[str, ...]) -> list[asyncio.Task]:
        """The fetches that give these stores: those already running, and one for the rest."""
        rest = [s for s in stores if (s, cats) not in self._running]
        if rest:
            task = asyncio.create_task(self._load(rest, cats))
            for store in rest:
                key = (store, cats)
                self._running[key] = task
                task.add_done_callback(lambda t, key=key: self._done(key, t))
        return list({id(t): t for t in (self._running[(s, cats)] for s in stores)}.values())

    async def _load(
        self, stores: list[str], cats: tuple[str, ...]
    ) -> dict[str, list[dict[str, Any]]]:
        """{store: its answers}. One store that fails does not cost the others theirs."""
        answers = await fetch_raw_offers(self._gw, stores, list(cats))
        shared = [raw for raw in answers if not raw.keys() & set(stores)]  # an error for them all
        now = time.monotonic()
        self._kept = {k: v for k, v in self._kept.items() if now - v[0] < self.USABLE}
        out = {}
        for store in stores:
            out[store] = [{store: raw[store]} for raw in answers if store in raw] + shared
            failed = any(
                isinstance(v, dict) and "error" in v for raw in out[store] for v in raw.values()
            )
            cleared = self._running.get((store, cats)) is not asyncio.current_task()
            if not failed and not cleared:
                self._kept[(store, cats)] = (time.monotonic(), out[store])
        return out

    def _done(self, key: tuple, task: asyncio.Task) -> None:
        if self._running.get(key) is task:
            del self._running[key]
        if not task.cancelled() and task.exception():
            log.warning("fetching offers failed: %s", task.exception())

    def clear(self) -> None:
        """Forget everything, e.g. after a login: a store may give other offers now."""
        self._kept.clear()
        self._running.clear()


def price_per_unit(offer: OfferProduct) -> Decimal:
    """Price per g, ml or piece, to compare packs of different sizes."""
    size = parse_size(offer.size)
    return offer.price / Decimal(str(size[0])) if size and size[0] > 0 else offer.price


def offers_for(ingredient: Ingredient, offers: list[OfferProduct]) -> list[OfferProduct]:
    """Offers that fit an ingredient (see ``matching_offers``)."""
    return matching_offers(ingredient.shop_name, offers)


def matching_offers(name: str, offers: list[OfferProduct]) -> list[OfferProduct]:
    """Offers that fit a line on the shopping list: the same food, in stock and not known to contain gluten.

    When the ingredient is a plain food, the offer must be one too: "Butter Chicken m. jasmin
    ris" is not an offer on rice.
    """
    plain = classify(name).status == "safe"
    return [
        o
        for o in offers
        if o.available
        and o.gluten.status != "contains"
        and (o.gluten.status == "safe" or not plain)
        and same_food(name, o.name)
    ]
