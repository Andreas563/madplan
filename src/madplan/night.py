"""The night's work: every product, offer and ingredient list from the three stores.

It asks the same public addresses as the stores' own websites do, with no login and nothing about
the households. Gentle: one question at a time to each store, with a pause between them, at night,
and a store that says stop is left alone until the next night.

REMA 1000 and BilkaToGo send the ingredient lists along with the products. nemlig has one page for
each, so what the households buy is read first, then the offers, and then those read longest
ago for as long as the night lasts. All of them do not fit in one night.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from . import catalogue as cat
from . import nutrition
from .declarations import (
    BILKA,
    BILKA_HEADERS,
    BILKA_INDEX,
    NEMLIG,
    NEMLIG_TOKEN,
    from_bilka,
    from_nemlig,
    from_rema,
)
from .groceries import not_food
from .offers import DENMARK

log = logging.getLogger(__name__)

START = dtime(1, 30)  # Danish time: the day's prices are out, and the offers are fetched at 5
SPREAD = 20 * 60
LASTS = 3 * 3600.0  # the longest the ingredient lists may take
OLD = 26 * 3600  # when the server starts with older products than this, it fetches at once
FEW = 50  # one in this many may be left unread, and the night still went well
LATE = 30 * 3600  # a night's work that last succeeded longer ago than this did not go well
REREAD = 18 * 3600  # a list read this recently is not read again tonight
MAX_BYTES = 30_000_000  # one answer, unpacked
MAX_PAGES = 40  # of one aisle
FAILS = 5  # look-ups in a row that fail before we stop for the night

REMA = "https://api.digital.rema1000.dk/api/v3"
NEMLIG_AISLE = "https://webapi.prod.knl.nemlig.it/productbff/api/v3/web/categories/products"
NEMLIG_PAGE, REMA_PAGE, BILKA_PAGE = 500, 500, 1000

NEMLIG_AISLES = {
    "frugt-og-groent": "Frugt og grønt", "koed": "Kød", "fisk-og-skaldyr": "Fisk og skaldyr",
    "mejeri-og-aeg": "Mejeri og æg", "paalaeg": "Pålæg", "plantebaseret": "Plantebaseret",
    "broed-kiks-og-kager": "Brød, kiks og kager", "faerdig-mad": "Færdig mad", "frost": "Frost",
    "ris-pasta-konserves": "Ris, pasta og konserves", "bagning": "Bagning",
    "morgenmad-og-musli": "Morgenmad og müsli", "chips-slik-og-snacks": "Chips, slik og snacks",
    "drikkevarer": "Drikkevarer", "vin-og-spiritus": "Vin og spiritus",
    "husholdning": "Husholdning", "pleje": "Pleje",
    "baby-boern-og-legetoej": "Baby, børn og legetøj",
    "dyremad-og-tilbehoer": "Dyremad", "kiosk": "Kiosk", "blomster-og-planter": "Blomster",
}  # fmt: skip
# BilkaToGo also sells clothes, toys and electronics, about half of its 41,000 products. Not here.
BILKA_AISLES = (
    "Frugt & grønt", "Kød & fisk", "Mejeri & køl", "Brød & kager", "Kolonial",
    "Mad fra hele verden", "Frost", "Drikkevarer", "Slik & snacks", "Husholdning",
    "Personlig pleje", "Baby & børn", "Dyremad",
)  # fmt: skip
_BILKA_FIELDS = [
    "name", "brand", "netcontent", "deepestCategoryPath", "productType", "price", "attributes",
    "images", "storeData", "infos",
]  # fmt: skip

STORES = ("nemlig", "bilkatogo", "rema1000")
Lists = dict[str, tuple[str, bool]]


TRIES = 3


class Stop(Exception):
    """The store asked us to stop, or it answers in a way we do not know."""


class NightFetch:
    def __init__(
        self,
        catalogue: cat.Catalogue,
        proxy: str | None = None,
        first: Callable[[], dict[str, list[str]]] = dict,
        transport: httpx.AsyncBaseTransport | None = None,
        pauses: tuple[float, float] = (3.0, 1.2),
    ) -> None:
        """``first``: the products to read the ingredient lists of before others, for each store.
        ``pauses``: seconds between two pages of products, and between two ingredient lists."""
        self._catalogue = catalogue
        self._first = first
        self._page_pause, self._list_pause = pauses
        options: dict[str, Any] = {
            "timeout": 60.0, "follow_redirects": False,
            "headers": {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible)"},
        }  # fmt: skip
        if transport:
            options["transport"] = transport
        self._direct = httpx.AsyncClient(**options)
        self._danish = httpx.AsyncClient(**options, proxy=proxy) if proxy else self._direct
        self._token = ""

    async def aclose(self) -> None:
        await self._direct.aclose()
        if self._danish is not self._direct:
            await self._danish.aclose()

    async def _json(self, client: httpx.AsyncClient, method: str, url: str, **more: Any) -> Any:
        """Only reads, so a connection that drops is tried again: one must not end the night."""
        for attempt in range(1, TRIES + 1):
            try:
                return await self._once(client, method, url, **more)
            except httpx.TransportError:
                if attempt == TRIES:
                    raise
                await self._pause(5 * attempt * self._page_pause)
        raise AssertionError("unreachable")

    async def _once(self, client: httpx.AsyncClient, method: str, url: str, **more: Any) -> Any:
        async with client.stream(method, url, **more) as resp:
            if resp.status_code in (403, 429, 503):
                raise Stop(f"{resp.status_code} from {resp.url.host}")
            resp.raise_for_status()
            body = bytearray()
            async for part in resp.aiter_bytes():
                body += part
                if len(body) > MAX_BYTES:
                    raise Stop("answer too large")
        return await asyncio.to_thread(json.loads, bytes(body))

    async def _pause(self, seconds: float) -> None:
        await asyncio.sleep(random.uniform(0.7, 1.3) * seconds)

    async def _keep_nutrition(self, store: str, found: dict[str, nutrition.Values]) -> None:
        await asyncio.to_thread(self._catalogue.put_nutrition, store, found)

    # The products ---------------------------------------------------------------------------

    async def _rema(self) -> AsyncIterator[tuple[list[cat.Product], Lists]]:
        departments = (await self._json(self._danish, "GET", f"{REMA}/departments"))["data"]
        for d in departments:
            for page in range(1, MAX_PAGES):
                await self._pause(self._page_pause)
                data = await self._json(
                    self._danish, "GET", f"{REMA}/departments/{int(d['id'])}/products",
                    params={"per_page": REMA_PAGE, "page": page, "include": "declaration,nutrition_info"},
                )  # fmt: skip
                hits = data["data"]
                found = [p for h in hits if (p := cat.from_rema(h, str(d["name"])))]
                await self._keep_nutrition(
                    "rema1000", {str(h["id"]): nutrition.from_rema(h) for h in hits}
                )
                yield found, {str(h["id"]): tuple(from_rema({"data": h})) for h in hits}
                if page >= data["meta"]["pagination"]["last_page"]:
                    break

    async def _nemlig_get(self, url: str, **more: Any) -> Any:
        for last in (False, True):
            if not self._token:
                answer = await self._json(self._direct, "GET", NEMLIG_TOKEN)
                self._token = str(answer["access_token"])
            try:
                return await self._json(
                    self._direct, "GET", url,
                    headers={"Authorization": f"Bearer {self._token}"}, **more,
                )  # fmt: skip
            except httpx.HTTPStatusError as exc:
                if last or exc.response.status_code != 401:
                    raise
                self._token = ""  # it lasts a few minutes
        raise AssertionError("unreachable")

    async def _nemlig(self) -> AsyncIterator[tuple[list[cat.Product], Lists]]:
        for path, aisle in NEMLIG_AISLES.items():
            skip = 0
            for _ in range(MAX_PAGES):
                await self._pause(self._page_pause)
                data = await self._nemlig_get(NEMLIG_AISLE, params={
                    "categoryPath": path, "skip": skip, "take": NEMLIG_PAGE,
                })  # fmt: skip
                items = data["requestedCategory"]["items"]
                goods = [i["product"] for i in items if i.get("type") == "product"]
                yield [p for g in goods if (p := cat.from_nemlig(g, aisle))], {}
                if len(items) < NEMLIG_PAGE:
                    break
                skip += len(goods)  # the page also holds advertisements

    async def _bilka(self) -> AsyncIterator[tuple[list[cat.Product], Lists]]:
        for aisle in BILKA_AISLES:
            for page in range(MAX_PAGES):
                await self._pause(self._page_pause)
                params = httpx.QueryParams({
                    "query": "", "hitsPerPage": BILKA_PAGE, "page": page,
                    "filters": f'consumerFacingHierarchy.lvl0:"{aisle}" AND nonsearchable:false',
                    "attributesToRetrieve": json.dumps(_BILKA_FIELDS), "attributesToHighlight": "[]",
                })  # fmt: skip
                data = await self._json(
                    self._danish, "POST", BILKA, headers=BILKA_HEADERS,
                    json={"requests": [{"indexName": BILKA_INDEX, "params": str(params)}]},
                )  # fmt: skip
                result = data["results"][0]
                found = [
                    p if p.category else p._replace(category=aisle)
                    for h in result["hits"] if (p := cat.from_bilka(h))
                ]  # fmt: skip
                await self._keep_nutrition(
                    "bilkatogo",
                    {str(h["objectID"]): nutrition.from_bilka(h) for h in result["hits"]},
                )
                lists = {pid: tuple(d) for pid, d in from_bilka(data).items()}
                yield found, lists
                if page + 1 >= result["nbPages"]:
                    break

    async def products(self, store: str) -> int:
        """All of one store's products, and the ingredient lists that came along."""
        source = {"rema1000": self._rema, "nemlig": self._nemlig, "bilkatogo": self._bilka}[store]
        products: dict[str, cat.Product] = {}
        async for found, lists in source():
            for p in found:  # a product in two aisles belongs to the first
                products.setdefault(p.id, p)
            if lists:
                await asyncio.to_thread(self._catalogue.put_lists, store, lists)
        return await asyncio.to_thread(self._catalogue.replace, store, list(products.values()))

    # nemlig's ingredient lists --------------------------------------------------------------

    async def lists(self, store: str = "nemlig", until: float | None = None) -> int:
        """One page for each product. Returns how many were read."""
        await asyncio.to_thread(self._catalogue.started, store, "lists")
        read, finished = 0, False
        try:
            read, finished = await self._read_lists(store, until)
        except Exception:
            log.warning("%s: the ingredient lists failed", store, exc_info=True)
        await asyncio.to_thread(self._catalogue.ended, store, "lists", finished)
        log.info(
            "%s: %d ingredient lists, %s", store, read, "finished" if finished else "not finished"
        )
        return read

    async def _read_lists(self, store: str, until: float | None) -> tuple[int, bool]:
        """How many were read, and whether it came to the end."""
        until = time.monotonic() + LASTS if until is None else until
        first = (await asyncio.to_thread(self._first)).get(store, [])
        waiting = await asyncio.to_thread(
            self._catalogue.to_read, store, first, time.time() - REREAD
        )
        waiting = [p for p in waiting if is_food(p["name"], p["category"])]
        read, failed, found, finished = 0, 0, {}, True
        eaten: dict[str, nutrition.Values] = {}
        for n, p in enumerate(waiting):
            if time.monotonic() >= until or failed >= FAILS:
                # Out of time with a few left: they are the first to be read tomorrow.
                finished = failed < FAILS and (len(waiting) - n) * FEW <= len(waiting)
                break
            await self._pause(self._list_pause)
            try:
                page = await self._nemlig_get(NEMLIG.format(id=p["id"]))
                found[p["id"]] = tuple(from_nemlig(page))
                eaten[p["id"]] = nutrition.from_nemlig(page)
                read, failed = read + 1, 0
            except Stop:
                log.warning("%s: asked to stop", store)
                finished = False
                break
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                gone = isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404
                failed += not gone
            if len(found) >= 50:
                await asyncio.to_thread(self._catalogue.put_lists, store, found)
                await self._keep_nutrition(store, eaten)
                found, eaten = {}, {}
        if found:
            await asyncio.to_thread(self._catalogue.put_lists, store, found)
            await self._keep_nutrition(store, eaten)
        return read, finished and failed < FAILS

    async def all(self, lists: bool = True) -> None:
        """One store that fails does not cost the others theirs, or what we had from it."""

        async def one(store: str) -> None:
            await asyncio.to_thread(self._catalogue.started, store, "products")
            ok = False
            try:
                n = await self.products(store)
                ok = True
                log.info("%s: %d products", store, n)
            except Exception:
                log.warning("%s: the night's products failed", store, exc_info=True)
            await asyncio.to_thread(self._catalogue.ended, store, "products", ok)

        await asyncio.gather(*map(one, STORES))
        if lists:
            await self.lists()


