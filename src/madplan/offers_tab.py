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
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from .offers import OfferProduct, matching_offers, price_per_unit
from .shopping import ShoppingItem


class Section(StrEnum):
    PLAN = "plan"
    HOME = "home"  # oil, salt, soap, toilet paper ...
    SAVING = "saving"  # the store gives a normal price
    OTHER = "other"


class MultiBuy(BaseModel):
    count: int
    total: Decimal


class TabOffer(OfferProduct):
    """An offer, ready to show."""

    title: str
    short_size: str | None = None
    section: Section
    normal_price: Decimal | None = None
    percent: int | None = None
    multi: MultiBuy | None = None
    dishes: list[str] = Field(default_factory=list)  # the plan's dishes that use it
    best_in_store: bool = False  # the cheapest per kg for its ingredient, in its store
    kind: str | None = None  # for household goods: "Toiletpapir"
    allergy: str | None = None  # why we suggest it, e.g. "Uden parfume"; None is unknown


# Prices ------------------------------------------------------------------------------------

# BilkaToGo: "Mix 10 for 25,00". nemlig: "Mix 2 stk. 35,-". Not "max 3 stk."
_MULTI = re.compile(
    r"^(?:mix\s+)?(\d+)\s*(?:for\s*(\d+(?:[.,]\d+)?)|stk\.\s*(\d+(?:[.,]\d+)?)(?=\s*(?:,-|kr|$)))",
    re.IGNORECASE,
)


def multi_buy(offer: OfferProduct) -> MultiBuy | None:
    """ "2 for 30 kr", when that is cheaper than buying them one by one."""
    m = _MULTI.match((offer.offer_text or "").strip())
    if not m:
        return None
    count, total = int(m[1]), Decimal((m[2] or m[3]).replace(",", "."))
    if count < 2 or not 0 < total < offer.price * count:
        return None
    return MultiBuy(count=count, total=total)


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


def maker(offer: OfferProduct) -> str | None:
    """The brand. nemlig writes it last in the size text: "44 stk. / All in 1 / Neophos"."""
    if offer.store == "rema1000":  # REMA also puts other facts here: "DANMARK KL. 1"
        brand = (offer.brand or "").split(",")[0].strip()
        other = re.search(r"rema 1000|\bkl\.|danmark|overflade|saltet|reduceret", brand.lower())
        return brand.title() if brand and not other else None
    if offer.brand:
        return offer.brand
    if offer.store != "nemlig":
        return None
    last = (offer.size or "").split(" / ")[1:][-1:]
    text = last[0].strip() if last else ""
    known = re.search(r"\d|frost|glutenfri|parfume|tilsat|^(?:m|u|t)\. ", text.lower())
    return text if text[:1].isupper() and not known else None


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
        ("Shampoo", r"shampoo|balsam"),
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
    text = " ".join(f"{offer.name} {offer.brand or ''} {offer.size or ''}".lower().split())
    for label, pattern in _CERTIFIED:
        if pattern.search(text):
            return label
    if _NO_PERFUME.search(text):
        return "Uden parfume"
    brand = (maker(offer) or "").casefold()
    return next((f"Mærke: {b}" for b in _TRUSTED_BRANDS if b.casefold() == brand), None)


def home_kind(offer: OfferProduct) -> str | None:
    """The kind of household product, e.g. "Toiletpapir". None when it is something else."""
    name = offer.name.lower()
    if _NOT_KIND.search(name):
        return None
    return next((kind for kind, pattern in _KINDS if pattern.search(name)), None)


def staple_kind(offer: OfferProduct) -> str | None:
    """Oil, salt, vinegar and sugar that pass the gluten check. "Tun i olie" is not oil."""
    if offer.gluten.status != "safe" or offer.aisle != "kolonial":
        return None
    head = re.sub(r"\bøko(?:logisk\w*)?\b", " ", _HEAD.split(offer.name.lower())[0])
    words = re.findall(r"[^\W\d_]+", head)
    ends = {words[0], words[-1]} if words else set()
    return next((kind for kind, end in _STAPLES if any(w.endswith(end) for w in ends)), None)


# The tab -----------------------------------------------------------------------------------


def _view(offer: OfferProduct, section: Section, **extra: object) -> TabOffer:
    multi = multi_buy(offer)
    return TabOffer(
        **{**offer.model_dump(), "brand": maker(offer)},
        title=short_title(offer.name),
        short_size=short_size(offer.size),
        section=section,
        multi=multi,
        normal_price=normal_price(offer, multi),
        percent=percent_off(offer, multi),
        **extra,
    )


def _by_saving(offers: Iterable[TabOffer]) -> list[TabOffer]:
    return sorted(offers, key=lambda o: (-(o.percent or 0), o.title.lower()))


def food(offers: list[OfferProduct], items: list[ShoppingItem]) -> list[TabOffer]:
    """The food offers in the order they are shown: what the plan needs, then the largest
    saving. ``items`` is the plan's shopping list."""
    dishes: dict[tuple[str, str], list[str]] = {}
    best: set[tuple[str, str]] = set()
    for item in items:
        cheapest: dict[str, OfferProduct] = {}
        for o in matching_offers(item.name, offers):
            used = dishes.setdefault((o.store, o.id), [])
            used += [d for d in item.used_in if d not in used]
            kept = cheapest.get(o.store)
            if kept is None or price_per_unit(o) < price_per_unit(kept):
                cheapest[o.store] = o
        best |= {(o.store, o.id) for o in cheapest.values()}

    shown = []
    for o in offers:
        key = (o.store, o.id)
        if key in dishes:
            shown.append(_view(o, Section.PLAN, dishes=dishes[key], best_in_store=key in best))
        elif o.available and (kind := staple_kind(o)):
            shown.append(_view(o, Section.HOME, kind=kind, allergy="Glutenfri"))
        else:
            view = _view(o, Section.OTHER)
            if view.percent and o.available:
                view.section = Section.SAVING
            shown.append(view)
    order = list(Section)
    return sorted(_by_saving(shown), key=lambda o: (order.index(o.section), not o.available))


def household(offers: list[OfferProduct]) -> list[TabOffer]:
    """Everyday non-food goods, the ones with an allergy label first."""
    found = [
        _view(o, Section.HOME, kind=kind, allergy=allergy_label(o))
        for o in offers
        if o.available and (kind := home_kind(o))
    ]
    return sorted(_by_saving(found), key=lambda o: o.allergy is None)
