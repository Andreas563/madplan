"""What the offers tab shows: each offer with a short title, a real discount and its place.

Three rules decide what we claim:

* A discount is only shown when the store gives both prices. The normal price is the store's
  "before" price. For "2 for 30 kr" it is the price of one, compared with 15 kr each, and the app
  says how many you must buy. Without a normal price there is no percentage.
* A plan offer passes the same check as the planner's own (``offers_for``).
* Household goods are only called allergy-friendly on what the store's text says: Den Blå Krans,
  AllergyCertified or no perfume. The Nordic Swan, "sensitive" and "hypoallergenic" do not count:
  such products may hold perfume or other allergens (Forbrugerrådet Tænk Kemi). The stores give
  us only name, brand and size text, so many products are simply unknown, and we say so.
  The household also counts the brand Neutral. It is shown as the brand, not as a certification.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from typing import Any

from pydantic import BaseModel, Field

from . import drink_words, favourites
from .brands import maker
from .catalogue import Catalogue
from .offers import OfferProduct, matching_offers, parse_offers, price_per_unit
from .omit import found_in
from .profile import Profile
from .shopping import ShoppingItem


class Section(StrEnum):
    PLAN = "plan"
    EXTRAS = "extras"  # dressing, dip, salsa, chutney ...
    BREAKFAST = "breakfast"  # rolls, jam, cereals ...
    HOME = "home"  # oil, salt, soap, toilet paper ...
    SAVING = "saving"  # the store gives a normal price
    OTHER = "other"


ALWAYS = (Section.PLAN, Section.EXTRAS, Section.BREAKFAST)  # also when sweets are hidden


class MultiBuy(BaseModel):
    count: int
    total: Decimal


class TabOffer(OfferProduct):
    """An offer, ready to show."""

    title: str
    short_size: str | None = None
    section: Section
    drink: drink_words.Look | None = None  # for the icon
    normal_price: Decimal | None = None
    percent: int | None = None
    multi: MultiBuy | None = None
    dishes: list[str] = Field(default_factory=list)  # the plan's dishes that use it
    best_in_store: bool = False  # the cheapest per kg for its ingredient, in its store
    kind: str | None = None  # for household goods: "Toiletpapir"
    rule_note: str | None = None  # the store does not say whether it keeps one of their rules
    price_note: str | None = None  # against its earlier offers, see ``prices.py``
    price_good: bool | None = None
    allergy: str | None = None  # why we suggest it, e.g. "Uden parfume"; None is unknown


# Prices ------------------------------------------------------------------------------------

# BilkaToGo: "Mix 10 for 25,00". nemlig: "Mix 2 stk. 35,-". Not "max 3 stk."
_MULTI = re.compile(
    r"^(?:mix\s+)?(\d+)\s*(?:for\s*(\d+(?:[.,]\d+)?)|stk\.\s*(\d+(?:[.,]\d+)?)(?=\s*(?:,-|kr|$)))",
    re.IGNORECASE,
)


def multi_buy(offer: OfferProduct) -> MultiBuy | None:
    """ "2 for 30 kr", when that is cheaper than buying them one by one."""
    return multi_price(offer.offer_text, offer.price)


def multi_price(offer_text: str | None, price: Decimal) -> MultiBuy | None:
    m = _MULTI.match((offer_text or "").strip())
    if not m:
        return None
    count, total = int(m[1]), Decimal((m[2] or m[3]).replace(",", "."))
    if count < 2 or not 0 < total < price * count:
        return None
    return MultiBuy(count=count, total=total)


def normal_of(product: dict[str, Any]) -> Decimal | None:
    """``normal_price`` for a product as the store gives it, in a search or a basket."""
    price, offer_text = Decimal(str(product.get("price") or 0)), product.get("offer_text")
    given = [Decimal(str(v)) for k in ("before_price", "price_over_limit") if (v := product.get(k))]
    if not product.get("before_price"):
        return price if multi_price(offer_text, price) else None
    return min(given)


def normal_price(offer: OfferProduct, multi: MultiBuy | None) -> Decimal | None:
    """What one costs without the offer. None when the store does not say."""
    normal = offer.before_price
    if normal and offer.price_over_limit:  # REMA can give two normal prices: trust the lowest
        normal = min(normal, offer.price_over_limit)
    return offer.price if normal is None and multi else normal


def percent_off(offer: OfferProduct, multi: MultiBuy | None) -> int | None:
    """Whole percent below the normal price, rounded down. None when the store gives none."""
    normal = normal_price(offer, multi)
    pay = multi.total / multi.count if multi else offer.price
    if normal is None or not 0 < pay < normal:
        return None
    return int((1 - pay / normal) * 100) or None


# Titles ------------------------------------------------------------------------------------

_SIZE_AT_END = re.compile(
    r"[\s,/(-]+(?:ca\.?\s*)?\d+(?:[.,]\d+)?(?:\s*[x×-]\s*\d+(?:[.,]\d+)?)?\s*"
    r"(?:kg|g|gr|l|ltr|dl|cl|ml|stk|rl|ruller)\.?\)?$",
    re.IGNORECASE,
)
_SEE_PACK = re.compile(r"\s+land,? se (?:vare\w*|pakke\w*)$", re.IGNORECASE)
_SHORT = 40


def short_title(name: str) -> str:
    """The product name without capitals, pack size and extras. Never empty."""
    title = " ".join(name.split())
    if title.isupper():
        title = title.capitalize()
    title = _SIZE_AT_END.sub("", title) or title
    title = _SEE_PACK.sub("", title) or title
    # What it is comes first; "m. ..." and the text after a comma describe it. The app shows the
    # whole name when the product is tapped.
    for mark in (", ", " - ", " / ", " med ", " m. "):
        if len(title) > _SHORT and title.find(mark) >= 8:
            title = title[: title.find(mark)]
    return title[:1].upper() + title[1:]


def short_size(size: str | None) -> str | None:
    """ "300 g / glutenfri / frost" is "300 g"."""
    text = (size or "").split(" / ")[0].strip()
    if text.isupper():  # REMA: "1.45 KG."
        text = re.sub(r"(?<=\d)\.(?=\d)", ",", text.lower()).rstrip(".")
        text = re.sub(r"\bltr$", "l", re.sub(r"\bgr$", "g", text))
    return text or None


# Household goods ---------------------------------------------------------------------------

_KINDS: list[tuple[str, re.Pattern[str]]] = [
    (kind, re.compile(pattern))
    for kind, pattern in (
        ("Toiletpapir", r"toiletpapir|toiletrulle"),
        ("Køkkenrulle", r"køkkenrulle"),
        ("Opvask", r"opvask|maskintabs|afspænding"),
        ("Vasketøj", r"vaskemid|vaskepulver|vaskekaps|storvask|colorvask|skyllemid|flydende vask"),
        ("Rengøring", r"rengøring|universalren|toiletrens|afkalk|grundrens|glasrens"),
        ("Sæbe", r"sæbe|shower|brusegel|bodywash|body wash"),
        ("Shampoo", r"shampoo|balsam(?!i)"),
        ("Tandpasta", r"tandpasta"),
        ("Deodorant", r"deodorant|\bdeo\b|deospray|roll-on"),
        ("Poser og folie", r"affaldspose|fryseposer?|madpapir|bagepapir|alufolie|husholdningsfilm"),
    )
]
# Tools and refills that only share the word.
_NOT_KIND = re.compile(
    r"kleenex|læbe|gave|holder|dispenser|børste|stativ|balje|dyse|lego|legetøj|\bhund|\bkat\b|læbe"
)

_STAPLES = (("Olie", "olie"), ("Salt", "salt"), ("Eddike", "eddike"), ("Sukker", "sukker"))
_HEAD = re.compile(r"\s(?:i|m\.|med|og|uden|til)\s|\sm/")

_CERTIFIED = (
    ("Den Blå Krans", re.compile(r"blå krans")),
    ("AllergyCertified", re.compile(r"allergy\s*-?\s*certified")),
)
_NO_PERFUME = re.compile(
    r"parfumefri|parfume\s*-\s*fri|\bfri for parfume|\b(?:uden|u/|ingen|0\s*%)\s*"
    r"(?:(?:farve|farvestof|farvestoffer)\s*(?:og|/|&|,)\s*)?parfume|uparfumeret|perfume free|"
    r"fragrance free|unscented"
)


# Brands the household has chosen to count as allergy-friendly.
_TRUSTED_BRANDS = ("Neutral",)


def allergy_label(offer: OfferProduct) -> str | None:
    """What the store's own text says, else a brand the household trusts. None means unknown, never "not allergy-friendly"."""
    return allergy_text(offer.store, offer.name, offer.brand, offer.size)


