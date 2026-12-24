"""This week's offers from handle-mcp, with a gluten verdict on each product."""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import random
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from . import allergy
from . import stores as st
from .catalogue import Catalogue
from .gluten import GlutenVerdict, classify, product_key
from .matching import NameIndex, same_food
from .profile import Profile
from .recipes import Ingredient
from .units import parse_size

log = logging.getLogger(__name__)

DENMARK = ZoneInfo("Europe/Copenhagen")

# The offer categories a dinner plan needs (handle-mcp's names).
PLAN_CATEGORIES = ["kød og fisk", "frugt og grønt", "mejeri og æg", "kolonial", "frost"]
# Everyday goods that are not food, for the offers tab. Never part of a plan.
HOME_CATEGORIES = ["husholdning", "pleje"]
# Coffee, juice ..., only for the everyday goods we suggest.
DRINK_CATEGORIES = ["drikkevarer"]
# Cold cuts, for the days with rye bread. The plan's own categories lack them.
COLD_CATEGORIES = ["pålæg"]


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


def parse_offers(
    raw: dict[str, Any], profile: Profile, night: Catalogue | None = None
) -> tuple[list[OfferProduct], list[str]]:
    """Products and per-store errors from a list_offers answer ({store: [product] | {error}}).
    ``night``: the ingredient lists read at night, for the gluten check."""
    blocked = set(profile.blocked_products)
    products: list[OfferProduct] = []
    errors: list[str] = []
    for store, value in raw.items():
        if isinstance(value, dict) and "error" in value:
            errors.append(str(value["error"]))
            continue
        found = value if isinstance(value, list) else []
        for p in night.with_lists(store, found) if night else found:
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
    answers: list[dict[str, Any]], profile: Profile, night: Catalogue | None = None
) -> tuple[list[OfferProduct], list[str]]:
    """The offers in handle-mcp's answers, each once, with our gluten verdicts."""
    seen: set[tuple[str, str]] = set()
    products: list[OfferProduct] = []
    errors: list[str] = []
    for raw in answers:
        found, errs = parse_offers(raw, profile, night)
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


@dataclass
class Kept:
    """A store's answers for some categories, and when we got them (seconds since 1970)."""

    at: float
    answers: list[dict[str, Any]]


class StoreStatus(BaseModel):
    updated: datetime | None = None  # the oldest of what we show from the store
    updating: bool = False
    error: str | None = None  # why the last try failed; what we had before is still shown


Key = tuple[str, tuple[str, ...]]  # (store, categories)
# Told about each store's new answers, in a thread.
OnNew = Callable[[str, list[dict[str, Any]]], None]
GROUPS = {
    "food": tuple(PLAN_CATEGORIES), "home": tuple(HOME_CATEGORIES), "drinks": tuple(DRINK_CATEGORIES),
    "cold": tuple(COLD_CATEGORIES),
}  # fmt: skip


def today_here() -> date:
    return datetime.now(DENMARK).date()


def _failure(answers: list[dict[str, Any]]) -> str | None:
    errors = (
        v["error"] for raw in answers for v in raw.values() if isinstance(v, dict) and "error" in v
    )
    return next((str(e) for e in errors), None)


