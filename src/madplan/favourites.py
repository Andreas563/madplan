"""The products the household always wants: lactose-free milk from Arla, 3-ply toilet paper.

A favourite stands for a kind of good ("mælk"). It says what the product must be, a brand and
``needs`` such as "laktosefri", so it is found in every store though each has its own numbers. The
exact product, where they have chosen one, is in ``pins``.

There are two kinds:

* A *favourite* goes before every other product, also one on offer. When a store does not have it,
  the app buys another and says so.
* A *rule* (``only``): nothing else is ever bought. When the store does not say whether a product
  keeps the rule, the app does not guess: it says so, and the household chooses.

This only decides the order. Every product passes the gluten check and the allergies first, in
``basket.py`` and ``groceries.py``, and one that does not is never brought back here.
"""

from __future__ import annotations

import re
from enum import IntEnum
from typing import Any, NamedTuple

from .brands import maker
from .declarations import DeclarationSource, add_to
from .matching import same_grocery, special
from .profile import Favourite, Need, Profile

MOST = 40
READ = 10  # product pages to read in one store, to find the number of layers

_NEEDS: dict[str, re.Pattern[str]] = {
    "laktosefri": re.compile(r"la[ck]tose?\s*-?\s*fr(?:i|ee)|lactofree"),
    "økologisk": re.compile(r"\bøko(?:\b|log)"),
    "uden parfume": re.compile(r"parfumefri|(?:uden|u/|ingen)\s*parfume|uparfumeret"),
    "koffeinfri": re.compile(r"koffeinfri|decaf"),
    "sukkerfri": re.compile(r"sukkerfri|\bzero\b|(?:uden|u/)\s*(?:tilsat\s*)?sukker"),
    "hele bønner": re.compile(r"hele (?:kaffe)?bønner|kaffebønner"),
}
_LAYERS = re.compile(r"\b(\d)\s*-?\s*lag(?:s|et)?\b")
_LAYERS_ON_PAGE = re.compile(r"antal lag\W{0,8}(\d)")
_PAPER = re.compile(r"toiletpapir|toiletrulle|køkkenrulle|wc-?papir")
_MILK = re.compile(r"\b(?:let|mini|skummet|sød|laktosefri )mælk\b")
_MILK_DRINK = re.compile(r"\bmælkedrik\b")  # what a store may call lactose-free milk


class Standing(IntEnum):
    CHOSEN = 0  # the very product
    FAVOURITE = 1
    ALLOWED = 2  # nothing against it
    UNKNOWN = 3  # the store does not say whether it keeps a rule
    AGAINST = 4  # breaks a rule


class Wish(NamedTuple):
    """What the household has decided about one good."""

    rules: list[Favourite]
    likes: list[Favourite]

    @property
    def key(self) -> str:
        """Another key means that prices found before no longer hold."""
        return "|".join(
            f"{f.good}:{f.brand}:{','.join(sorted(f.needs))}:{f.only}:"
            + ",".join(f"{s}={p.id}" for s, p in sorted(f.pins.items()))
            for f in [*self.rules, *self.likes]
        )


def _text(product: dict[str, Any]) -> str:
    text = " ".join(str(product.get(k) or "") for k in ("name", "size", "brand")).lower()
    return _NEEDS["laktosefri"].sub("laktosefri", text)


def layers(product: dict[str, Any]) -> int | None:
    """How many layers the paper has. nemlig only says it on the product's page."""
    found = _LAYERS.search(_text(product))
    found = found or _LAYERS_ON_PAGE.search((product.get("declaration") or "").lower())
    return int(found[1]) if found else None


def is_paper(name: str) -> bool:
    return bool(_PAPER.search(name.lower()))


def stands_for(favourite: Favourite, name: str, details: str = "") -> bool:
    """Whether what they ask for is the kind of good that the favourite stands for."""
    if special(f"{favourite.name} {' '.join(favourite.needs)}", name, details):
        return False  # "hele kaffebønner" is not the favourite ground coffee
    return same_grocery(favourite.good, name, details)


def wish_for(name: str, profile: Profile) -> Wish | None:
    found = [f for f in profile.favourite_products if stands_for(f, name)]
    if not found:
        return None
    return Wish([f for f in found if f.only], [f for f in found if not f.only])