def allergy_text(store: str, name: str, maker_text: str | None, size: str | None) -> str | None:
    text = " ".join(f"{name} {maker_text or ''} {size or ''}".lower().split())
    for label, pattern in _CERTIFIED:
        if pattern.search(text):
            return label
    if _NO_PERFUME.search(text):
        return "Uden parfume"
    brand = (maker(store, maker_text, size) or "").casefold()
    return next((f"Mærke: {b}" for b in _TRUSTED_BRANDS if b.casefold() == brand), None)


def home_kind(offer: OfferProduct) -> str | None:
    """The kind of household product, e.g. "Toiletpapir". None when it is something else."""
    return kind_of(offer.name)


def kind_of(name: str) -> str | None:
    name = name.lower()
    if _NOT_KIND.search(name):
        return None
    return next((kind for kind, pattern in _KINDS if pattern.search(name)), None)


def staple_kind(offer: OfferProduct) -> str | None:
    """Oil, salt, vinegar and sugar that pass the gluten check. "Tun i olie" is not oil."""
    if offer.gluten.status != "safe" or offer.gluten.mixed or offer.aisle != "kolonial":
        return None
    head = re.sub(r"\bøko(?:logisk\w*)?\b", " ", _HEAD.split(offer.name.lower())[0])
    words = re.findall(r"[^\W\d_]+", head)
    ends = {words[0], words[-1]} if words else set()
    return next((kind for kind, end in _STAPLES if any(w.endswith(end) for w in ends)), None)