class OfferCache:
    """Keeps the stores' answers: fetching all offers takes from 25 seconds to over a minute.

    Each store is kept on its own and shared by every household with this cache, so a store is
    asked once however many they are and whichever stores they have chosen.

    Only the raw answers are kept, so the gluten verdicts always follow the current profile. An
    answer with an error never replaces what we had. After FRESH seconds the old answer is still
    given, and a new one is fetched in the background; after USABLE seconds a plan waits for the
    new one (longer than from one morning's fetch to the next, so normally never), but the offers tab (``ready``) never waits. After KEPT seconds it is forgotten.
    ``file``: where the answers are saved, so a restart of the server does not lose them.
    """

    FRESH = 6 * 60 * 60  # offers change once a day at most
    USABLE = 26 * 60 * 60
    KEPT = 7 * 24 * 60 * 60
    AGAIN = 5 * 60  # "fetch again" does nothing when they are newer than this
    RETRY = 10 * 60  # a store that failed is left alone this long
    RETRY_ASKED = 30  # ... and this long when someone presses "fetch again"

    def __init__(
        self, gw: st.StoreGateway, file: Path | None = None, on_new: OnNew | None = None,
        night: Catalogue | None = None,
    ) -> None:  # fmt: skip
        self._night = night
        self._gw = gw
        self._on_new = on_new
        self._file = file
        self._kept: dict[Key, Kept] = {}
        self._failed: dict[Key, Kept] = {}  # the last try, when it failed
        self._running: dict[Key, asyncio.Task] = {}
        self._warming: dict[tuple[str, ...], asyncio.Task] = {}
        self._queued: Counter[Key] = Counter()  # in the background, but not started yet
        self._saving = asyncio.Lock()
        self._cleared = 0
        if file:
            self._read()

    async def get(
        self, profile: Profile, categories: list[str] | None = None, refresh: bool = False
    ) -> tuple[list[OfferProduct], list[str]]:
        """The offers, waiting for those we do not have. A store that fails gives what we had."""
        stores, cats = sorted(set(profile.stores)), tuple(categories or PLAN_CATEGORIES)

        def old(store: str) -> bool:
            kept = self._kept.get((store, cats))
            return kept is None or time.time() - kept.at >= self.USABLE

        needed = [s for s in stores if refresh or old(s)]
        age = self.AGAIN if refresh else 0
        waiting = [
            s for s in needed if (s, cats) in self._running or self._due((s, cats), age, asked=True)
        ]
        self._fetch([s for s in stores if s not in needed and self._due((s, cats))], cats)
        fetched: dict[str, list[dict[str, Any]]] = {}
        # shield: the fetch goes on for the others when one phone gives up waiting
        for got in await asyncio.gather(*map(asyncio.shield, self._fetch(waiting, cats))):
            fetched.update(got)
        answers: list[dict[str, Any]] = []
        for store in stores:
            kept, failed = self._kept.get((store, cats)), self._failed.get((store, cats))
            if kept:
                answers += kept.answers
                if failed and old(store):
                    answers.append({store: {"error": _failure(failed.answers)}})
            else:
                answers += fetched.get(store) or (failed.answers if failed else [])
        return await self._parse(answers, profile)

    async def ready(
        self, profile: Profile, categories: list[str] | None = None, refresh: bool = False
    ) -> tuple[list[OfferProduct], list[str]]:
        """What we have right now, however old. New ones are fetched in the background; ``status``
        says when they are there."""
        self.warm(profile, asked=refresh)
        cats = tuple(categories or PLAN_CATEGORIES)
        found: list[dict[str, Any]] = []
        for store in sorted(set(profile.stores)):
            key = (store, cats)
            kept = self._kept.get(key) or self._failed.get(key)
            found += kept.answers if kept else []
        return await self._parse(found, profile)

    async def _parse(
        self, answers: list[dict[str, Any]], profile: Profile
    ) -> tuple[list[OfferProduct], list[str]]:
        # In a thread: thousands of gluten verdicts must not make the other phones wait.
        products, errors = await asyncio.to_thread(parse_answers, answers, profile, self._night)
        today = today_here().isoformat()  # an old answer can hold ended offers
        return [p for p in products if not p.offer_until or p.offer_until[:10] >= today], errors

    def status(self, profile: Profile) -> tuple[dict[str, StoreStatus], dict[str, str]]:
        """How new each store's offers are, and a mark per group that changes when its offers do."""
        stores = sorted(set(profile.stores))
        out = {}
        for store in stores:
            keys = [(store, cats) for cats in GROUPS.values()]
            times = [self._kept[k].at for k in keys if k in self._kept]
            failed = [self._failed[k].answers for k in keys if k in self._failed]
            out[store] = StoreStatus(
                updated=datetime.fromtimestamp(min(times), UTC) if times else None,
                updating=any(k in self._running or self._queued[k] for k in keys),
                error=_failure(failed[0]) if failed else None,
            )
        marks = {}
        for name, cats in GROUPS.items():
            seen = [(self._kept.get((s, cats)), self._failed.get((s, cats))) for s in stores]
            marks[name] = "/".join(f"{k.at if k else 0:.2f},{int(bool(f))}" for k, f in seen)
        return out, marks

    def _due(self, key: Key, age: float | None = None, asked: bool = False) -> bool:
        """Should we ask the store? Not when we just did, also if it failed."""
        now = time.time()
        failed = self._failed.get(key)
        if failed and now - failed.at < (self.RETRY_ASKED if asked else self.RETRY):
            return False
        kept = self._kept.get(key)
        return (
            failed is not None
            or kept is None
            or now - kept.at >= (self.FRESH if age is None else age)
        )

    def warm(
        self, profile: Profile, age: float | None = None, asked: bool = False
    ) -> asyncio.Task | None:
        """Fetch what is old in the background, so the offers are ready when someone asks.
        Food first: the household goods wait for it, so they never slow down a plan.
        ``asked``: someone wants new ones now. ``age``: how old they may be (standard: FRESH)."""
        stores = tuple(sorted(set(profile.stores)))
        if asked and age is None:
            age = self.AGAIN
        due = [
            (s, cats)
            for cats in GROUPS.values()
            for s in stores
            if (s, cats) not in self._running and not self._queued[(s, cats)]
            and self._due((s, cats), age, asked)
        ]  # fmt: skip
        if not due:
            return None
        self._queued.update(due)
        task = asyncio.create_task(self._fetch_in_turn(due))
        key = tuple(f"{s}:{c[0]}" for s, c in due)
        self._warming[key] = task
        task.add_done_callback(lambda t: self._warmed(key, t))
        return task

    async def _fetch_in_turn(self, due: list[Key]) -> None:
        left = list(due)
        try:
            for cats in GROUPS.values():
                now = [k for k in due if k[1] == cats]
                tasks = self._fetch([s for s, _ in now], cats)
                for key in now:
                    left.remove(key)
                self._queued.subtract(now)
                await asyncio.gather(*map(asyncio.shield, tasks), return_exceptions=True)
        finally:
            self._queued.subtract(left)

    def _warmed(self, key: tuple[str, ...], task: asyncio.Task) -> None:
        if self._warming.get(key) is task:
            del self._warming[key]
        if not task.cancelled() and task.exception():
            log.warning("fetching offers failed: %s", task.exception())

    async def aclose(self) -> None:
        tasks = list({*self._running.values(), *self._warming.values()})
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

    async def _ask(self, stores: list[str], cats: tuple[str, ...]) -> list[dict[str, Any]]:
        return await fetch_raw_offers(self._gw, stores, list(cats))

    async def _load(
        self, stores: list[str], cats: tuple[str, ...]
    ) -> dict[str, list[dict[str, Any]]]:
        """{store: its answers}. One store that fails does not cost the others theirs."""
        try:
            answers = await self._ask(stores, cats)
        except Exception:
            log.warning("fetching offers failed", exc_info=True)
            answers = [{"_": {"error": "Tilbuddene kunne ikke hentes."}}]
        shared = [raw for raw in answers if not raw.keys() & set(stores)]  # an error for them all
        now = time.time()
        self._kept = {k: v for k, v in self._kept.items() if now - v.at < self.KEPT}
        out, new = {}, False
        for store in stores:
            key = (store, cats)
            out[store] = [{store: raw[store]} for raw in answers if store in raw] + shared
            if self._running.get(key) is not asyncio.current_task():
                continue  # cleared meanwhile
            if _failure(out[store]):
                self._failed[key] = Kept(now, out[store])
            else:
                self._kept[key], new = Kept(now, out[store]), True
                self._failed.pop(key, None)
        if new:
            await self._save()
            if self._on_new:
                for store in (
                    s for s in stores if (s, cats) in self._kept and not _failure(out[s])
                ):
                    try:
                        await asyncio.to_thread(self._on_new, store, out[store])
                    except Exception:  # the offers are more important
                        log.warning("the prices could not be noted", exc_info=True)
        return out

    def _done(self, key: Key, task: asyncio.Task) -> None:
        if self._running.get(key) is task:
            del self._running[key]
        if not task.cancelled() and task.exception():
            log.warning("fetching offers failed: %s", task.exception())

    def clear(self) -> None:
        """Forget everything, e.g. after a login: a store may give other offers now."""
        self._kept.clear()
        self._failed.clear()
        self._running.clear()
        self._cleared += 1
        if self._file:
            self._file.unlink(missing_ok=True)

    # On the disk -----------------------------------------------------------------------------

    def _read(self) -> None:
        try:
            rows = json.loads(gzip.decompress(self._file.read_bytes()))
            kept = {
                (r["store"], tuple(r["cats"])): Kept(float(r["at"]), list(r["answers"]))
                for r in rows
            }
        except FileNotFoundError:
            return
        except (OSError, EOFError, ValueError, KeyError, TypeError):
            log.warning("the saved offers could not be read, so they are fetched again")
            return
        now = time.time()
        self._kept = {k: v for k, v in kept.items() if 0 <= now - v.at < self.KEPT}

    async def _save(self) -> None:
        if not self._file:
            return
        async with self._saving:
            cleared = self._cleared
            rows = [
                {"store": s, "cats": cats, "at": v.at, "answers": v.answers}
                for (s, cats), v in self._kept.items()
            ]
            try:
                await asyncio.to_thread(self._write, rows)
            except OSError:  # e.g. a full disk: they are still in memory
                log.warning("the offers could not be saved", exc_info=True)
            if cleared != self._cleared:
                self._file.unlink(missing_ok=True)

    def _write(self, rows: list[dict[str, Any]]) -> None:
        data = gzip.compress(json.dumps(rows, ensure_ascii=False, default=str).encode(), 6)
        tmp = self._file.with_name(self._file.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(self._file)


# Every morning -----------------------------------------------------------------------------

MORNING = dtime(5, 0)  # Danish time. The stores have changed to today's offers by then.
SPREAD = 40 * 60  # start at a random second within this, so it is not the same moment each day
PAUSE = (20, 90)  # seconds between two caches, which may ask the same stores
MORNING_TRIES = 3


def next_morning(now: datetime) -> datetime:
    """The next time the clock is MORNING in Denmark, also across a change to summer time."""
    here = now.astimezone(DENMARK)
    day = here.date() if here.time() < MORNING else here.date() + timedelta(days=1)
    return datetime.combine(day, MORNING, DENMARK).astimezone(UTC)


Caches = Callable[[], list[tuple[OfferCache, Profile]]]


async def fetch_for_all(caches: Caches, age: float | None = None) -> bool:
    """One cache at a time. False when a store failed."""
    fine = True
    for n, (cache, profile) in enumerate(await asyncio.to_thread(caches)):
        if n:
            await asyncio.sleep(random.uniform(*PAUSE))
        if task := cache.warm(profile, age):
            await task
        fine = fine and not any(s.error for s in cache.status(profile)[0].values())
    return fine


async def fetch_every_morning(caches: Caches) -> None:
    """Fetch when the server starts, if what we have is old, and then every morning, so the first
    one to open the app does not wait."""
    age = None
    while True:
        for n in range(MORNING_TRIES):
            try:
                if await fetch_for_all(caches, age):
                    break
            except Exception:
                log.warning("the morning's offers failed", exc_info=True)
            if n < MORNING_TRIES - 1:
                await asyncio.sleep(3 * OfferCache.RETRY)
        wait = next_morning(datetime.now(UTC)) - datetime.now(UTC)
        await asyncio.sleep(wait.total_seconds() + random.uniform(0, SPREAD))
        age = OfferCache.AGAIN


def price_per_unit(offer: OfferProduct) -> Decimal:
    """Price per g, ml or piece, to compare packs of different sizes."""
    size = parse_size(offer.size)
    return offer.price / Decimal(str(size[0])) if size and size[0] > 0 else offer.price


class IndexedOffers(list[OfferProduct]):
    """Offers that many ingredients are held up against. Never changed after it is made."""

    def __init__(self, offers: Iterable[OfferProduct] = ()) -> None:
        super().__init__(offers)
        self._index = NameIndex(o.name for o in self)
        self._found: dict[str, list[OfferProduct]] = {}

    def same_food(self, name: str) -> list[OfferProduct]:
        if name not in self._found:
            self._found[name] = [self[n] for n in self._index.fitting(name)]
        return self._found[name]


def offers_for(ingredient: Ingredient, offers: list[OfferProduct]) -> list[OfferProduct]:
    """Offers that fit an ingredient (see ``matching_offers``)."""
    return matching_offers(ingredient.shop_name, offers)


def matching_offers(name: str, offers: list[OfferProduct]) -> list[OfferProduct]:
    """Offers that fit a line on the shopping list: the same food, in stock and not known to contain gluten.

    When the ingredient is a plain food, the offer must be one too: "Butter Chicken m. jasmin
    ris" is not an offer on rice.
    """
    if isinstance(offers, IndexedOffers):
        same = offers.same_food(name)
    else:
        same = [o for o in offers if same_food(name, o.name)]
    found = [o for o in same if o.available and o.gluten.status != "contains"]
    if not found or classify(name).status != "safe":
        return found
    return [o for o in found if o.gluten.status == "safe" and not o.gluten.mixed]
