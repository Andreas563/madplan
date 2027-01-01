"""The menus under Indkøb: Drikkevarer, Dagligvarer, Færdigretter, Sødt og salt and Baby og barn, in one store.

They read the night's catalogue and ask no store. ``fields.py`` says which field a product stands
under. With no field turned on, a menu shows what is on offer, and the household's favourites.

Gluten and allergies are checked like everywhere else: what has them is left out and counted, and
what cannot be told is marked. There is one exception, the household's own wish: when they turn on
one kind of beer (IPA, pilsner ...), the ordinary ones are listed too, on their own and marked,
because one of them drinks it. "Øl" alone and the offers never show them (``groceries.py``).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from typing import Any

from pydantic import BaseModel, Field

from . import allergy, favourites, fields, ready
from .catalogue import Catalogue, on_offer, section_of
from .gluten import GlutenStatus, product_key
from .groceries import Found, Grocery, Regular, as_found, beer_with_gluten, choose, rate
from .matching import same_grocery
from .night_prices import candidates
from .offers import OfferProduct
from .offers_tab import short_size
from .omit import found_in
from .ordinary import term
from .profile import Profile
from .recipes import ReadyMeal, all_recipes
from .shelves import MOST_FOUND, words_of

PAGE = 24
MOST = 60  # beers with gluten
# With no field on, the daily goods show offers on these. A corkscrew at half price helps nobody.
_EVERYDAY = ("mejeri", "frugt", "brod", "palaeg", "kod", "kolonial", "frost", "kaffe", "vask")
_NO_STAPLE = {"Baby", "Dyr", "Husholdning", "Pleje", "Slik & snacks"}
_ASKED = {"peber": "sort peber"}  # what to look for, when the name alone finds something else
ALWAYS = ("salt", "peber", "olivenolie", "rapsolie", "eddike", "sukker")


class Kind(BaseModel):
    key: str
    name: str


class MenuField(Kind):
    icon: str = Field(description="En vare, hvis ikon passer til feltet.")
    kinds: list[Kind] = Field(default_factory=list)
    ages: list[str] = Field(default_factory=list, description="Kun under boern: aldersgrupperne.")


class MenuProduct(Found):
    good: str = Field(description="Navnet på indkøbslisten: med mærke og størrelse.")
    query: str = Field(description="Det, vi leder efter i de andre butikker.")
    offer: bool = False


class Staple(BaseModel):
    """Something the recipes expect them to have. On the list by its name, as from a dish."""

    name: str
    query: str
    product: Found | None = Field(None, description="Den vare, butikken har til det.")


class Menu(BaseModel):
    store: str
    products: list[MenuProduct] = Field(default_factory=list)
    with_gluten: list[MenuProduct] = Field(default_factory=list, description="Kun øl.")
    staples: list[Staple] = Field(default_factory=list)
    hidden: int = Field(0, description="Varer med gluten eller allergener, som ikke vises.")
    next: int | None = Field(None, description="Der er flere: spørg igen med dette offset.")
    updated: datetime | None = Field(None, description="Hvornår butikken er hentet.")


def menus() -> dict[str, list[MenuField]]:
    return {
        key: [
            MenuField(key=f.key, name=f.name, icon=f.icon, ages=list(f.ages),
                      kinds=[Kind(key=k.key, name=k.name) for k in f.kinds])
            for f in shown
        ]
        for key, shown in fields.MENUS.items()
    }  # fmt: skip


def known(menu: str, wanted: Iterable[str]) -> list[str]:
    """Those of the fields that the menu has."""
    keys = {k for f in fields.MENUS[menu] for k in (f.key, *(kind.key for kind in f.kinds))}
    return [w for w in dict.fromkeys(wanted) if w in keys]


def _saving(p: dict[str, Any]) -> Decimal:
    before = Decimal(p["before_price"] or 0)
    return (before - Decimal(p["price"])) / before if before else Decimal(0)


def _favourite(store: str, profile: Profile):
    """Whether a product is one of their favourites. By its number, or by what they have said."""
    likes = [f for f in profile.favourite_products if not f.only]
    ids = {pin.id for f in likes if (pin := f.pins.get(store))}
    # Known by a brand or a need. Looked at for each product, so only the few that can be.
    other = [f for f in likes if not f.exact and (f.brand or f.needs) and store not in f.pins]
    return lambda p: p["id"] in ids or any(favourites.fits(f, store, p) for f in other)


def _shown(store: str, p: dict[str, Any], profile: Profile, verdict: Any) -> MenuProduct:
    found = as_found(store, p, profile, verdict)
    title, brand, size = found.title, found.brand, short_size(found.size)
    full = f"{brand} {title}" if brand and brand.lower() not in title.lower() else title
    # The size is part of the name: one can and six of them are two different goods.
    size = f" {size}" if size and any(c.isdigit() for c in size) else ""
    return MenuProduct(
        **found.model_dump(), good=f"{full[: 60 - len(size)].strip()}{size}"[:60],
        query=full[:60], offer=on_offer(p),
    )  # fmt: skip


def _search(
    catalogue: Catalogue, store: str, under: Iterable[str], words: list[tuple[str, ...]]
) -> list[dict[str, Any]]:
    """The products under these fields that have all the words, the best first."""
    found = catalogue.find([store], words, most=MOST_FOUND)
    stands = catalogue.fields_of(store, [p["id"] for p in found])
    under = set(under)
    return [
        {**p, "fields": f" {' '.join(keys)} "}
        for p in found
        if under & set(keys := stands.get(p["id"], []))
    ]


def show(
    catalogue: Catalogue,
    profile: Profile,
    menu: str,
    store: str,
    wanted: Iterable[str] = (),
    offset: int = 0,
    query: str = "",
) -> Menu:
    """What one store has in the fields that are turned on, or in the whole menu when they search.
    Slow enough to run in a thread."""
    at = catalogue.fetched().get(store)
    answer = Menu(store=store, updated=datetime.fromtimestamp(at, UTC) if at else None)
    ages = {m.age_group for m in profile.members}
    mine = [f for f in fields.MENUS[menu] if menu != fields.CHILD or ages & set(f.ages)]
    everything = [f.key for f in mine]
    if not everything:
        return answer  # no baby or child in the household
    on = [k for k in known(menu, wanted) if menu != fields.CHILD or k in everything]
    under = on or everything
    words = words_of(catalogue, [store], query)
    if not offset and (fields.STAPLES in on or (words and not on and menu == fields.DAILY)):
        answer.staples = staples(catalogue, profile, store, words)
    blocked, omit = set(profile.blocked_products), profile.omitted()
    liked = _favourite(store, profile)
    dislikes = profile.all_dislikes()
    beers = profile.gluten_free and {k for k in on if k.startswith("ol-")} - {"ol-glutenfri"}
    # The store may write "glutenfri" where only the gluten check looks, so it says what that is.
    look = {"ol" if k == "ol-glutenfri" and profile.gluten_free else k for k in under}
    beer_field = profile.gluten_free and "ol" in {k.split("-")[0] for k in under}

    def wide(p: dict[str, Any]) -> bool:
        return menu != fields.DAILY or any(f" {k} " in p["fields"] for k in _EVERYDAY)

    def free_beer(p: dict[str, Any]) -> bool:
        return " ol " not in p["fields"] or fields.says_gluten_free(
            p["name"], p["size"], p["brand"], *p["labels"]
        )

    seen: list[tuple[tuple, dict[str, Any], Any]] = []
    gluten: list[dict[str, Any]] = []
    found = _search(catalogue, store, look, words) if words else catalogue.in_fields(store, look)
    for n, p in enumerate(found):
        favourite = liked(p)
        if not on and not words and not favourite and not (on_offer(p) and wide(p)):
            continue
        if (
            Decimal(p["price"]) <= 0
            or product_key(store, p["id"]) in blocked
            or found_in(p["name"], omit)
        ):
            continue
        # Not offered to them. What they search for or have a heart on is their own choice.
        if (
            not words
            and not favourite
            and found_in(
                f"{p['name']} {p.get('declaration') or ''}" if menu == fields.READY else p["name"],
                dislikes,
            )
        ):
            continue
        verdict = rate(store, p, profile)
        if verdict and verdict.status == GlutenStatus.CONTAINS:
            if beers and p["available"] and beer_with_gluten(p, profile):
                gluten.append(p)
            else:
                answer.hidden += 1
            continue
        if beer_field and verdict and verdict.status != GlutenStatus.SAFE and not free_beer(p):
            answer.hidden += 1  # on the beer shelf, and nothing says that it is gluten-free
            continue
        unsure = bool(verdict and verdict.status != GlutenStatus.SAFE)
        order = (
            not favourite, not p["available"], not on_offer(p), unsure, -_saving(p),
            p["name"].lower(), p["id"],
        )  # fmt: skip
        if words:  # what they asked for before what only has the word in it
            named = same_grocery(query, p["name"], f"{p['size'] or ''} {p['brand'] or ''}")
            order = (not favourite, not named, *order[1:4], n)
        seen.append((order, p, verdict))
    seen.sort(key=lambda s: s[0])
    page = seen[offset : offset + PAGE]
    answer.products = [_shown(store, p, profile, verdict) for _, p, verdict in page]
    if offset + PAGE < len(seen):
        answer.next = offset + PAGE
    if not offset:
        gluten.sort(key=lambda p: (not on_offer(p), -_saving(p), p["name"].lower()))
        answer.with_gluten = [
            _shown(store, p, profile, rate(store, p, profile)) for p in gluten[:MOST]
        ]
    return answer


# Sweets and snacks, when the household has hidden them ---------------------------------------


def treats(catalogue: Catalogue | None, offers: Iterable[OfferProduct]) -> set[tuple[str, str]]:
    """Which of these offers stand under Sødt og salt, as (store, id)."""
    offers, found = list(offers), set()
    for store in {o.store for o in offers}:
        mine = [o for o in offers if o.store == store]
        known = catalogue.fields_of(store, [o.id for o in mine]) if catalogue else {}
        for o in mine:
            keys = known.get(o.id) or fields.fields_of(o.name, o.size, o.category or o.aisle, None)
            if fields.is_sweet(keys) or (not known.get(o.id) and fields.sweet_name(o.name)):
                found.add((store, o.id))
    return found


def treat_goods(catalogue: Catalogue | None, goods: Iterable[Regular]) -> set[str]:
    """Which of the goods they have bought before stand there, by their id."""
    found = set()
    for good in goods:
        pins = good.pins.items() if catalogue else ()
        known = [k for store, pin in pins for k in catalogue.fields_of(store, [pin.id]).values()]
        if any(map(fields.is_sweet, known)) if any(known) else fields.sweet_name(good.name):
            found.add(good.id)
    return found


# Ready meals as dinners ----------------------------------------------------------------------


def as_meal(store: str, p: dict[str, Any], profile: Profile) -> ReadyMeal:
    found = as_found(store, p, profile, None)
    return ready.meal_of(p, found.title, found.brand, on_offer(p))


def meals(catalogue: Catalogue, profile: Profile, store: str) -> list[ReadyMeal]:
    """The ready meals the app may put in a plan itself: only those that are sure to be fine for
    them. Favourites first, then offers."""
    blocked, omit = set(profile.blocked_products), profile.omitted()
    unwanted = [*omit, *profile.all_dislikes()]
    liked, avoids = _favourite(store, profile), profile.avoids()
    found: list[tuple[tuple, ReadyMeal]] = []
    for p in catalogue.in_fields(store, [f.key for f in fields.MENUS[fields.READY]]):
        if (
            Decimal(p["price"]) <= 0
            or not p["available"]
            or not ready.is_meal(p)
            or (profile.rules.no_soup and "suppe" in p["name"].lower())
            or product_key(store, p["id"]) in blocked
            or found_in(f"{p['name']} {p.get('declaration') or ''}", unwanted)
            or (avoids and allergy.check(p, avoids).has)
        ):
            continue
        verdict = rate(store, p, profile)
        if verdict and verdict.status != GlutenStatus.SAFE:
            continue
        order = (not liked(p), not on_offer(p), -_saving(p), Decimal(p["price"]), p["id"])
        found.append((order, as_meal(store, p, profile)))
    return [m for _, m in sorted(found, key=lambda f: f[0])]


def one_meal(catalogue: Catalogue, profile: Profile, store: str, pid: str) -> ReadyMeal | None:
    """One they chose themselves. The label may be unsure, and then the list says so."""
    found = catalogue.in_fields(store, [f.key for f in fields.MENUS[fields.READY]])
    p = next((p for p in found if p["id"] == pid), None)
    if p is None or Decimal(p["price"]) <= 0 or product_key(store, pid) in profile.blocked_products:
        return None
    verdict = rate(store, p, profile)
    if verdict and verdict.status == GlutenStatus.CONTAINS:
        return None
    return as_meal(store, p, profile)


# What the recipes expect them to have -------------------------------------------------------


@lru_cache(maxsize=1)
def _in_the_recipes() -> tuple[str, ...]:
    """The names a "+" at the ingredient puts on the list, the most used first."""
    used: dict[str, int] = {}
    for recipe in all_recipes():
        for i in recipe.ingredients:
            if i.pantry:
                name = (i.shop_as or i.name).lower()
                used[name] = used.get(name, 0) + 1
    return tuple(sorted(used, key=lambda n: -used[n]))


def staple_names(profile: Profile) -> list[str]:
    asked, omit = profile.allergies(), profile.omitted()
    names = [*ALWAYS, *_in_the_recipes(), *(p.strip().lower() for p in profile.pantry)]
    if profile.ordinary:
        names = [term(n) for n in names]
    # "karry (ren krydderiblanding)" is a note to the cook, beside plain "karry".
    names = [
        n for n in dict.fromkeys(names) if n and n.split(" (")[0] not in names[: names.index(n)]
    ]
    return [
        n[:1].upper() + n[1:]
        for n in names
        if not allergy.check({"name": n}, asked).has and not found_in(n, omit)
    ]


def staples(
    catalogue: Catalogue, profile: Profile, store: str, words: Iterable[tuple[str, ...]] = ()
) -> list[Staple]:
    """Each with the product the app would buy: the same choice as when the list is priced.
    ``words``: only those with all of them in the name."""
    out = []
    for name in staple_names(profile):
        if not all(any(w in name.lower() for w in some) for some in words):
            continue
        query = _ASKED.get(name.lower(), name.lower())[:60]
        found = [
            p for p in candidates(catalogue, store, query, profile)
            if section_of(p["category"]) not in _NO_STAPLE
        ]  # fmt: skip
        line = choose(Grocery(name=name[:60], query=query), store, found, profile)
        chosen = line.product and next((p for p in found if p["id"] == line.product.id), None)
        product = as_found(store, chosen, profile, rate(store, chosen, profile)) if chosen else None
        out.append(Staple(name=name[:60], query=query, product=product))
    return out