# Extras and breakfast ----------------------------------------------------------------------

_EXTRAS = re.compile(
    r"dressing|\bdips?\b|\bdip ?mix|salsa|chutney|ketchup|sennep|mayonn?aise|\bmayo\b|remoulade|aioli|"
    r"pesto(?!ost)|relish|guacamole|hummus|tzatziki|tapenade|sriracha|chilis(?:au|ov)|chili ?mayo|"
    r"sweet chili|(?:bbq|barbecue|grill|burger|bearnaise|tzatziki|hotdog|taco)[ -]?(?:sauce|sovs)|"
    r"bearnaise|tabasco"
)
_NOT_EXTRAS = re.compile(
    r"chips|crackers?\b|kiks|peanut|nødder|doritos|krydderiblanding|krydderi$|gouda|\bost\b|pasta(?!sauce)|"
    r"wrap|falafel|pizza|tærte|\bbøf|kylling|okse|skinke|sild|makrel|vådfoder"
)
_BREAKFAST = re.compile(
    r"rundstykke|morgenbolle|morgenbrød|croissant|marmelade|syltetøj|pålægschoko|nutella|"
    r"(?:nødde|chokolade|smøre)creme\b|honning\b|corn ?flakes|havregryn\b|havrefras|hvedefras|guldkorn|"
    r"m[üuy]e?sli(?!nge)|granola|coco pops|frosties|rice krispies|special k\b|weetabix|cheerios|"
    r"cini ?minis|kellogg|havregrød|morgenmad|ymerdrys|peanut ?butter|jordnøddesmør"
)
_NOT_BREAKFAST = re.compile(
    r"müslibar|\bbar(?:er)?\b|kage|kiks|burger|chicken|kylling|skinke|\bis\b|sennep|sirup|likør|"
    r"whiske?y|cookie|b-ready|smoothie|\bmdr\b|mandler|nødder\b|hjerter|bomber|vafler"
)
_MEAL = re.compile(r"\s(?:i|m|med|og)\b|\sm[./]|[(,/]")
# The shelves the two are read from at night: the plan's own offers lack bread and jam.
MORE_SHELVES = ("Kolonial", "Pålæg & ost", "Brød & kager", "Mejeri & æg", "Slik & snacks")


def table_kind(name: str, brand: str | None = None) -> Section | None:
    """Whether a product stands under Tilbehør or Morgenmad, by what it is. "Pasta m. pesto" is
    neither."""
    name = " ".join(name.lower().split())
    head = _MEAL.split(name)[0]
    if _EXTRAS.search(head) and not _NOT_EXTRAS.search(head):
        return Section.EXTRAS
    if _BREAKFAST.search(f"{head} {(brand or '').lower()}") and not _NOT_BREAKFAST.search(head):
        return Section.BREAKFAST
    return None


@lru_cache(maxsize=8)  # once a night: it goes through every offer on the shelves
def _table_ids(night: Catalogue, store: str, fetched: float, day: date) -> list[str]:
    return [
        p["id"] for shelf in MORE_SHELVES
        for p in night.find([store], section=shelf, offers=True, most=2000)
        if table_kind(p["name"], p["brand"])
    ]  # fmt: skip