_NO_FOOD = {"Husholdning", "Pleje", "Dyr"}


def is_food(name: str, category: str | None) -> bool:
    return not (not_food(name, category) or cat.section_of(category) in _NO_FOOD)


class StoreNight(BaseModel):
    """How the last night went in one store. Numbers only, and nothing about the households."""

    store: str
    state: Literal["ok", "running", "warn"]
    products: int
    products_at: datetime | None = Field(None, description="Hvornår alle varer sidst blev hentet.")
    products_ok: bool
    missing: int = Field(description="Madvarer, hvis varedeklaration ikke er læst for nylig.")
    empty: int = Field(description="Madvarer, som ingen varedeklaration har hos butikken.")
    lists_at: datetime | None = Field(None, description="Hvornår de sidst blev læst til ende.")
    lists_ok: bool


def report(catalogue: cat.Catalogue) -> list[StoreNight]:
    """For the administrator: the gluten answers are only as good as the night was."""
    now, fetched, runs = time.time(), catalogue.fetched(), catalogue.nights()

    def at(seconds: int | None) -> datetime | None:
        return datetime.fromtimestamp(seconds, UTC) if seconds else None

    def running(run: cat.Run | None) -> bool:
        return bool(run and run.ended is None)

    def went_well(run: cat.Run | None, last: int | None) -> bool:
        """Not when it was too long ago, or when the newest try failed."""
        return bool(last and now - last < LATE and (run is None or run.ok or running(run)))

    answer = []
    for store in STORES:
        goods, lists = runs.get((store, "products")), runs.get((store, "lists"))
        last = fetched.get(store)
        count, rows = catalogue.without_a_list(store, now - cat.FRESH)
        rows = [r for r in rows if is_food(r[0], r[1])]
        empty = sum(bool(r[2]) for r in rows)
        missing = len(rows) - empty
        # nemlig's are read one by one. The other two stores send them along with the products.
        lists_last = (lists.done if lists else None) if store == "nemlig" else last
        products_ok = went_well(goods, last)
        # A few pages that fail do not matter. Before the first night there is only the count.
        ended = products_ok if store != "nemlig" else lists is None or went_well(lists, lists.done)
        lists_ok = bool(count) and ended and missing * FEW <= count
        busy = running(goods) or running(lists)
        answer.append(StoreNight(
            store=store, products=count, products_at=at(last), products_ok=products_ok,
            state="running" if busy else "ok" if products_ok and lists_ok else "warn",
            missing=missing, empty=empty, lists_at=at(lists_last), lists_ok=lists_ok,
        ))  # fmt: skip
    return answer