def key_for(name: str, profile: Profile) -> str | None:
    wish = wish_for(name, profile)
    return wish.key if wish else None


def _is_the_good(favourite: Favourite, product: dict[str, Any]) -> bool:
    name = _NEEDS["laktosefri"].sub("laktosefri", str(product.get("name") or "").lower())
    if favourite.good == "mælk" and "laktosefri" in favourite.needs:
        name = _MILK_DRINK.sub("mælk", name)
    details = " ".join(str(product.get(k) or "") for k in ("size", "brand"))
    return same_grocery(favourite.good, name, details)


def fits(favourite: Favourite, store: str, product: dict[str, Any]) -> bool | None:
    """Whether a product is the favourite, or keeps the rule. None: the store does not say."""
    pin = favourite.pins.get(store)
    if pin and str(product.get("id")) == pin.id:
        return True
    if not _is_the_good(favourite, product):
        return False
    text = _text(product)
    if favourite.brand:
        brand = f"{maker(store, product.get('brand'), product.get('size')) or ''} {text}".lower()
        if not re.search(rf"(?<!\w){re.escape(favourite.brand.lower())}(?!\w)", brand):
            return False
    elif not favourite.needs:
        return False  # only known by its number, in the stores where it was chosen
    unknown = False
    for need in favourite.needs:
        if need.endswith("-lags"):
            count = layers(product)
            if count is None:
                unknown = True
            elif count != int(need[0]):
                return False
        elif not _NEEDS[need].search(text):
            return False
    if not favourite.only and special(f"{favourite.name} {' '.join(favourite.needs)}", text):
        return False
    return None if unknown else True


def standing(wish: Wish, store: str, product: dict[str, Any]) -> Standing:
    kept = [fits(rule, store, product) for rule in wish.rules]
    if False in kept:
        return Standing.AGAINST
    if None in kept:
        return Standing.UNKNOWN
    pid = str(product.get("id"))
    if any((p := f.pins.get(store)) and p.id == pid for f in wish.likes):
        return Standing.CHOSEN
    liked = any(fits(f, store, product) for f in wish.likes)
    return Standing.FAVOURITE if liked else Standing.ALLOWED


def closeness(asked: str, product: dict[str, Any]) -> bool:
    """False is best: among several kinds of their milk, the one asked for, else "letmælk"."""
    name = str(product.get("name") or "").lower()
    kinds = _MILK.findall(asked.lower())
    if "mælk" not in name:
        return False
    return not any(k in name for k in kinds or ["letmælk"])


def title(wish: Wish) -> str:
    return wish.likes[0].name if wish.likes else ""


def rule_text(wish: Wish) -> str:
    return " og ".join(", ".join(r.needs) or r.name for r in wish.rules)


def missing_text(wish: Wish, store: str, products: list[dict[str, Any]]) -> str:
    """Why the favourite was not chosen."""
    ours = [p for p in products if standing(wish, store, p) <= Standing.FAVOURITE]
    if not ours:
        why = "blev ikke fundet i butikken"
    elif all(p.get("available") is False for p in ours):
        why = "er udsolgt"
    else:
        why = "passer ikke til jeres gluten- eller allergivalg her"
    return f"Jeres favorit, {title(wish)}, {why}."


def rule_note(wish: Wish, store: str, products: list[dict[str, Any]]) -> str:
    """Why nothing was chosen, when a rule stands in the way."""
    want = rule_text(wish)
    kept = [p for p in products if standing(wish, store, p) <= Standing.ALLOWED]
    if kept and all(p.get("available") is False for p in kept):
        return f"I har valgt altid {want}, og det er udsolgt her. Vælg selv en vare."
    if any(standing(wish, store, p) == Standing.UNKNOWN for p in products):
        return f"I har valgt altid {want}, men butikken oplyser det ikke. Vælg selv en vare."
    return f"I har valgt altid {want}, og det blev ikke fundet her. Vælg selv en vare."


