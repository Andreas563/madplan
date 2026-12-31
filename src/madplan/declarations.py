"""The ingredient lists ("varedeklarationer") from the stores' own product pages.

handle-mcp gives names, prices and marks, but not ingredients, so this asks the same public
addresses as the stores' websites do. No login, no cookies and nothing about the household is
sent: only product numbers.

The night's work (``night.py``) has read most of them already, and then no store is asked. Gentle
with the stores: of the rest, only products we are about to choose are looked up, a few at a time,
and each answer is kept as long as the night's (``catalogue.FRESH``). Safe when it fails: no answer means no ingredient list, and then
the product is judged by its name, as before (``gluten.classify_product``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, NamedTuple, Protocol, get_args

import httpx

from . import allergy, openfoodfacts
from .catalogue import FRESH, Catalogue, List
from .files import write_whole
from .gluten import list_finding, list_mark, plain_list
from .ingredients import Finding, adds_up, clean_text
from .profile import Allergen, Diet

log = logging.getLogger(__name__)

KEEP = FRESH  # recipes change, so an old list is asked for again
KEEP_EMPTY = 24 * 3600
MAX_KEPT = 5000
MAX_BYTES = 2_000_000  # one answer
AT_ONCE = 4
TIMEOUT = 10.0
DEADLINE = 25.0  # for one round of look-ups in one store
REST = 300.0  # a store that fails is left alone for a while

NEMLIG_TOKEN = "https://www.nemlig.com/webapi/Token"
NEMLIG = "https://webapi.prod.knl.nemlig.it/productbff/api/web/productDetails/{id}"
REMA = "https://api.digital.rema1000.dk/api/v3/products/{id}"
# The search-only key that bilkatogo.dk sends to every visitor. Not a secret.
BILKA = "https://f9vbjlr1bk-dsn.algolia.net/1/indexes/*/queries"
BILKA_HEADERS = {
    "x-algolia-application-id": "F9VBJLR1BK",
    "x-algolia-api-key": "1deaf41c87e729779f7695c00f190cc9",
}
BILKA_INDEX = "prod_BILKATOGO_PRODUCTS"
BILKA_BATCH = 50

_ID = re.compile(r"\d{1,12}")
_MARK = re.compile(r"\*\*Mærkninger:\*\*([^\n]*)")
_GLUTEN_FREE = re.compile(r"gluten\s*-?\s*fri", re.IGNORECASE)
_GTIN = re.compile(r'gtin\\?"\s*:\s*\\?"(\d{8,14})')
_NEEDS = [*get_args(Allergen), *get_args(Diet)]


class Declaration(NamedTuple):
    text: str = ""
    gluten_free: bool = False  # the store's own "Glutenfri" mark


class DeclarationSource(Protocol):
    async def fetch(self, store: str, ids: list[str]) -> dict[str, Declaration]: ...


class _Expired(Exception):
    """nemlig's short-lived visitor token must be renewed."""


# Reading the answers. Each raises on another shape than we know, and then nothing is used. ------


def _in_the_description(text: str) -> str:
    """nemlig has the ingredients of some fresh mixes only in the description: "Broccoli 30 %,
    Spidskål 20 % ...". It counts when the shares are 100 % together and all of it is plain food.
    The rest of a description is never read: it tells what the product goes with."""
    for line in clean_text(text).splitlines():
        words = re.sub(r"[\d.,]+\s*%|[^\w\s]", " ", line.lower())
        if adds_up(line) and plain_list(words):
            return line.strip()
    return ""


def from_nemlig(data: Any) -> Declaration:
    product = data["product"]
    parts = [clean_text(b.get("content")) for b in product.get("detailDeclaration") or []]
    if not any(parts):
        parts = [_in_the_description(product.get("detailDescription") or "")]
    marks = _MARK.search(product.get("detailGeneral") or "")
    free = bool(marks) and any(_GLUTEN_FREE.fullmatch(m.strip()) for m in marks[1].split(","))
    return Declaration("\n".join(p for p in parts if p), free)


def from_rema(data: Any) -> Declaration:
    product = data["data"]
    names = [str(x.get("name") or "") for x in product.get("labels") or []]
    return Declaration(
        clean_text(product.get("declaration")),
        any(_GLUTEN_FREE.fullmatch(n.strip()) for n in names),
    )


def from_bilka(data: Any) -> dict[str, Declaration]:
    found = {}
    for hit in data["results"][0]["hits"]:
        parts = [
            clean_text(item.get("value"))
            for info in hit.get("infos") or []
            if info.get("code") == "ingredients"
            for item in info.get("items") or []
        ]
        found[str(hit["objectID"])] = Declaration("\n".join(p for p in parts if p))
    return found


