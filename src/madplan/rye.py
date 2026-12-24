"""Dinners of gluten-free rye bread with pålæg, for as many days as the household asks for.

There is no fixed recipe: each day gets up to three kinds of pålæg from ``TOPPINGS``, and the dish's
id says which ("rygbroed.aeg.makrel"), so a saved plan can always be read again.

What is chosen, in order:

1. Only what the household can have: gluten, allergies, dislikes and never-buy work as for every
   other dish. The bread is always asked for as gluten-free (``ordinary.py`` reads it otherwise).
2. Pålæg on offer. The offer itself must be sure to be gluten-free: its ingredient list is read
   first (``read_offers``), and one that is still open is not called an offer.
3. What they usually buy: their favourites, and the goods they have bought before.
4. What they like, then what most households buy (the order of ``TOPPINGS``).

At most one kind from each food group while there are others, so it is never all cold cuts.
This only suggests. What is put in the cart goes through the full check in ``basket.py``.
"""

from __future__ import annotations

import asyncio
import random
from collections import Counter
from collections.abc import Callable, Iterable
from functools import lru_cache
from itertools import combinations, zip_longest
from typing import NamedTuple

from . import allergy
from .declarations import DeclarationSource, add_to
from .gluten import GlutenStatus
from .matching import same_grocery
from .offers import COLD_CATEGORIES, IndexedOffers, OfferProduct, matching_offers
from .ordinary import term
from .profile import Profile
from .recipes import FoodGroup, Ingredient, Protein, Recipe, Unit

PREFIX = "rygbroed"
CATEGORIES = COLD_CATEGORIES
EACH = 3  # kinds of pålæg for one dinner
READ = 10  # ingredient lists to read in one store


class Topping(NamedTuple):
    key: str
    name: str
    amount: float  # for 4 people
    unit: Unit
    group: FoodGroup
    step: str = ""

    @property
    def ingredient(self) -> Ingredient:
        return Ingredient(name=self.name, amount=self.amount, unit=self.unit, group=self.group)


# The most common first. What often has wheat in it is asked for as gluten-free.
TOPPINGS: tuple[Topping, ...] = (
    Topping("leverpostej", "glutenfri leverpostej", 200, "g", "rødt kød"),
    Topping("aeg", "æg", 4, "stk", "æg", "Kog æggene i 9 min, køl dem i koldt vand, og skær dem i skiver."),
    Topping("spegepoelse", "spegepølse", 120, "g", "rødt kød"),
    Topping("skiveost", "skiveost", 160, "g", "mejeri"),
    Topping("makrel", "makrel i tomat", 250, "g", "fisk"),
    Topping("skinke", "kogt skinke", 160, "g", "rødt kød"),
    Topping("kylling", "kyllingepålæg", 160, "g", "fjerkræ"),
    Topping("hamburgerryg", "hamburgerryg", 160, "g", "rødt kød"),
    Topping("laks", "røget laks", 200, "g", "fisk"),
    Topping("kartoffel", "kartofler", 500, "g", "stivelse",
            "Kog kartoflerne møre i cirka 20 min, køl dem, og skær dem i skiver."),
    Topping("roastbeef", "roastbeef", 160, "g", "rødt kød"),
    Topping("rullepoelse", "rullepølse", 120, "g", "rødt kød"),
    Topping("hummus", "hummus", 200, "g", "bælgfrugter"),
    Topping("rejer", "rejer", 200, "g", "fisk", "Tø rejerne op, og lad dem dryppe af."),
    Topping("avocado", "avocado", 2, "stk", "grønt", "Skær avocadoen i skiver lige før I spiser."),
    Topping("sild", "marinerede sild", 250, "g", "fisk"),
    Topping("torskerogn", "torskerogn", 200, "g", "fisk", "Skær torskerognen i skiver."),
)  # fmt: skip
_BY_KEY = {t.key: t for t in TOPPINGS}
_ORDER = {t.key: n for n, t in enumerate(TOPPINGS)}
_BREAD = Ingredient(name="glutenfrit rugbrød", amount=600, unit="g", group="fuldkorn")
_GREENS = (
    Ingredient(name="agurk", amount=1, unit="stk", group="grønt"),
    Ingredient(name="tomater", amount=4, unit="stk", group="grønt"),
    Ingredient(name="gulerødder", amount=400, unit="g", group="grønt"),
)
_MEAT_AND_FISH: tuple[Protein, ...] = ("rødt kød", "fjerkræ", "fisk")