def searches(wish: Wish, store: str) -> list[str]:
    """What to search the store for to find it."""
    found = []
    for f in wish.likes:
        if pin := f.pins.get(store):
            found.append(pin.name)
        needs = " ".join(f.needs)
        found += [f"{f.brand or ''} {needs} {f.good}", f"{needs} {f.good}"]
    found += [f"{r.good} {' '.join(r.needs)}" for r in wish.rules]
    return list(dict.fromkeys(" ".join(q.split())[:60] for q in found))


async def read_layers(
    source: DeclarationSource | None, wish: Wish, store: str, products: list[dict[str, Any]]
) -> None:
    """Read the product's page when only that says how many layers it has."""
    if any("-lags" in n for f in [*wish.rules, *wish.likes] for n in f.needs):
        unsure = [
            p for p in products
            if p.get("available") is not False and "declaration" not in p and layers(p) is None
            and any(fits(f, store, p) is None for f in [*wish.rules, *wish.likes])
        ]  # fmt: skip
        await add_to(source, store, unsure[:READ])


async def read_pages(
    source: DeclarationSource | None, profile: Profile, products: list[tuple[str, dict[str, Any]]]
) -> None:
    """Read the pages of paper on offer, when a rule needs the number of layers."""
    by_store: dict[str, list[dict[str, Any]]] = {}
    for store, p in products:
        if is_paper(p["name"]) and any(
            fits(f, store, p) is None for f in profile.favourite_products
        ):
            by_store.setdefault(store, []).append(p)
    for store, found in by_store.items():
        await add_to(source, store, found[:READ])


# Making one ---------------------------------------------------------------------------------


_KIND_OF_MILK = re.compile(r"\b(?:let|mini|skummet|sød)(?=mælk\b)")
_AMOUNT = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|stk|g|kg|ml|l|cl|rl)?(?!\w)|\bfedt\b")


def kind_of_good(asked: str, brand: str | None) -> str:
    """What a favourite stands for: "Arla laktosefri letmælk 1,5%" is about "mælk"."""
    text = " ".join(asked.lower().split())
    for pattern in [*_NEEDS.values(), _LAYERS, _AMOUNT, _KIND_OF_MILK]:
        text = pattern.sub("", text)
    if brand:
        text = re.sub(rf"(?<!\w){re.escape(brand.lower())}(?!\w)", "", text)
    text = " ".join(re.sub(r"[^\w\s-]", " ", text).split()).strip("- ")
    return text[:60] if len(text) >= 2 else " ".join(asked.lower().split())[:60]


def needs_of(product: dict[str, Any]) -> list[Need]:
    text = _text(product)
    found: list[Any] = [n for n, pattern in _NEEDS.items() if pattern.search(text)]
    count = layers(product) if is_paper(text) else None
    return [*found, f"{count}-lags"] if count and 2 <= count <= 5 else found


def make(good: str, store: str, product: dict[str, Any]) -> Favourite:
    """A favourite from the product they chose."""
    from .offers_tab import short_title
    from .profile import Pin

    brand = maker(store, product.get("brand"), product.get("size"))
    needs = needs_of(product)
    shown = short_title(product["name"])
    more = [n for n in needs if n not in _text({"name": shown})]
    if brand and brand.lower() in shown.lower():
        name = shown
    else:
        name = f"{brand} {shown[:1].lower()}{shown[1:]}" if brand else shown
    new = Favourite(
        good=kind_of_good(good, brand),
        name=" ".join([name, *more])[:100],
        brand=brand[:40] if brand else None,
        needs=needs,
    )
    if not _is_the_good(new, product):  # they searched for "arla", not for a good
        new.good = kind_of_good(shown, brand)
    new.pins = {store: Pin(id=str(product["id"]), name=product["name"][:200])}
    return new


def put(favourites: list[Favourite], new: Favourite) -> list[Favourite]:
    """With the new one. It takes the place of the old one for the same good, but a rule and a
    favourite can stand together. The same product in another store is added to the one we have."""
    same = next((f for f in favourites if f.good == new.good and f.only == new.only), None)
    if same and (same.brand or "").lower() == (new.brand or "").lower() and same.needs == new.needs:
        new = same.model_copy(update={"pins": {**same.pins, **new.pins}})
    return [*(f for f in favourites if f is not same), new]