def more_for_table(
    night: Catalogue | None, offers: list[OfferProduct], profile: Profile
) -> list[OfferProduct]:
    """Tilbehør and Morgenmad on offer that the plan's offers lack, from the night's reading, so
    the stores are not asked again. Only for stores whose offers we have."""
    if not night:
        return []
    have, found = {(o.store, o.id) for o in offers}, []
    for store in sorted({o.store for o in offers}):
        ids = _table_ids(night, store, night.fetched().get(store, 0), date.today())
        goods = night.get(store, [i for i in ids if (store, i) not in have])
        raw = [p for p in goods.values() if p["available"] and p["offer_text"]]
        found += parse_offers({store: raw}, profile, night)[0]
    return [o for o in found if o.gluten.status != "contains"]


# The tab -----------------------------------------------------------------------------------


def view(offer: OfferProduct, section: Section, **extra: object) -> TabOffer:
    """The offer as the app shows it."""
    multi = multi_buy(offer)
    return TabOffer(
        **{**offer.model_dump(), "brand": maker(offer.store, offer.brand, offer.size)},
        title=short_title(offer.name),
        short_size=short_size(offer.size),
        drink=drink_words.look(
            offer.name,
            f"{offer.size or ''} {offer.brand or ''}",
            offer.category or offer.aisle,
        ),
        section=section,
        multi=multi,
        normal_price=normal_price(offer, multi),
        percent=percent_off(offer, multi),
        **extra,
    )


def _by_saving(offers: Iterable[TabOffer]) -> list[TabOffer]:
    return sorted(offers, key=lambda o: (-(o.percent or 0), o.title.lower()))


def food(
    offers: list[OfferProduct], items: list[ShoppingItem], profile: Profile | None = None
) -> list[TabOffer]:
    """The food offers in the order they are shown: what the plan needs, then the largest
    saving. ``items`` is the plan's shopping list. For a good with a favourite in ``profile``, only
    the favourite is an offer for the plan."""
    dishes: dict[tuple[str, str], list[str]] = {}
    best: set[tuple[str, str]] = set()
    for item in items:
        cheapest: dict[str, OfferProduct] = {}
        wish = favourites.wish_for(item.name, profile) if profile else None
        for o in matching_offers(item.name, offers):
            if wish and favourites.standing(wish, o.store, o.label()) > (
                favourites.Standing.FAVOURITE if wish.likes else favourites.Standing.ALLOWED
            ):
                continue
            used = dishes.setdefault((o.store, o.id), [])
            used += [d for d in item.used_in if d not in used]
            kept = cheapest.get(o.store)
            if kept is None or price_per_unit(o) < price_per_unit(kept):
                cheapest[o.store] = o
        best |= {(o.store, o.id) for o in cheapest.values()}

    unwanted = [*profile.omitted(), *profile.all_dislikes()] if profile else []
    shown = []
    for o in offers:
        key = (o.store, o.id)
        if key not in dishes and found_in(o.name, unwanted):
            continue  # what the plan needs is still shown
        if key in dishes:
            shown.append(view(o, Section.PLAN, dishes=dishes[key], best_in_store=key in best))
        elif o.available and (kind := staple_kind(o)):
            shown.append(
                view(
                    o,
                    Section.HOME,
                    kind=kind,
                    allergy=None if profile and profile.ordinary else "Glutenfri",
                )
            )
        elif o.available and (table := table_kind(o.name, o.brand)):
            shown.append(view(o, table))
        else:
            other = view(o, Section.OTHER)
            if other.percent and o.available:
                other.section = Section.SAVING
            shown.append(other)
    order = list(Section)
    return sorted(_by_saving(shown), key=lambda o: (order.index(o.section), not o.available))


def household(offers: list[OfferProduct], profile: Profile | None = None) -> list[TabOffer]:
    """Everyday non-food goods, the ones with an allergy label first. Never one that breaks the
    household's rules, such as toilet paper with 3 layers."""
    found = []
    for o in offers:
        kind = home_kind(o)
        if not o.available or not kind:
            continue
        wish = favourites.wish_for(o.name, profile) if profile else None
        stands = favourites.standing(wish, o.store, o.label()) if wish else None
        if stands == favourites.Standing.AGAINST:
            continue
        note = None
        if wish and stands == favourites.Standing.UNKNOWN:
            note = f"{favourites.rule_text(wish)} ikke oplyst"
        found.append(view(o, Section.HOME, kind=kind, allergy=allergy_label(o), rule_note=note))
    return sorted(_by_saving(found), key=lambda o: o.allergy is None)