def is_rye(recipe_id: str) -> bool:
    return recipe_id.startswith(f"{PREFIX}.")


def toppings_of(recipe_id: str) -> tuple[Topping, ...]:
    """The pålæg an id stands for. Nothing for an id we would not have made ourselves."""
    prefix, *keys = recipe_id.split(".", EACH + 1)
    known = all(k in _BY_KEY for k in keys)
    if prefix != PREFIX or not known or not 1 <= len(keys) <= EACH:
        return ()
    if keys != sorted(set(keys), key=_ORDER.__getitem__):
        return ()
    return tuple(_BY_KEY[k] for k in keys)


def find(recipe_id: str) -> Recipe | None:
    toppings = toppings_of(recipe_id)
    return _make(toppings) if toppings else None


def recipe_of(toppings: Iterable[Topping]) -> Recipe:
    return _make(tuple(sorted(toppings, key=lambda t: _ORDER[t.key])))


def _protein(toppings: Iterable[Topping]) -> Protein:
    """What the day counts as in the kostråd: meat as soon as there is some."""
    groups = {t.group for t in toppings}
    found = next((p for p in _MEAT_AND_FISH if p in groups), None)
    if found is None and "bælgfrugter" in groups and not groups & {"æg", "mejeri"}:
        return "bælgfrugter"
    return found or "æg og mejeri"


def in_words(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} og {names[-1]}"


def _plain(topping: Topping) -> str:
    return topping.name.removeprefix("glutenfri ")


@lru_cache(maxsize=1024)
def _make(toppings: tuple[Topping, ...]) -> Recipe:
    cooked = any(t.key in ("aeg", "kartoffel") for t in toppings)
    return Recipe(
        id=".".join([PREFIX, *(t.key for t in toppings)]),
        name=f"Glutenfrit rugbrød med {in_words([_plain(t) for t in toppings])}",
        minutes=30 if any(t.key == "kartoffel" for t in toppings) else 20 if cooked else 10,
        protein=_protein(toppings),
        tags=["rugbrød", "pålæg", "nem"],
        ingredients=[_BREAD, *(t.ingredient for t in toppings), *_GREENS],
        steps=[
            *(t.step for t in toppings if t.step),
            "Skær agurk og tomater i skiver og gulerødder i stave.",
            "Rist brødet let, hvis I vil (egen brødrister eller pose).",
            "Sæt brød, pålæg og grønt på bordet, så alle selv kan smøre.",
        ],
        dish="smørrebrød",
        base="rugbrød",
    )


def sure(offers: Iterable[OfferProduct], profile: Profile) -> list[OfferProduct]:
    """The offers that can be suggested without a look at the label."""
    return IndexedOffers(
        o for o in offers
        if o.available and o.gluten.status != GlutenStatus.CONTAINS
        and (profile.ordinary or o.gluten.status == GlutenStatus.SAFE and not o.gluten.mixed)
    )  # fmt: skip


def on_offer(offers: list[OfferProduct], profile: Profile) -> set[str]:
    """The pålæg on offer, as keys. ``offers``: only those from ``sure``."""
    return {t.key for t in TOPPINGS if matching_offers(_asked(t, profile), offers)}


def _asked(topping: Topping, profile: Profile) -> str:
    return term(topping.name) if profile.ordinary else topping.name


def usual(names: Iterable[str]) -> set[str]:
    """The pålæg among what they usually buy, as keys."""
    bought = list(names)
    return {t.key for t in TOPPINGS if any(same_grocery(t.name, n) for n in bought)}


def _to_read(offers: list[OfferProduct], profile: Profile) -> dict[str, list[int]]:
    """The offers to read for each store, by their place in ``offers``."""
    known = sure(offers, profile)
    found = {}
    for store in dict.fromkeys(o.store for o in offers):
        have = on_offer(IndexedOffers(o for o in known if o.store == store), profile)
        open_ones = [
            n for n, o in enumerate(offers)
            if o.store == store and o.available and o.gluten.status == GlutenStatus.UNCERTAIN
        ]  # fmt: skip
        place = {id(offers[n]): n for n in open_ones}
        unsure = IndexedOffers(offers[n] for n in open_ones)
        # The kinds with no sure offer yet go first, so a list is read where it can help.
        kinds = [
            [place[id(o)] for o in matching_offers(t.name, unsure)]
            for t in sorted(TOPPINGS, key=lambda t: t.key in have)
        ]
        # One of each kind, then the next of each: ten sausages would hide the rest.
        turns = [n for turn in zip_longest(*kinds) for n in turn if n is not None]
        found[store] = list(dict.fromkeys(turns))[:READ]
    return found


