"""What the stores answered a moment ago, so a changed plan only asks about what is new.

A look at prices and stock counts for ``FRESH`` seconds. After that, or when the household presses
"Opdater priser og lager", the stores are asked again. What a store's own cart says is sold out
always goes first. Kept in memory only, one for each household: prices follow their login.
"""

from __future__ import annotations

import copy
import time
from typing import Any

from . import favourites
from .profile import Profile

FRESH = 30 * 60
Raw = dict[str, Any]


def _question(item: str, name: str, profile: Profile) -> tuple:
    """What an answer depends on. Other wishes, allergies or diet: look again."""
    return (
        item, favourites.key_for(name, profile), profile.ordinary, profile.gluten_free,
        *profile.allergies(), "|", *profile.avoids(), "|", *sorted(profile.blocked_products), "|", *profile.omitted(),
    )  # fmt: skip


class StockMemory:
    def __init__(self) -> None:
        self._lines: dict[tuple[str, tuple], tuple[float, Raw]] = {}
        self._stores: dict[str, Raw] = {}  # fees and the like, from the latest answer
        self._gone: dict[tuple[str, str], float] = {}

    def forget(self) -> None:
        """They ask for a new look. A store's cart that said "sold out" is still right."""
        self._lines.clear()

    def sold_out(self, store: str, ids: set[str]) -> None:
        for pid in ids:
            self._gone[store, pid] = time.monotonic()

    def is_gone(self, store: str, pid: str) -> bool:
        return time.monotonic() - self._gone.get((store, pid), -FRESH) < FRESH

    def missing(self, store: str, items: dict[str, str], profile: Profile) -> tuple[str, ...]:
        """The lines to ask the store about. ``items``: {line: its name without the amount}."""
        now = time.monotonic()
        self._lines = {k: v for k, v in self._lines.items() if now - v[0] < FRESH}
        return tuple(
            i
            for i, name in items.items()
            if (store, _question(i, name, profile)) not in self._lines
        )

    def keep(self, raw: Raw, items: dict[str, str], profile: Profile) -> None:
        for store, quote in raw["stores"].items():
            if "error" in quote:
                continue
            self._stores[store] = {k: v for k, v in quote.items() if k not in ("lines", "missing")}
            for line in quote.get("lines", []):
                if (item := line.get("item")) in items:
                    key = store, _question(item, items[item], profile)
                    self._lines[key] = time.monotonic(), line

    def answer(self, store: str, items: dict[str, str], profile: Profile) -> Raw:
        """The store's whole answer, as if it had been asked about everything now."""
        lines = [
            self._without_gone(store, self._lines[store, _question(i, name, profile)][1])
            for i, name in items.items()
        ]
        return {**self._stores[store], "lines": lines, "missing": []}

    def _without_gone(self, store: str, line: Raw) -> Raw:
        line = copy.deepcopy(line)
        found = list(line.get("candidates") or [])
        for c in [*found, *([line["product"]] if line.get("product") else [])]:
            if self.is_gone(store, str(c.get("id"))):
                c["available"] = False
        return line
