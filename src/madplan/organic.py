"""Øko: the organic version of a product, and the ordinary one of an organic product.

Both are found in the night's catalogue, and only in the store the product is from. A version is the
same food in about the same pack, and is never less sure to be fine for the household than the
product it is for. Asks no store. What goes in a cart is checked by the usual rules.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from . import allergy, groceries
from .basket import (
    ChosenProduct,
    Comparison,
    LineChoice,
    Planned,
    StoreQuote,
    _packs,
    _product,
    cost,
    item_name,
    settle,
    usable_products,
)
from .catalogue import Catalogue
from .gluten import GlutenStatus, needs_the_list, product_key
from .matching import _stem, _tokens, special
from .night_prices import candidates
from .omit import found_in
from .profile import Pin, Profile
from .units import parse_size

_ORGANIC = re.compile(r"\bøko(?:\b|log)")
_WORDS = re.compile(r"\bøko(?:logisk\w*|logi)?\b\.?", re.IGNORECASE)
_NUMBERS = re.compile(r"\d+(?:[.,]\d+)?")
_SIZES = (0.4, 2.5)  # another pack than this times the size is not the same thing to buy


def is_organic(product: dict[str, Any]) -> bool:
    """By the name, the size text, the brand, or the store's own mark."""
    marks = " ".join(map(str, product.get("labels") or []))
    text = " ".join(str(product.get(k) or "") for k in ("name", "size", "brand"))
    return bool(_ORGANIC.search(text.lower()) or re.search(r"\bøko", marks.lower()))


def _core(name: str) -> str:
    """The name without "øko", as the other version is called."""
    return " ".join(_WORDS.sub(" ", name).split())


def _apart(a: dict[str, Any], b: dict[str, Any]) -> tuple[int, int]:
    """How far two names are from each other, in words and in numbers such as "8-12%"."""

    def words(p: dict[str, Any]) -> set[str]:
        return {_stem(t) for t in _tokens(_core(str(p.get("name") or "").lower())) if len(t) > 1}

    def numbers(p: dict[str, Any]) -> set[str]:
        return set(_NUMBERS.findall(str(p.get("name") or "").replace(",", ".")))

    return len(words(a) ^ words(b)), len(numbers(a) ^ numbers(b))


