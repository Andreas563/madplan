"""The long list of everyday goods to pick from, and the ones that are on offer this week.

The list is ours: ordinary goods most households buy, in the order one walks through a store. What
is sold with gluten is only here as gluten-free, and what holds an allergen in the household is
left out of its list.

Nobody asked for the offers, so they must be sure to fit:

* Food never holds gluten. What the store leaves open is marked, like everywhere in the app, and
  is not suggested at all for goods that must be labelled gluten-free (bread, flour, pasta ...).
* It holds none of the household's allergens, and the store's text does not leave it open. What
  they would rather avoid is left out too.
* Of a good with a favourite, only the favourite. Never one that breaks a rule (``favourites``).
* Goods for the home need an allergy label, or a brand the household trusts (``offers_tab``).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

from . import allergy, favourites
from .gluten import GlutenStatus
from .groceries import Good, Grocery, Regular, in_the_plan, not_food
from .matching import right_aisle, same_grocery, special
from .offers import OfferProduct
from .offers_tab import Section, TabOffer, allergy_label, view
from .omit import found_in
from .ordinary import term
from .profile import Profile

MOST = 12  # suggestions for each store

GROUPS: dict[str, tuple[str, ...]] = {
    "Mejeri og æg": (
        "Letmælk", "Skummetmælk", "Minimælk", "Sødmælk", "Kærnemælk", "Laktosefri mælk", "Plantedrik",
        "Smør", "Smørbar", "Margarine", "Æg", "Piskefløde", "Madlavningsfløde", "Creme fraiche",
        "Yoghurt naturel", "Græsk yoghurt", "Skyr", "Skiveost", "Revet ost", "Flødeost",
        "Hytteost", "Feta", "Mozzarella", "Parmesan",
    ),
    "Frugt": (
        "Bananer", "Æbler", "Pærer", "Appelsiner", "Klementiner", "Citroner", "Lime", "Vindruer",
        "Kiwi", "Avocado", "Mango", "Ananas", "Jordbær", "Blåbær", "Hindbær",
    ),
    "Grøntsager": (
        "Kartofler", "Gulerødder", "Løg", "Rødløg", "Hvidløg", "Agurk", "Tomater", "Cherrytomater",
        "Salat", "Spinat", "Peberfrugt", "Broccoli", "Blomkål", "Spidskål", "Hvidkål", "Rødbeder",
        "Porrer", "Squash", "Champignon", "Ingefær", "Persille", "Basilikum",
    ),
    "Brød og morgenmad": (
        "Glutenfrit rugbrød", "Glutenfrit brød", "Glutenfri boller", "Glutenfrit knækbrød",
        "Glutenfri havregryn", "Glutenfri mysli", "Glutenfri cornflakes", "Glutenfri riskiks", "Honning",
        "Marmelade", "Jordnøddesmør",
    ),
    "Kød, fisk og pålæg": (
        "Hakket oksekød", "Kyllingebryst", "Hel kylling", "Bacon", "Laks", "Rejer", "Kogt skinke",
        "Hamburgerryg", "Spegepølse", "Glutenfri leverpostej", "Glutenfri pølser", "Røget laks",
        "Hummus",
    ),
    "Kolonial": (
        "Ris", "Glutenfri pasta", "Kartoffelmel", "Glutenfri melblanding", "Glutenfri bagepulver", "Sukker",
        "Flormelis", "Vaniljesukker", "Salt", "Sort peber", "Kanel", "Paprika", "Glutenfri bouillon",
        "Olivenolie", "Rapsolie", "Eddike", "Balsamico", "Glutenfri sojasauce", "Ketchup",
        "Mayonnaise", "Remoulade", "Sennep", "Pesto", "Hakkede tomater", "Tomatpuré", "Kokosmælk",
        "Kikærter", "Kidneybønner", "Røde linser", "Majs", "Tun", "Makrel i tomat", "Mandler",
        "Rosiner",
    ),
    "Drikke": (
        "Kaffe", "Hele kaffebønner", "Te", "Kakaopulver", "Appelsinjuice", "Æblejuice", "Saft",
        "Danskvand", "Sodavand", "Cola", "Glutenfri øl", "Rødvin", "Hvidvin",
    ),
    "Frost": (
        "Frosne ærter", "Frossen spinat", "Frosne bær", "Pommes frites", "Torskefilet", "Vaniljeis",
        "Glutenfri pizza",
    ),
    "Slik og snacks": (
        "Chips", "Popcorn", "Mørk chokolade", "Mælkechokolade", "Vingummi", "Glutenfri lakrids",
        "Nødder", "Glutenfri kiks", "Tyggegummi",
    ),
    "Husholdning": (
        "Toiletpapir", "Køkkenrulle", "Servietter", "Opvaskemiddel", "Opvasketabs", "Vaskemiddel",
        "Skyllemiddel", "Universalrengøring", "Toiletrens", "Afkalker", "Opvaskesvampe",
        "Affaldsposer", "Fryseposer", "Bagepapir", "Alufolie", "Husholdningsfilm", "Kaffefiltre",
        "Batterier", "Fyrfadslys", "Tændstikker",
    ),
    "Personlig pleje": (
        "Tandpasta", "Tandbørster", "Mundskyl", "Tandtråd", "Shampoo", "Balsam", "Brusegel",
        "Håndsæbe", "Deodorant", "Bodylotion", "Håndcreme", "Solcreme", "Barberskum",
        "Barberblade", "Hygiejnebind", "Tamponer", "Vatpinde", "Plaster",
    ),
    "Baby og dyr": (
        "Bleer", "Vådservietter", "Modermælkserstatning", "Hundefoder", "Kattemad", "Kattegrus",
    ),
}  # fmt: skip


class Group(BaseModel):
    name: str
    goods: list[str]


class EverydayOffer(TabOffer):
    good: str  # what it is on their list or ours: "Kaffe"
    regular: bool = False  # they have bought it before
    favourite: bool = False


def _goods(goods: tuple[str, ...], ordinary: bool) -> list[str]:
    return [term(g) for g in goods] if ordinary else list(goods)


def groups(profile: Profile) -> list[Group]:
    """The list for this household."""
    asked, omit = profile.allergies(), profile.omitted()
    shown = [
        Group(
            name=name,
            goods=[
                g
                for g in _goods(goods, profile.ordinary)
                if not allergy.check({"name": g}, asked).has and not found_in(g, omit)
            ],
        )
        for name, goods in GROUPS.items()
    ]
    return [g for g in shown if g.goods]


_FRESH = {g.casefold() for name in ("Frugt", "Grøntsager") for g in GROUPS[name]}
_FRESH_AISLE = "frugt og grønt"
# "Creme fraiche dressing" is no creme fraiche. Search shows such goods; we do not suggest them.
_CHANGED = re.compile(
    r"dressing|glaze|topping|granulat|blandet|dessert|syltede|ristede|læbe|muskat|nicot|hotdog|"
    r"\b(?:m\.|med)\s(?!jod|frugtkød|salt|havsalt|skal)"
)


@lru_cache(maxsize=20_000)
def _same(good: str, name: str, details: str, aisle: str | None) -> bool:
    if good.casefold() in _FRESH and aisle != _FRESH_AISLE:
        return False
    if set(_CHANGED.findall(name.lower())) - set(_CHANGED.findall(good.lower())):
        return False
    return (
        same_grocery(good, name, details)
        and right_aisle(good, name, aisle)
        and not special(good, name, details)
    )


@lru_cache(maxsize=10_000)
def _on_our_list(
    name: str, details: str, aisle: str | None, home: bool, ordinary: bool = False
) -> str | None:
    """Which good on our list a product is. Kept, as it takes a while for all the offers."""
    return next(
        (g for goods in GROUPS.values() for g in _goods(goods, ordinary)
         if not_food(g) == home and _same.__wrapped__(g, name, details, aisle)), None
    )  # fmt: skip


def _sure(offer: OfferProduct, home: bool, profile: Profile, chosen: bool) -> bool:
    """Whether it can be suggested to this household at all."""
    if not offer.available or offer.gluten.status == GlutenStatus.CONTAINS:
        return False
    if found_in(offer.name, profile.omitted()):
        return False
    if home:
        return chosen or allergy_label(offer) is not None
    product: dict[str, Any] = {"name": offer.name, "size": offer.size, "brand": offer.brand}
    found = allergy.check(product, profile.allergies())
    return not (found.has or found.unsure or allergy.check(product, profile.avoids()).has)


def suggest(
    offers: list[OfferProduct],
    profile: Profile,
    items: list[Grocery],
    regulars: list[Regular],
    plan_items: list[Any],
) -> list[EverydayOffer]:
    """Everyday goods on offer that they do not already get: what they have bought before first,
    then the largest saving. One product for each good in each store."""
    listed = {g for group in groups(profile) for g in group.goods}
    best: dict[tuple[str, str], EverydayOffer] = {}
    for offer in offers:
        home = not_food(offer.name, offer.aisle)
        product = offer.label()
        ours = next(
            (f for f in profile.favourite_products
             if not f.only and favourites.fits(f, offer.store, product)), None,
        )  # fmt: skip
        if not _sure(offer, home, profile, chosen=ours is not None):
            continue
        details = f"{offer.size or ''} {offer.brand or ''}"
        known = next(
            (r for r in regulars
             if not_food(r.query) == home and _same(r.query, offer.name, details, offer.aisle)),
            None,
        )  # fmt: skip
        good = (
            known.name
            if known
            else ours.good
            if ours
            else _on_our_list(offer.name, details, offer.aisle, home, profile.ordinary)
        )
        if good is None or not known and not ours and good not in listed:
            continue
        query = known.query if known else good
        wish = favourites.wish_for(query, profile) or favourites.wish_for(offer.name, profile)
        if wish:
            stands = favourites.standing(wish, offer.store, product)
            if stands >= favourites.Standing.UNKNOWN or wish.likes and not ours:
                continue
        if offer.gluten.status != GlutenStatus.SAFE and not home and "glutenfri" in query.lower():
            continue
        on_list = any(
            i.name.casefold() == good.casefold()
            or (pin := i.pins.get(offer.store)) and pin.id == offer.id
            or _same(i.query, offer.name, details, offer.aisle)
            or ours and favourites.stands_for(ours, i.query)
            for i in items
        )  # fmt: skip
        if on_list or in_the_plan(Good(name=good, query=query), plan_items):
            continue
        shown = EverydayOffer(
            **view(
                offer, Section.HOME if home else Section.OTHER,
                allergy=allergy_label(offer) if home else None,
            ).model_dump(),
            good=good[:1].upper() + good[1:], regular=known is not None, favourite=ours is not None,
        )  # fmt: skip
        key = (offer.store, good.casefold())
        if key not in best or _rank(shown) < _rank(best[key]):
            best[key] = shown
    kept: list[EverydayOffer] = []
    for offer in sorted(best.values(), key=_rank):
        if sum(k.store == offer.store for k in kept) < MOST:
            kept.append(offer)
    return kept


def _rank(offer: EverydayOffer) -> tuple:
    unsure = offer.section != Section.HOME and offer.gluten.status != GlutenStatus.SAFE
    return (
        not offer.favourite,
        not offer.regular,
        unsure,
        -(offer.percent or 0),
        offer.title.lower(),
    )
