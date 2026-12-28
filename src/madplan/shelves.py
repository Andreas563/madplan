"""The page with every product: search all the stores at once, or walk along one of the aisles.

It reads the night's catalogue and asks no store, so it answers at once. The household's own rules
hold here too: what has gluten or their allergens is left out and counted, what they never buy is
left out, and what cannot be told is marked."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from itertools import islice

from pydantic import BaseModel, Field

from .catalogue import SECTION_NAMES, Catalogue
from .foodwords import _roots
from .gluten import GlutenStatus, product_key
from .groceries import Found, as_found, rate
from .matching import divided, first_part, is_fresh, right_aisle, same_grocery, special
from .omit import found_in
from .profile import Profile

PAGE = 40
MOST_FOUND = 1500  # by a search, before they are put in order
MOST_RATED = 300  # of those, that can be shown. After that, a better word helps more.
MOST_WALKED = 8000  # along one aisle


class Shelf(BaseModel):
    products: list[Found] = Field(default_factory=list)
    hidden: int = Field(0, description="Varer med gluten eller allergener, som ikke vises.")
    more: bool = Field(False, description="Der er flere: spørg igen med offset.")
    next: int = Field(0, description="Næste offset.")
    updated: datetime | None = Field(None, description="Hvornår den ældste butik er hentet.")
    sections: list[str] = SECTION_NAMES


def forms(word: str) -> tuple[str, ...]:
    """ "Kartoffel" also finds "Kartofler"."""
    word = word.lower()
    return (word, *sorted(r for r in _roots(word) if len(r) >= 4 and r != word))


# REMA has no aisle for cold cuts, and the names only say how they are cut.
_ALSO = {"pålæg": ("pålæg", "skiver", "skåret")}


def _as_two(catalogue: Catalogue, stores: list[str], word: str) -> list[tuple[str, ...]] | None:
    """A compound no product has, as two words that products do have together: "kyllingepålæg" as
    "kyllinge pålæg". The usual last parts are tried first, then every place it can be divided."""

    def both(first: str, last: str) -> list[tuple[str, ...]]:
        return [first_part(first), _ALSO.get(last) or forms(last)]

    if (usual := divided(word)) and catalogue.find(stores, two := both(*usual.split()), most=1):
        return two
    tries = [both(word[:n], word[n:]) for n in range(4, len(word) - 3)]
    counted = [(len(catalogue.find(stores, two, most=50)), two) for two in tries]
    most, two = max(counted, key=lambda c: c[0], default=(0, None))
    return two if most else None


def words_of(catalogue: Catalogue, stores: list[str], query: str) -> list[tuple[str, ...]]:
    """The words to search for, each in its forms. One that finds nothing is divided in two."""
    found: list[tuple[str, ...]] = []
    for word in re.findall(r"[^\W_]+", query.lower())[:6]:
        known = forms(word)
        if len(word) >= 7 and not catalogue.find(stores, [known], most=1):
            found += _as_two(catalogue, stores, word) or [known]
        else:
            found.append(known)
    return found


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
) -> Shelf:
    """``offers``: only what is on offer. ``bulk``: only what is cheaper when you buy more.
    ``sure``: without what they must check themselves."""
    stores = [s for s in profile.stores if store in (None, s)]
    known = {s: at for s, at in catalogue.fetched().items() if s in stores}
    answer = Shelf(updated=datetime.fromtimestamp(min(known.values()), UTC) if known else None)
    words = words_of(catalogue, stores, query)
    found = catalogue.find(
        stores, words, section, offers,
        MOST_FOUND if words else MOST_WALKED, bulk,
    )  # fmt: skip
    blocked, omit = set(profile.blocked_products), profile.omitted()

    def fits(p: dict) -> tuple:
        details = f"{p['size'] or ''} {p['brand'] or ''}"
        return (
            not same_grocery(query, p["name"], details),
            not right_aisle(query, p["name"], p["category"]),
            special(query, p["name"], details),
            not is_fresh(p["category"]),  # potatoes before potatoes in a jar
            not p["available"],
        )

    query = " ".join(w[0] for w in words)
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
            not f.favourite, not same_grocery(query, f.name, f"{f.size or ''} {f.brand or ''}"),
            bool(f.gluten and f.gluten.status != GlutenStatus.SAFE),
        ))  # fmt: skip
    return answer