def _size_ratio(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    one = parse_size(a.get("size"))
    other = parse_size(b.get("size"), one[1]) if one else None
    if not one or not other or one[1] != other[1] or not one[0] or not other[0]:
        return None
    return other[0] / one[0]


def _aisle(p: dict[str, Any]) -> str:
    return str(p.get("category") or "").split(" > ")[0].lower()


def _worry(store: str, p: dict[str, Any], profile: Profile) -> int:
    """0: fine for them. 1: they must look at the label. 2: not for them."""
    if groceries.not_food(p.get("name") or "", p.get("category")):
        return 0
    status = allergy.rate(store, p, profile).status
    if status == GlutenStatus.CONTAINS:
        return 2
    unread = "checked" not in p and needs_the_list(p) and not profile.ordinary
    return int(status != GlutenStatus.SAFE or unread)


def version(
    goods: Catalogue,
    store: str,
    product: dict[str, Any],
    profile: Profile,
    organic: bool,
    item: str | None = None,
) -> dict[str, Any] | None:
    """The product's organic (or ordinary) version in the same store. ``item``: the plan's line it
    is bought for, so another product that is right for the dish will do too."""
    name = _core(str(product.get("name") or ""))
    ids = [i for i in goods.same_food(store, name) if i != str(product.get("id"))]
    found = goods.get(store, ids[:200])
    near = [p for p in found.values() if _apart(product, p)[0] <= 1]
    if not item:  # fresh mango is not dried mango
        near = [p for p in near if _aisle(p) == _aisle(product)]
    else:
        right = candidates(goods, store, item_name(item), profile)
        ids_right = {p["id"] for p in usable_products(item, right, profile, store)}
        near = [p for p in near if p["id"] in ids_right or not right]
        near += [p for p in right if p["id"] in ids_right and p["id"] not in found]
    blocked, omit = set(profile.blocked_products), profile.omitted()
    limit = min(_worry(store, product, profile), 1)
    best: list[tuple[tuple, dict[str, Any]]] = []
    for p in near:
        if (
            not p.get("available")
            or p["id"] == str(product.get("id"))
            or is_organic(p) != organic
            or Decimal(str(p.get("price") or 0)) <= 0
            or product_key(store, p["id"]) in blocked
            or found_in(p["name"], omit)
            or special(name, p["name"], p.get("size"))
        ):
            continue
        ratio = _size_ratio(product, p)
        if not item and ratio is not None and not _SIZES[0] <= ratio <= _SIZES[1]:
            continue
        if _worry(store, p, profile) > limit:
            continue
        words, numbers = _apart(product, p)
        away = abs(ratio - 1) if ratio else 1.0
        rank = (words + numbers, round(away, 1), Decimal(str(p.get("unit_price") or p["price"])))
        best.append((rank, p))
    return min(best, key=lambda b: b[0], default=(None, None))[1]


# The cart -----------------------------------------------------------------------------------


class OrganicLine(BaseModel):
    item: str
    grocery: str | None = None
    name: str = Field(description="Varen, der købes nu.")
    organic: bool = Field(description="Den er øko nu.")
    other: ChosenProduct | None = Field(None, description="Den anden udgave i samme butik.")


class OrganicCart(BaseModel):
    """What the cart costs with and without øko, by last night's prices for what would change."""

    store: str
    with_organic: Decimal
    without: Decimal
    lines: list[OrganicLine] = Field(default_factory=list)
    missing: list[OrganicLine] = Field(
        default_factory=list, description="Madvarer, hvor vi ikke fandt en øko-udgave."
    )


def _can_change(ln: LineChoice) -> bool:
    return bool(ln.status in ("ok", "tjek") and ln.product and not ln.with_gluten and not ln.anyway)


def _other(
    goods: Catalogue, store: str, ln: LineChoice, profile: Profile, organic: bool
) -> dict[str, Any] | None:
    now = ln.product.model_dump() if ln.product else {}
    known = goods.get(store, [ln.product.id]).get(ln.product.id, {}) if ln.product else {}
    return version(
        goods, store, {**known, **now}, profile, organic, None if ln.grocery else ln.item
    )


def _organic_now(goods: Catalogue, store: str, ln: LineChoice) -> bool:
    """The night's catalogue has the store's marks, also when the prices came without them."""
    known = goods.get(store, [ln.product.id]).get(ln.product.id) if ln.product else None
    return is_organic(known or {}) or bool(ln.product and is_organic(ln.product.model_dump()))


def _bought(store: str, ln: LineChoice, c: dict[str, Any], profile: Profile) -> ChosenProduct:
    """As many of the other version as the line needs."""
    if ln.grocery:
        return groceries._product(store, c, ln.product.quantity if ln.product else 1, profile)
    p = _product(store, c, _packs(ln.item, c, profile.rules.pack_tolerance), profile)
    if ln.product and ln.product.planned and ln.product.quantity != p.quantity:  # their own number
        p.planned = Planned(quantity=p.quantity, line_total=p.line_total)
        p.quantity = ln.product.quantity
        p.line_total = cost(p.price or Decimal(0), p.offer_text, p.quantity)
    return p


def cart(goods: Catalogue, quote: StoreQuote, profile: Profile) -> OrganicCart:
    """Slow enough to run in a thread."""
    answer = OrganicCart(store=quote.store, with_organic=quote.total, without=quote.total)
    for ln in quote.lines:
        if not _can_change(ln) or not ln.product:
            continue
        now = _organic_now(goods, quote.store, ln)
        found = _other(goods, quote.store, ln, profile, not now)
        other = _bought(quote.store, ln, found, profile) if found else None
        line = OrganicLine(
            item=ln.item, grocery=ln.grocery, name=ln.product.name, organic=now, other=other
        )
        answer.lines.append(line)
        if other and now:
            answer.without += other.line_total - ln.product.line_total
        elif other:
            answer.with_organic += other.line_total - ln.product.line_total
        elif not now and not groceries.not_food(ln.product.name, ln.product.category):
            answer.missing.append(line)
    return answer


def _put(store: str, ln: LineChoice, c: dict[str, Any], profile: Profile) -> None:
    home = groceries.not_food(c.get("name") or "", c.get("category"))
    verdict = None if home else allergy.rate(store, c, profile)
    sure = verdict is None or (_worry(store, c, profile) == 0)
    ln.product, ln.gluten = _bought(store, ln, c, profile), verdict
    ln.status, ln.note = "ok" if sure else "tjek", None if sure or not verdict else verdict.reason
    ln.alternatives, ln.favourite, ln.favourite_note, ln.refused = [], False, None, None


def switch(
    goods: Catalogue,
    comparison: Comparison,
    store: str,
    profile: Profile,
    organic: bool,
) -> dict[str, tuple[str | None, Pin]]:
    """Change every product in one store's cart to its other version, in place. Returns what to
    remember for this shopping: {line: (the everyday good's id, the product)}."""
    quote = next(q for q in comparison.stores if q.store == store and q.ok)
    chosen: dict[str, tuple[str | None, Pin]] = {}
    for ln in quote.lines:
        if not _can_change(ln) or _organic_now(goods, store, ln) == organic:
            continue
        if found := _other(goods, store, ln, profile, organic):
            _put(store, ln, found, profile)
            ln.picked = not ln.grocery
            chosen[ln.item] = (ln.grocery, Pin(id=found["id"], name=found["name"][:200]))
    return chosen


def _cheaper_offer(now: ChosenProduct, other: ChosenProduct) -> bool:
    """The ordinary one costs less than usual, and no more than the organic one."""
    each = now.line_total / now.quantity
    reduced = bool(now.offer_text and now.normal_price and each < now.normal_price)
    return reduced and now.line_total <= other.line_total


def prefer(
    goods: Catalogue, comparison: Comparison, items: list[groceries.Grocery], profile: Profile
) -> Comparison:
    """For a household that wants øko: the organic version where there is one, unless the ordinary
    one is on offer. What they chose themselves is left alone."""
    if not profile.organic:
        return comparison
    comparison = comparison.model_copy(deep=True)
    pins = {g.id: g.pins for g in items}
    for quote in (q for q in comparison.stores if q.ok):
        for ln in quote.lines:
            own = ln.picked or ln.favourite or quote.store in pins.get(ln.grocery or "", {})
            if own or not _can_change(ln) or _organic_now(goods, quote.store, ln):
                continue
            found = _other(goods, quote.store, ln, profile, organic=True)
            if found and not _cheaper_offer(ln.product, _bought(quote.store, ln, found, profile)):
                _put(quote.store, ln, found, profile)
    settled = settle(comparison.stores, profile, comparison.plan_id)
    settled.lines, settled.check = comparison.lines, comparison.check
    return settled