def next_night(now: datetime) -> datetime:
    here = now.astimezone(DENMARK)
    day = here.date() if here.time() < START else here.date() + timedelta(days=1)
    return datetime.combine(day, START, DENMARK).astimezone(UTC)


async def every_night(
    fetch: NightFetch, catalogue: cat.Catalogue, after: Callable[[], Any]
) -> None:
    """At once when what we have is old, and then every night. ``after``: tidying up."""
    await asyncio.to_thread(catalogue.interrupted)
    had = await asyncio.to_thread(catalogue.fetched)
    await asyncio.to_thread(catalogue.prepare)
    now = len(had) < 3 or time.time() - min(had.values()) > OLD
    if not now and await asyncio.to_thread(catalogue.without_places):
        # Once, after an update: only the products. The ingredient lists from the night still hold.
        try:
            await fetch.all(lists=False)
            await asyncio.to_thread(catalogue.prepare)
        except Exception:
            log.warning("the shelves could not be fetched", exc_info=True)
    while True:
        if not now:
            wait = next_night(datetime.now(UTC)) - datetime.now(UTC)
            await asyncio.sleep(wait.total_seconds() + random.uniform(0, SPREAD))
        now = False
        try:
            await fetch.all()
            await asyncio.to_thread(catalogue.prepare)
            await asyncio.to_thread(after)
        except Exception:
            log.warning("the night's work failed", exc_info=True)


def first_to_read(kept: Path) -> list[str]:
    """What has been about to go in a cart: the products whose lists were read one by one."""
    try:
        data = json.loads(kept.read_text(encoding="utf-8"))
        return sorted(data, key=lambda k: data[k][0], reverse=True)
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return []