class Declarations:
    """Looks ingredient lists up, and keeps them in a file that all households share: it only
    holds public facts about products."""

    def __init__(
        self,
        path: Path,
        proxy: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        night: Catalogue | None = None,
    ) -> None:
        self._path = path
        self._night = night
        options: dict[str, Any] = {
            "timeout": TIMEOUT, "follow_redirects": False,
            "headers": {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible)"},
        }  # fmt: skip
        if transport:
            options["transport"] = transport
        self._direct = httpx.AsyncClient(**options)
        # BilkaToGo and REMA 1000 refuse servers abroad (docs/HOSTING.md)
        self._danish = httpx.AsyncClient(**options, proxy=proxy) if proxy else self._direct
        self._kept: dict[str, list[Any]] = self._load()  # "store:id" -> [time, text, gluten_free]
        self._token: str | None = None
        self._token_lock = asyncio.Lock()
        self._slots = asyncio.Semaphore(AT_ONCE)
        self._resting: dict[str, float] = {}
        self._off = openfoodfacts.OpenFoodFacts(
            path.with_name(openfoodfacts.FILE), self._barcodes, self._off_json
        )

    async def _off_json(self, url: str, params: dict[str, str], headers: dict[str, str]) -> Any:
        return await self._json(self._direct, "GET", url, params=params, headers=headers)

    async def doubts(self, store: str, products: list[dict[str, Any]]) -> dict[str, list[str]]:
        """What Open Food Facts says the doubtful ones hold, by product number."""
        marks = {
            str(p.get("id")): list_mark(p.get("declaration")) or ""
            for p in products
            if _ID.fullmatch(str(p.get("id"))) and _in_doubt(p)
        }
        return await self._off.look_up(store, marks)

    def _load(self) -> dict[str, list[Any]]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {
            k: v
            for k, v in (data.items() if isinstance(data, dict) else ())
            if isinstance(v, list) and [type(x) for x in v] in ([int, str, bool],)
        }

    def _save(self) -> None:
        newest = sorted(self._kept.items(), key=lambda kv: kv[1][0], reverse=True)[:MAX_KEPT]
        self._kept = dict(newest)
        try:
            write_whole(self._path, json.dumps(self._kept, ensure_ascii=False))
        except OSError:
            log.warning("could not save the ingredient lists", exc_info=True)

    def _known(self, store: str, pid: str) -> Declaration | None:
        kept = self._kept.get(f"{store}:{pid}")
        if kept is None:
            return None
        age = time.time() - kept[0]
        return Declaration(kept[1], kept[2]) if age < (KEEP if kept[1] else KEEP_EMPTY) else None

    async def fetch(self, store: str, ids: list[str]) -> dict[str, Declaration]:
        """The ingredient lists we could get. A product that is left out could not be read.

        A list that named gluten counts until there is a new one to read: a look-up that fails
        must never make the product fine again."""
        ids = [i for i in dict.fromkeys(ids) if _ID.fullmatch(i)]
        if self._night:
            for i, kept in (await asyncio.to_thread(self._night.lists, store, ids)).items():
                self._from_the_night(f"{store}:{i}", kept)
        found = {i: d for i in ids if (d := self._known(store, i)) is not None}
        ask = [i for i in ids if i not in found]
        bad = {i: d for i in ask if (d := self._named_gluten(store, i))}
        if not ask or time.monotonic() < self._resting.get(store, 0):
            return {**found, **bad}
        new: dict[str, Declaration] = {}
        jobs = self._jobs(store, ask, new)
        try:
            async with asyncio.timeout(DEADLINE):
                results = await asyncio.gather(*jobs, return_exceptions=True)
        except TimeoutError:
            results = [TimeoutError()]
        failed = [r for r in results if isinstance(r, Exception)]
        if failed:
            log.warning("%s: %d ingredient look-ups failed: %r", store, len(failed), failed[0])
        if failed and not new:
            self._resting[store] = time.monotonic() + REST
        for pid in bad:
            if pid in new and list_finding(*new[pid]) == Finding.UNREADABLE:
                del new[pid]
        if new:
            now = int(time.time())
            for pid, d in new.items():
                self._kept[f"{store}:{pid}"] = [now, d.text, d.gluten_free]
            self._save()
            if self._night:
                await asyncio.to_thread(self._night.put_lists, store, new)
        return {**found, **bad, **new}

    def _from_the_night(self, key: str, new: List) -> None:
        """The newest of the two counts. It is only kept here until the next look-up is saved."""
        kept = self._kept.get(key)
        # 0: the product has changed since the list was read (``catalogue``): ask the store again.
        if kept is None or kept[0] < new.read or not new.read:
            self._kept[key] = [new.read, new.text, new.gluten_free]

    def _named_gluten(self, store: str, pid: str) -> Declaration | None:
        """The list we have, however old, when it names gluten."""
        kept = self._kept.get(f"{store}:{pid}")
        if kept is None or list_finding(kept[1], kept[2]) != Finding.GLUTEN:
            return None
        return Declaration(kept[1], kept[2])

    def _jobs(self, store: str, ids: list[str], new: dict[str, Declaration]) -> list[Any]:
        if store == "bilkatogo":
            return [
                self._bilka(ids[n : n + BILKA_BATCH], new) for n in range(0, len(ids), BILKA_BATCH)
            ]
        one = {"nemlig": self._nemlig, "rema1000": self._rema}.get(store)
        return [one(pid, new) for pid in ids] if one else []

    async def _json(self, client: httpx.AsyncClient, method: str, url: str, **more: Any) -> Any:
        async with self._slots, client.stream(method, url, **more) as resp:
            if resp.status_code == 401:
                raise _Expired
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            body = bytearray()
            async for part in resp.aiter_bytes():
                body += part
                if len(body) > MAX_BYTES:
                    raise ValueError("answer too large")
        return json.loads(body)

    async def _nemlig(self, pid: str, new: dict[str, Declaration]) -> None:
        found: dict[str, Any] = {}
        await self._nemlig_product(pid, found)
        new[pid] = from_nemlig(found[pid]) if found[pid] else Declaration()

    async def _nemlig_product(self, pid: str, found: dict[str, Any]) -> None:
        for last in (False, True):
            async with self._token_lock:
                if self._token is None:
                    self._token = str(
                        (await self._json(self._direct, "GET", NEMLIG_TOKEN))["access_token"]
                    )
                token = self._token
            try:
                data = await self._json(
                    self._direct, "GET", NEMLIG.format(id=pid),
                    headers={"Authorization": f"Bearer {token}"},
                )  # fmt: skip
            except _Expired:
                if last:
                    raise
                if self._token == token:
                    self._token = None
                continue
            found[pid] = data
            return

    async def _barcodes(self, store: str, pid: str) -> list[str]:
        if store == "rema1000":
            data = await self._json(
                self._danish, "GET", REMA.format(id=pid), params={"include": "barcodes"}
            )
            return [str(c) for c in data["data"].get("barcodes") or []] if data else []
        if store == "bilkatogo":
            params = httpx.QueryParams({
                "query": "", "filters": f"objectID:{pid}",
                "attributesToRetrieve": json.dumps(["alternativeSearchWords"]),
                "attributesToHighlight": "[]",
            })  # fmt: skip
            body = {"requests": [{"indexName": BILKA_INDEX, "params": str(params)}]}
            data = await self._json(self._danish, "POST", BILKA, headers=BILKA_HEADERS, json=body)
            return [
                w.removeprefix("EAN")
                for hit in data["results"][0]["hits"]
                for w in hit.get("alternativeSearchWords") or []
                if str(w).startswith("EAN")
            ]
        if store == "nemlig":
            found: dict[str, Any] = {}
            await self._nemlig_product(pid, found)
            return _GTIN.findall(json.dumps(found.get(pid)))
        return []

    async def _rema(self, pid: str, new: dict[str, Declaration]) -> None:
        data = await self._json(
            self._danish, "GET", REMA.format(id=pid), params={"include": "declaration"}
        )
        new[pid] = from_rema(data) if data else Declaration()

    async def _bilka(self, ids: list[str], new: dict[str, Declaration]) -> None:
        params = httpx.QueryParams({
            "query": "", "hitsPerPage": len(ids),
            "filters": " OR ".join(f"objectID:{i}" for i in ids),
            "attributesToRetrieve": json.dumps(["infos"]),
        })  # fmt: skip
        body = {"requests": [{"indexName": BILKA_INDEX, "params": str(params)}]}
        data = await self._json(self._danish, "POST", BILKA, headers=BILKA_HEADERS, json=body)
        found = from_bilka(data)
        new.update({i: found.get(i, Declaration()) for i in ids})

    async def aclose(self) -> None:
        await self._direct.aclose()
        if self._danish is not self._direct:
            await self._danish.aclose()


def _in_doubt(p: dict[str, Any]) -> bool:
    """Whether the store's own list leaves a question open, for any household."""
    labelled = any(_GLUTEN_FREE.fullmatch(str(x)) for x in p.get("labels") or [])
    finding = list_finding(p.get("declaration") or "", labelled)
    return finding in (Finding.UNSURE, Finding.UNREADABLE) or bool(allergy.check(p, _NEEDS).unsure)


async def add_to(
    source: DeclarationSource | None, store: str, products: list[dict[str, Any]]
) -> None:
    """Put the ingredient list on each product, in place. "declaration" is there afterwards, also
    when nothing was found, so a product is only looked up once."""
    products = [p for p in products if "declaration" not in p]
    if source is None or not products:
        return
    found = await source.fetch(store, [str(p.get("id")) for p in products])
    for p in products:
        got = found.get(str(p.get("id")), Declaration())
        p["declaration"] = got.text
        if got.gluten_free:
            p["labels"] = [*(p.get("labels") or []), "Glutenfri"]
    if isinstance(source, Declarations):
        said = await source.doubts(store, products)
        for p in products:
            if found_in_it := said.get(str(p.get("id"))):
                p["off"] = found_in_it
