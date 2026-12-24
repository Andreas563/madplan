"""The page with every product: search all the stores at once, or walk along one of the aisles.

It reads the night's catalogue and asks no store, so it answers at once. The household's own rules
hold here too: what has gluten or their allergens is left out and counted, what they never buy is
left out, and what cannot be told is marked."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from itertools import islice

from pydantic import BaseModel, Field

from . import fields
from .catalogue import SECTION_NAMES, Catalogue
from .foodwords import _roots
from .gluten import GlutenStatus, product_key
from .groceries import Found, as_found, rate
from .matching import is_fresh, right_aisle, same_grocery, special
from .omit import found_in
from .profile import Profile

PAGE = 40
MOST_FOUND = 1500  # by a search, before they are put in order
MOST_RATED = 300  # of those, that can be shown. After that, a better word helps more.
MOST_WALKED = 8000  # along one aisle


class Shelf(BaseModel):
    products: list[Found] = Field(default_factory=list)
    first: int = Field(0, description="Så mange af dem hører til den menu, der søges fra.")
    hidden: int = Field(0, description="Varer med gluten eller allergener, som ikke vises.")
    more: bool = Field(False, description="Der er flere: spørg igen med offset.")
    next: int = Field(0, description="Næste offset.")
    updated: datetime | None = Field(None, description="Hvornår den ældste butik er hentet.")
    sections: list[str] = SECTION_NAMES


def forms(word: str) -> tuple[str, ...]:
    """ "Kartoffel" also finds "Kartofler"."""
    word = word.lower()
    return (word, *sorted(r for r in _roots(word) if len(r) >= 4 and r != word))


def browse(
    catalogue: Catalogue,
    profile: Profile,
    query: str = "",
    store: str | None = None,
    section: str | None = None,
    offers: bool = False,
    sure: bool = False,
    offset: int = 0,
    bulk: bool = False,
    menu: str | None = None,
) -> Shelf:
    """``offers``: only what is on offer. ``bulk``: only what is cheaper when you buy more.
    ``sure``: without what they must check themselves. ``menu``: what stands in it comes first."""
    stores = [s for s in profile.stores if store in (None, s)]
    known = {s: at for s, at in catalogue.fetched().items() if s in stores}
    answer = Shelf(updated=datetime.fromtimestamp(min(known.values()), UTC) if known else None)
    words = re.findall(r"[^\W_]+", query)[:6]
    found = catalogue.find(
        stores, [forms(w) for w in words], section, offers,
        MOST_FOUND if words else MOST_WALKED, bulk,
    )  # fmt: skip
    blocked, omit = set(profile.blocked_products), profile.omitted()
    mine: set[tuple[str, str]] = set()
    if menu:
        keys = {f.key for f in fields.MENUS[menu]}
        for s in stores:
            stands = catalogue.fields_of(s, [p["id"] for p in found if p["store"] == s])
            mine |= {(s, pid) for pid, under in stands.items() if keys & set(under)}

    def other(store: str, pid: str) -> bool:
        return (store, pid) not in mine

    def fits(p: dict) -> tuple:
        details = f"{p['size'] or ''} {p['brand'] or ''}"
        return (
            other(p["store"], p["id"]),
            not same_grocery(query, p["name"], details),
            not right_aisle(query, p["name"], p["category"]),
            special(query, p["name"], details),
            not is_fresh(p["category"]),  # potatoes before potatoes in a jar
            not p["available"],
        )

    if words:
        found = sorted(found, key=fits)[:MOST_RATED]

    def shown():
        """(place, product) for what this household may see."""
        for n, p in enumerate(found[offset:], offset + 1):
            if product_key(p["store"], p["id"]) in blocked or found_in(p["name"], omit):
                continue
            verdict = rate(p["store"], p, profile)
            if verdict and verdict.status == GlutenStatus.CONTAINS:
                answer.hidden += 1
            elif not (sure and verdict and verdict.status != GlutenStatus.SAFE):
                yield n, as_found(p["store"], p, profile, verdict)

    page = list(islice(shown(), PAGE + 1))
    answer.more = len(page) > PAGE
    answer.products = [f for _, f in page[:PAGE]]
    if answer.more:
        answer.next = page[PAGE - 1][0]
    if words:  # a favourite first, and what is sure to be fine before what is not
        answer.products.sort(key=lambda f: (
            other(f.store, f.id), not f.favourite, not same_grocery(query, f.name, f"{f.size or ''} {f.brand or ''}"),
            bool(f.gluten and f.gluten.status != GlutenStatus.SAFE),
        ))  # fmt: skip
    answer.first = sum(not other(f.store, f.id) for f in answer.products)
    return answer
