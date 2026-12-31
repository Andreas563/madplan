"""Open Food Facts (openfoodfacts.org, ODbL), asked only about products the store's own list
leaves in doubt. It may only rule a product out, never approve it (``allergy.rate``).

Only a barcode is sent. Each product is looked up once, also when nothing is found, and again only
when the store's ingredient list has changed. No answer at all is not kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from .files import write_whole

log = logging.getLogger(__name__)

FILE = "openfoodfacts.json"
URL = "https://world.openfoodfacts.org/api/v2/product/{code}"
HEADERS = {"User-Agent": "madplan/1.0"}
AT_MOST = 12  # new products in one round: Open Food Facts allows 100 barcodes a minute
CODES = 3  # a store may sell several makes under one number
DEADLINE = 10.0
REST = 300.0
MAX_KEPT = 20_000

_BARCODE = re.compile(r"\d{8,14}")
_ALLERGENS = {
    "gluten": "gluten", "crustaceans": "krebsdyr", "eggs": "æg", "fish": "fisk",
    "peanuts": "jordnødder", "soybeans": "soja", "milk": "mælk", "nuts": "nødder",
    "celery": "selleri", "mustard": "sennep", "sesame-seeds": "sesam",
    "sulphur-dioxide-and-sulphites": "sulfitter", "lupin": "lupin", "molluscs": "bløddyr",
}  # fmt: skip
_NOT = {"en:non-vegan": "vegansk", "en:non-vegetarian": "vegetar"}  # fish is not vegetarian

Json = Callable[..., Awaitable[Any]]
Codes = Callable[[str, str], Awaitable[list[str]]]


def contains(answer: Any) -> set[str]:
    """What Open Food Facts says the product holds. What it does not say means nothing."""
    product = answer.get("product") if isinstance(answer, dict) else None
    if not isinstance(product, dict):
        return set()
    said = {
        _ALLERGENS[t.removeprefix("en:")]
        for t in product.get("allergens_tags") or []
        if isinstance(t, str) and t.removeprefix("en:") in _ALLERGENS
    }
    return said | {_NOT[t] for t in product.get("ingredients_analysis_tags") or [] if t in _NOT}


class OpenFoodFacts:
    def __init__(self, path: Path, codes: Codes, fetch: Json) -> None:
        self._path, self._codes, self._json = path, codes, fetch
        self._kept: dict[str, list[Any]] = self._load()  # "store:id" -> [list mark, contains]
        self._resting = 0.0

    def _load(self) -> dict[str, list[Any]]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    async def look_up(self, store: str, marks: dict[str, str]) -> dict[str, list[str]]:
        """``marks``: product number -> a mark of its ingredient list."""
        found, ask = {}, []
        for pid, mark in marks.items():
            kept = self._kept.get(f"{store}:{pid}")
            if kept and kept[0] == mark:
                found[pid] = kept[1]
            else:
                ask.append(pid)
        if not ask or time.monotonic() < self._resting:
            return found
        new = 0
        try:
            async with asyncio.timeout(DEADLINE):
                for pid in ask[:AT_MOST]:
                    said: set[str] = set()
                    codes = [c for c in await self._codes(store, pid) if _BARCODE.fullmatch(c)]
                    for code in codes[:CODES]:
                        params = {"fields": "allergens_tags,ingredients_analysis_tags"}
                        said |= contains(await self._json(URL.format(code=code), params, HEADERS))
                    found[pid] = sorted(said)
                    self._kept[f"{store}:{pid}"] = [marks[pid], found[pid]]
                    new += 1
        except Exception:  # never stops the shopping
            log.warning("Open Food Facts: the look-up failed", exc_info=True)
            self._resting = time.monotonic() + REST
        if new:
            self._kept = dict(list(self._kept.items())[-MAX_KEPT:])
            try:
                write_whole(self._path, json.dumps(self._kept, ensure_ascii=False))
            except OSError:
                log.warning("could not save what Open Food Facts said", exc_info=True)
        return found