async def read_offers(
    source: DeclarationSource | None, offers: list[OfferProduct], profile: Profile
) -> list[OfferProduct]:
    """The offers on pålæg judged by their ingredient lists. The name of a sausage says nothing."""
    if profile.ordinary:
        return offers
    out = list(offers)
    # In a thread: thousands of names must not make the other phones wait.
    for store, turns in (await asyncio.to_thread(_to_read, offers, profile)).items():
        some = {
            n: offers[n].model_dump(include={"id", "name", "size", "brand", "category"})
            for n in turns
        }
        await add_to(source, store, list(some.values()))
        for n, product in some.items():
            verdict = allergy.rate(store, product, profile, only_known=True)
            out[n] = out[n].model_copy(update={"gluten": verdict})
    return out


def _saving(topping: Topping) -> int:
    """Potatoes are on offer nearly every week. They must not push the real pålæg out."""
    return 4 if topping.group in ("stivelse", "grønt") else 10


class Choice(NamedTuple):
    recipe: Recipe
    reason: str


def choose(
    allowed: Callable[[Recipe], bool],
    likes: Callable[[Recipe], bool],
    cheap: set[str],
    bought: set[str],
    rng: random.Random,
    *,
    kind: str = "fri",
    red_meat: bool = True,
    used: Counter[str] | None = None,
    not_these: Iterable[str] = (),
) -> Choice | None:
    """One day's bread and pålæg, or None when nothing fits the household.

    ``kind``: "fisk" and "vegetar" keep the kostråd's days when they can. ``cheap``: from
    ``on_offer``. ``used``: pålæg already in the plan, so the days differ."""
    used = used or Counter()
    fits = [t for t in TOPPINGS if allowed(recipe_of([t]))]
    if not red_meat:
        fits = [t for t in fits if t.group != "rødt kød"]
    points = {
        t.key: _saving(t) * (t.key in cheap) + 5 * (t.key in bought) + 3 * likes(recipe_of([t]))
        - 6 * used[t.key] - 0.15 * _ORDER[t.key] + rng.random()
        for t in fits
    }  # fmt: skip
    ranked = sorted(fits, key=lambda t: -points[t.key])
    if kind == "fisk":
        ranked = [t for t in ranked if t.group not in ("rødt kød", "fjerkræ")]
        ranked.sort(key=lambda t: t.group != "fisk")  # one fish for sure
        if not ranked or ranked[0].group != "fisk":
            kind = "fri"
    elif kind == "vegetar":
        ranked = [t for t in ranked if t.group not in _MEAT_AND_FISH]
    if not ranked or kind == "fri":
        ranked = sorted(fits, key=lambda t: -points[t.key])
    first = ranked[:1] if kind == "fisk" else []

    taken = set(not_these)
    options: list[tuple[float, list[Topping]]] = []
    for size in range(min(EACH, len(ranked)), 0, -1):
        for group in combinations(ranked, size):
            if first and first[0] not in group or recipe_of(group).id in taken:
                continue
            if not allowed(recipe_of(group)):
                continue
            doubles = size - len({t.group for t in group})
            options.append((sum(points[t.key] for t in group) - 100 * doubles, list(group)))
        if options:
            break
    if not options:
        return None
    best = max(options, key=lambda o: o[0])[1]
    return Choice(recipe_of(best), _why(best, cheap, bought))


def _why(toppings: list[Topping], cheap: set[str], bought: set[str]) -> str:
    saved = [_plain(t) for t in toppings if t.key in cheap]
    known = [_plain(t) for t in toppings if t.key in bought and t.key not in cheap]
    said = []
    if saved:
        said.append(f"På tilbud: {in_words(saved)}.")
    if known:
        said.append(f"I plejer at købe: {in_words(known)}.")
    if not said:
        return "Intet passende pålæg er på tilbud, så det er pålæg, mange plejer at købe."
    return " ".join(said)
