"""Compare the shopping list across stores and fill the cart in the one store we pick.

We shop in one store only. For each store we show the total with fees, what is missing or
sold out, and which products need a label check. A product that is not in stock is not
offered by handle-mcp at all, so it shows up as missing.

Gluten: for every line we pick the cheapest candidate that is the right food (see
``matching.py``) and safe (or approved by the household). A line where only uncertain products fit is marked "tjek" and is not put in the
cart unless the household says yes. A line where every candidate has gluten is "ikke glutenfri".
"""

from __future__ import annotations

import asyncio
import re
import statistics
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from . import allergy, favourites
from . import stores as st
from .brands import maker
from .declarations import DeclarationSource, add_to
from .gluten import (
    GlutenStatus,
    GlutenVerdict,
    approval_holds,
    classify,
    classify_product,
    labelled_gluten_free,
    list_mark,
    needs_the_list,
    product_key,
)
from .matching import (
    asks_for_fat,
    is_drink,
    is_fresh,
    is_variant,
    right_aisle,
    same_fat,
    same_food,
    search_query,
)
from .offers_tab import multi_price, normal_of
from .omit import found_in
from .profile import Profile
from .shopping import ShoppingList
from .stock import StockMemory
from .units import packs_needed, parse_size, piece_grams

LineStatus = Literal["ok", "tjek", "ikke_glutenfri", "mangler"]
CENT = Decimal("0.01")
LOOK_UP = 4  # ingredient lists to read at a time for one line, best candidates first
ROUNDS = 3
# Raise it when the gluten check or the choice gets better, so saved prices are found again.
CHECK = 21
MAX_LINES = 50  # handle-mcp's limit for one call
PARTS = 3  # price a list in this many parts at once: as many as we have connections
MIN_PART = 5
_NOT_FOOD = re.compile(r"drikke|kiosk|pleje|husholdning", re.IGNORECASE)
_FLOUR = re.compile(r"^tapiokamel\b", re.IGNORECASE)  # BilkaToGo keeps it with the supplements


class Planned(BaseModel):
    quantity: int
    line_total: Decimal


class ChosenProduct(BaseModel):
    id: str
    name: str
    size: str | None = None
    price: Decimal | None = None
    quantity: int
    line_total: Decimal
    planned: Planned | None = Field(
        None, description="Appens eget antal, når husstanden selv har valgt et andet."
    )
    offer_text: str | None = None
    normal_price: Decimal | None = Field(
        None, description="Prisen for én uden tilbuddet, når butikken oplyser den."
    )
    brand: str | None = Field(None, description="Mærket, når butikken oplyser det.")
    check: GlutenStatus | None = Field(
        None, description="Glutentjekket af netop denne vare, uden jeres godkendelse."
    )
    declaration: str | None = Field(
        None, description="Butikkens varedeklaration, når den afgjorde glutentjekket."
    )
    names: str | None = Field(None, description="Det korn, varedeklarationen nævner.")
    list_mark: str | None = Field(None, description="Aftryk af varedeklarationen, se godkendelser.")
    category: str | None = Field(None, description="Butikkens afdeling. Glutentjekket bruger den.")
    labels: list[str] = Field(
        default_factory=list, description="Glutenfri, når butikken siger det."
    )
    allergens: list[str] = Field(
        default_factory=list,
        description="Husstandens allergener, som varen har eller skal tjekkes for.",
    )
    allergy: str | None = Field(None, description="Til hjemmet: hvad butikken skriver, fx mærke.")


class Withdrawn(BaseModel):
    """A product the household approved, that the app no longer buys: its ingredient list on the
    store's website names gluten."""

    id: str
    name: str
    brand: str | None = None
    reason: str
    declaration: str | None = None


class Refused(BaseModel):
    """The product they chose, stopped by the gluten or an allergy, so the app can ask them."""

    id: str
    name: str
    brand: str | None = None
    size: str | None = None
    price: Decimal | None = None
    declaration: str | None = None
    reason: str
    names: str | None = Field(None, description="Det korn, varedeklarationen nævner.")
    allergens: list[str] = Field(default_factory=list, description="Det, den indeholder.")


class LineChoice(BaseModel):
    item: str
    status: LineStatus
    product: ChosenProduct | None = None
    gluten: GlutenVerdict | None = None
    alternatives: list[ChosenProduct] = Field(
        default_factory=list, description="Andre glutenfri eller usikre varer der passer."
    )
    note: str | None = None
    withdrawn: Withdrawn | None = Field(
        None, description="Godkendt af jer, men stoppet: varedeklarationen nævner gluten."
    )
    favourite: bool = Field(False, description="Det er jeres favorit.")
    picked: bool = Field(False, description="Valgt af husstanden, kun til denne plan.")
    favourite_note: str | None = Field(
        None, description="Jeres favorit blev ikke valgt, og hvorfor."
    )
    refused: Refused | None = Field(None, description="Valgt af jer, men stoppet af appen.")
    anyway: bool = Field(
        False, description="Købes, selv om appen fraråder den: valgt af jer, kun denne gang."
    )
    favourite_key: str | None = Field(None, description="Favoritten, linjen blev valgt ud fra.")
    grocery: str | None = Field(None, description="Id på daglivaren. Tom: linjen er madplanens.")
    with_gluten: bool = Field(
        False, description="Øl med gluten, som husstanden selv har valgt. Aldrig godkendt."
    )
    grocery_key: str | None = Field(None, description="Det, varen blev fundet ud fra.")
    looked: float | None = Field(None, description="Daglivarer: hvornår butikken blev spurgt.")


def as_bought(line: LineChoice, product: ChosenProduct) -> LineChoice:
    """The line with what came home. The gluten verdict follows the product: another one than the
    line chose must not wear the line's "glutenfri"."""
    new: dict[str, Any] = {"product": product, "alternatives": []}
    if line.product is None or product.id != line.product.id:
        safe = product.check == GlutenStatus.SAFE and not product.allergens
        new |= {"status": "ok" if safe else "tjek", "gluten": None, "note": None, "anyway": False}
    return line.model_copy(update=new)


class StoreQuote(BaseModel):
    store: str
    ok: bool = True
    error: str | None = None
    lines: list[LineChoice] = Field(default_factory=list)
    products_total: Decimal = Decimal(0)
    fees: dict[str, Decimal] = Field(default_factory=dict)
    total: Decimal = Decimal(0)
    estimated_total: Decimal = Field(
        Decimal(0), description="Total + et skøn for de varer butikken mangler (fra de andre)."
    )
    minimum_order: Decimal | None = None
    minimum_met: bool | None = None
    missing: list[str] = Field(default_factory=list)
    needs_check: list[str] = Field(default_factory=list)
    not_gluten_free: list[str] = Field(default_factory=list)
    on_offer: int = 0
    delivery_mode: str | None = None
    pickup_store: str | None = None
    unknown_fee: str | None = None
    notes: list[str] = Field(default_factory=list)


class Comparison(BaseModel):
    plan_id: str | None = None
    stores: list[StoreQuote]
    recommended: str | None
    summary: str
    budget_per_week: Decimal
    within_budget: bool | None = None
    lines: list[str] | None = Field(None, description="Indkøbslisten, som priserne gælder for.")
    allergies: list[str] = Field(
        default_factory=list, description="Allergenerne, som varerne er tjekket for."
    )
    ordinary: bool = Field(False, description="Almindelige varer: ikke tjekket for gluten.")
    organic: bool = Field(False, description="Fundet for en husstand, der helst vil have øko.")
    check: int = Field(0, description="Udgaven af glutentjekket, som priserne er fundet med.")


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except ArithmeticError:
        return None


def _product(
    store: str, c: dict[str, Any], quantity: int | None = None, profile: Profile | None = None
) -> ChosenProduct:
    """A candidate as our product. With another ``quantity`` than the store's, the total is
    without a possible "3 for 20" offer: the store's own cart shows the final price."""
    q = int(c.get("quantity") or 1)
    price = _dec(c.get("price"))
    total = _dec(c.get("line_total")) or (price or Decimal(0)) * q
    if quantity is not None and quantity != q:
        total = (price * quantity if price is not None else total * quantity / q).quantize(
            CENT, ROUND_HALF_UP
        )
        q = quantity
    return ChosenProduct(
        id=str(c.get("id")), name=c.get("name", ""), size=c.get("size"),
        price=price, quantity=q, line_total=total, offer_text=c.get("offer_text"), normal_price=normal_of(c),
        brand=maker(store, c.get("brand"), c.get("size")), **evidence(c, store, profile),
    )  # fmt: skip


def evidence(c: dict[str, Any], store: str = "", profile: Profile | None = None) -> dict[str, Any]:
    """The gluten check of a product, and what it rests on besides the name. With ``profile`` also
    the household's allergens that its label has not been checked for."""
    ordinary = profile is not None and profile.ordinary
    verdict = classify_product(c)
    rated = allergy.rate(store, c, profile) if profile else None
    allergens = rated.allergens if rated else []
    if ordinary:  # the gluten is no question: only their allergens are
        verdict = GlutenVerdict(status=GlutenStatus.SAFE, reason=rated.reason)
    return {
        "allergens": allergens,
        "check": verdict.status,
        # Also when the check only holds because there is a text: it is checked again from this.
        "declaration": c.get("declaration")
        if verdict.declared or allergens or needs_the_list({**c, "declaration": None})
        else None,
        "names": verdict.names,
        "list_mark": list_mark(c.get("declaration")),
        "category": c.get("category"),  # the check reads it, so it is needed to check again
        "labels": ["Glutenfri"] if labelled_gluten_free(c) else [],
    }


def refused(store: str, c: dict[str, Any], verdict: GlutenVerdict) -> Refused:
    return Refused(
        id=str(c.get("id")), name=c.get("name") or "", size=c.get("size"), price=_dec(c.get("price")),
        brand=maker(store, c.get("brand"), c.get("size")), declaration=c.get("declaration"),
        reason=verdict.reason, names=verdict.names, allergens=verdict.allergens,
    )  # fmt: skip


def withdrawn(store: str, rated: list[tuple[dict[str, Any], Any]]) -> Withdrawn | None:
    """The first product among these that lost its approval, for the warning in the app."""
    for c, v in rated:
        if v is not None and v.withdrawn:
            return Withdrawn(
                id=str(c.get("id")), name=c.get("name") or "", reason=v.reason,
                brand=maker(store, c.get("brand"), c.get("size")),
                declaration=c.get("declaration"),
            )  # fmt: skip
    return None


def rules_changed(comparison: Comparison, profile: Profile) -> bool:
    """Saved prices were found with an older gluten check, or hold a product that was called
    gluten-free by a looser one. Or the household's allergies are not the same any more."""
    return (
        comparison.check < CHECK
        or comparison.allergies != profile.allergies()
        or comparison.ordinary != profile.ordinary
        or comparison.organic != profile.organic
        or any(
            ln.product and found_in(ln.product.name, profile.omitted())
            for q in comparison.stores
            for ln in q.lines
        )
        or any(
            ln.favourite_key != favourites.key_for(item_name(ln.item), profile)
            for q in comparison.stores
            for ln in q.lines
            if not ln.grocery
        )
        or any(
            profile.gluten_free
            and p.check == GlutenStatus.SAFE
            and classify_product(
                p.model_dump(include={"name", "size", "category", "declaration", "labels"})
            ).status
            != GlutenStatus.SAFE
            for q in comparison.stores
            for ln in q.lines
            for p in [ln.product, *ln.alternatives]
            if p
        )
    )


def item_name(item: str) -> str:
    """Our list line without the amount: "kartofler 2000 g" -> "kartofler"."""
    return item.rsplit(" ", 2)[0] if _needed(item) else item


def _needed(item: str) -> tuple[float, str] | None:
    """The amount on our own list line, e.g. 'kartofler 2000 g' -> (2000, 'g')."""
    parts = item.rsplit(" ", 2)
    if len(parts) == 3 and parts[2] in ("g", "ml", "stk"):
        try:
            return float(parts[1]), parts[2]
        except ValueError:
            return None
    return None


def _packs(item: str, c: dict[str, Any], tolerance: float) -> int | None:
    """Packs to buy for the line. None: the sizes cannot be compared, keep the store's number."""
    need = _needed(item)
    if not need:
        return None
    amount, unit = need
    size = parse_size(c.get("size"), unit)
    if not size:
        return None
    if unit == "stk" and size[1] == "g":  # 2 tomatoes against a 400 g tray
        weight = piece_grams(item_name(item)) or 0
        if weight < 50:  # herbs and the like: one is one pack
            return None
        amount, unit = amount * weight, "g"
    elif unit == "g" and size[1] == "stk":  # 800 g of apples, sold by the piece
        weight = piece_grams(item_name(item)) or 0
        if weight < 50:
            return None
        amount, unit = amount / weight, "stk"
    if {unit, size[1]} == {"g", "ml"}:  # yoghurt and cream are sold by both
        unit = size[1]
    return packs_needed(amount, size[0], tolerance) if unit == size[1] else None


Rated = tuple[dict[str, Any], GlutenVerdict]


def with_what(verdict: GlutenVerdict) -> str:
    """What rules a product out."""
    return allergy.words(verdict.allergens) or "gluten"


def _rate(line: dict[str, Any], store: str, profile: Profile) -> list[Rated]:
    """The line's products in stock, each with a gluten verdict."""
    blocked, omit = set(profile.blocked_products), profile.omitted()
    candidates = list(line.get("candidates") or [])
    if not candidates and line.get("product"):
        candidates = [{**line["product"], "quantity": line.get("quantity"),
                       "line_total": line.get("line_total")}]  # fmt: skip
    rated: list[Rated] = []
    for c in candidates:
        key = product_key(store, str(c.get("id")))
        if key in blocked or c.get("available") is False:
            continue
        if found_in(c.get("name") or "", omit):  # "Tomater m. basilikum"
            continue
        rated.append((c, allergy.rate(store, c, profile)))
    return rated


_LACTOSE_FREE = re.compile(r"la[ck]tose?\s*-?fr(?:i|ee)|lactofree", re.IGNORECASE)


_BEST_BEFORE = re.compile(r"bedst før\D{0,6}(\d{1,2})[-/.](\d{1,2})", re.IGNORECASE)
KEEPS = 7  # days a product must last to be chosen for a week's plan


def short_dated(c: dict[str, Any], today: date | None = None) -> bool:
    """nemlig sells food near its date at a reduced price, with "Bedst før 27-12" in the size.
    It may be too old on the day of the dinner, so another one is chosen when there is one."""
    found = _BEST_BEFORE.search(f"{c.get('name') or ''} {c.get('size') or ''}")
    if not found:
        return False
    today = today or date.today()
    # No year is given: it is the next such date, or one that passed within the last two months.
    days = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            days.append((date(year, int(found[2]), int(found[1])) - today).days)
        except ValueError:
            continue
    return min((d for d in days if d > -60), default=0) < KEEPS


def _reduced(store: str, c: dict[str, Any], packs: int | None) -> bool:
    """Whether it costs less than usual when we buy ``packs`` of it. "2 for 80" does not for one."""
    price, before = _dec(c.get("price")), _dec(c.get("before_price"))
    if price is None or not c.get("offer_text"):
        return False
    if before is not None:
        return before > price
    multi = multi_price(c["offer_text"], price)
    return (
        (packs or 1) >= multi.count if multi else store != "nemlig"
    )  # there: a price for buying more


def _fitting(
    item: str, rated: list[Rated], profile: Profile, store: str
) -> tuple[list[Rated], list[Rated]]:
    """The products that are the right food, and the ones of them we may use, best first."""
    name = item_name(item)
    wish = favourites.wish_for(name, profile)

    def stands(c: dict[str, Any]) -> int:
        return favourites.standing(wish, store, c) if wish else favourites.Standing.ALLOWED

    fitting = [
        (c, v)
        for c, v in rated
        if stands(c) <= favourites.Standing.FAVOURITE
        or is_drink(name, c)
        or same_food(name, c.get("name", ""))
        and not is_variant(name, c)
        and right_aisle(name, c.get("name", ""), c.get("category"))
        and (not _NOT_FOOD.search(c.get("category") or "") or _FLOUR.search(c.get("name") or ""))
    ]

    avoids = profile.avoids()
    # Lactose-free is still milk, but it is what someone who would rather avoid milk may want.
    ordinary = "mælk" not in avoids and not _LACTOSE_FREE.search(name)

    def total(c: dict[str, Any]) -> Decimal:
        return _product("", c, _packs(item, c, profile.rules.pack_tolerance)).line_total

    def fat(c: dict[str, Any]) -> int:
        """Meat on offer goes first, whatever its fat. Otherwise the fat the recipe asks for."""
        if not by_fat:
            return 0
        packs = _packs(item, c, profile.rules.pack_tolerance)
        if _reduced(store, c, packs) and total(c) <= dear:
            return 0
        return 1 if same_fat(name, c.get("name") or "") else 2

    def rank(cv: Rated) -> tuple:
        c, v = cv
        label = " ".join(str(c.get(k) or "") for k in ("name", "brand", "size"))
        return (
            stands(c),  # their favourite goes before all others. An uncertain one must be checked.
            stands(c) <= favourites.Standing.FAVOURITE and favourites.closeness(name, c),
            allergy.second_best(name, c, v, profile),  # never a doubt when there is a safe one
            bool(avoids and allergy.check(c, avoids).has),
            ordinary and bool(_LACTOSE_FREE.search(label)),
            short_dated(c),
            v.declared,  # the pack's own mark is better proof than the text on a website
            fat(c),
            not is_fresh(c.get("category")),  # fresh before cans and frozen
            total(c),
            not c.get("offer_text"),
        )

    usable = [
        (c, v)
        for c, v in fitting
        if v.status != GlutenStatus.CONTAINS
        and stands(c) <= favourites.Standing.ALLOWED
        # Ready-made food is often made with wheat: only what is checked, never a "tjek" that they
        # did not choose themselves.
        and (
            profile.ordinary
            or name not in _ready()
            or v.status == GlutenStatus.SAFE
            or stands(c) == favourites.Standing.CHOSEN
        )
    ]
    by_fat = asks_for_fat(name)
    # An offer that costs more than what the recipe asks for is no saving.
    totals = [(not same_fat(name, c.get("name") or ""), total(c)) for c, _ in usable]
    dear = min(totals, default=(False, Decimal(0)))[1]
    return fitting, sorted(usable, key=rank)


def usable_products(
    name: str, products: list[dict[str, Any]], profile: Profile, store: str
) -> list[dict[str, Any]]:
    """The products we would put in the cart for ``name``, among a store's goods."""
    rated = _rate({"item": name, "candidates": products}, store, profile)
    return [c for c, _ in _fitting(name, rated, profile, store)[1]]


def _ready() -> frozenset[str]:
    from .easy import READY  # easy imports this module

    return READY


def _choose(line: dict[str, Any], store: str, profile: Profile) -> LineChoice:
    """The household's favourite, else the cheapest product that is the right food, enough of it,
    and gluten-free."""
    choice = _choose_any(line, store, profile)
    wish = favourites.wish_for(item_name(choice.item), profile)
    if wish is None:
        return choice
    products = list(line.get("candidates") or [])
    pin = wish.pin(store)
    if pin and pin.anyway:
        ours = [cv for cv in _rate(line, store, profile) if str(cv[0].get("id")) == pin.id]
        if ours and ours[0][1].status != GlutenStatus.SAFE:
            c, verdict = ours[0]
            packs = _packs(choice.item, c, profile.rules.pack_tolerance)
            return LineChoice(
                item=choice.item, status="ok", anyway=True, picked=True, gluten=verdict,
                product=_product(store, c, packs, profile), favourite_key=wish.key,
            )  # fmt: skip
    choice.favourite_key = wish.key
    chosen = next(
        (c for c in products if choice.product and str(c.get("id")) == choice.product.id), None
    )
    got = choice.product.id if choice.product else None
    pick = wish.picks.get(store)
    choice.picked = pick is not None and got == pick.id
    choice.favourite = (
        chosen is not None
        and not choice.picked
        and favourites.standing(wish, store, chosen) <= favourites.Standing.FAVOURITE
    )
    if favourites.missed(wish, store, got, choice.favourite or choice.picked):
        choice.favourite_note = favourites.missing_text(wish, store, products, profile)
        if no := favourites.refused_one(wish, store, products, profile):
            choice.refused = refused(store, *no)
    if wish.rules and choice.product is None and choice.status == "mangler":
        choice.note = favourites.rule_note(wish, store, products)
    return choice


def _choose_any(line: dict[str, Any], store: str, profile: Profile) -> LineChoice:
    item = line.get("item", "")
    rated = _rate(line, store, profile)
    if not rated:
        return LineChoice(item=item, status="mangler", note="Ikke på lager eller ikke fundet.")
    fitting, usable = _fitting(item, rated, profile, store)
    stopped = withdrawn(store, fitting)
    others = [c for c, v in rated if v.status != GlutenStatus.CONTAINS]
    if not usable:
        gluten = [cv for cv in fitting if cv[1].status == GlutenStatus.CONTAINS]
        if gluten or not others:
            return LineChoice(
                item=item, status="ikke_glutenfri", gluten=(gluten or rated)[0][1],
                withdrawn=stopped,
                note=f"Butikken har den kun med {with_what((gluten or rated)[0][1])}. "
                "Byt retten, eller vælg en anden vare.",
            )  # fmt: skip
        return LineChoice(
            item=item, status="mangler", alternatives=[_product(store, c, None, profile) for c in others[:3]],
            note="Ingen vare passer sikkert. Se alternativerne.",
        )  # fmt: skip

    def built(c: dict[str, Any]) -> ChosenProduct:
        return _product(store, c, _packs(item, c, profile.rules.pack_tolerance), profile)

    chosen, verdict = usable[0]
    return LineChoice(
        item=item, status="ok" if verdict.status == GlutenStatus.SAFE else "tjek",
        product=built(chosen), gluten=verdict, withdrawn=stopped,
        alternatives=[built(c) for c, _ in usable[1:4]],
        note=None if verdict.status == GlutenStatus.SAFE else verdict.reason,
    )  # fmt: skip


def analyse(raw: dict[str, Any], profile: Profile, plan_id: str | None = None) -> Comparison:
    """Turn handle-mcp's compare_basket answer into our per-store view and a recommendation."""
    quotes: list[StoreQuote] = []
    for store, q in (raw.get("stores") or {}).items():
        if not isinstance(q, dict) or "error" in q:
            err = q.get("error") if isinstance(q, dict) else "ukendt fejl"
            quotes.append(StoreQuote(store=store, ok=False, error=str(err)))
            continue
        lines = [_choose(line, store, profile) for line in q.get("lines", [])]
        lines += [LineChoice(item=i, status="mangler", note="Ikke på lager eller ikke fundet.")
                  for i in q.get("missing", [])]  # fmt: skip
        fees = {k: _dec(v) or Decimal(0) for k, v in (q.get("fees") or {}).items()}
        quotes.append(StoreQuote(
            store=store, lines=lines, fees=fees, minimum_order=_dec(q.get("minimum_order")),
            delivery_mode=q.get("delivery_mode"), pickup_store=q.get("pickup_store"),
            unknown_fee=q.get("unknown_fee"), notes=list(q.get("notes") or []),
        ))  # fmt: skip
    return settle(quotes, profile, plan_id)


def _add_up(sq: StoreQuote) -> None:
    counted = [ln.product for ln in sq.lines if ln.status in ("ok", "tjek") and ln.product]
    sq.products_total = sum((p.line_total for p in counted), Decimal(0))
    sq.total = sq.products_total + sum(sq.fees.values(), Decimal(0))
    sq.minimum_met = None if sq.minimum_order is None else sq.products_total >= sq.minimum_order
    sq.missing = [ln.item for ln in sq.lines if ln.status == "mangler"]
    sq.needs_check = [ln.item for ln in sq.lines if ln.status == "tjek"]
    sq.not_gluten_free = [ln.item for ln in sq.lines if ln.status == "ikke_glutenfri"]
    sq.on_offer = sum(1 for p in counted if p.offer_text)


def settle(quotes: list[StoreQuote], profile: Profile, plan_id: str | None) -> Comparison:
    """Totals and a recommendation from the lines. Call it again whenever the lines change."""
    for sq in quotes:
        if sq.ok:
            _add_up(sq)
    # Estimate the cost of what a store lacks from what the others charge for it.
    prices: dict[str, list[Decimal]] = {}
    for sq in quotes:
        for ln in sq.lines:
            if ln.status in ("ok", "tjek") and ln.product:
                prices.setdefault(ln.item, []).append(ln.product.line_total)
    for sq in quotes:
        if not sq.ok:
            continue
        lacking = [*sq.missing, *sq.not_gluten_free]
        guess = sum((Decimal(statistics.median(prices[i])) for i in lacking if i in prices),
                    Decimal(0))  # fmt: skip
        sq.estimated_total = (sq.total + guess).quantize(CENT, ROUND_HALF_UP)

    return _recommend(quotes, profile, plan_id)


def only_goods(comparison: Comparison, profile: Profile, goods: bool = True) -> Comparison:
    """The prices without the plan's own lines, after the household emptied the cart. Fees stay,
    and so do the everyday goods, unless ``goods`` is false. ``profile``: as in ``for_days``."""
    quotes = [
        q.model_copy(update={"lines": [ln for ln in q.lines if goods and ln.grocery]})
        for q in comparison.stores
    ]
    settled = settle(quotes, profile, comparison.plan_id)
    keep = ("check", "allergies", "ordinary", "organic")
    return settled.model_copy(update={"lines": [], **{k: getattr(comparison, k) for k in keep}})


def _recommend(quotes: list[StoreQuote], profile: Profile, plan_id: str | None) -> Comparison:
    budget = profile.rules.budget_per_week
    usable = [q for q in quotes if q.ok and q.lines]
    if not usable:
        errors = "; ".join(f"{q.store}: {q.error}" for q in quotes if q.error)
        return Comparison(plan_id=plan_id, stores=quotes, recommended=None, budget_per_week=budget,
                          summary=f"Ingen butik kunne prise listen. {errors}".strip())  # fmt: skip

    def rank(q: StoreQuote) -> tuple[bool, int, Decimal]:
        """Home delivery first, then the fewest problems, then the price."""
        problems = len(q.missing) + len(q.not_gluten_free) + (q.minimum_met is False)
        return (q.delivery_mode == "pickup", problems, q.estimated_total)

    usable.sort(key=lambda q: q.estimated_total)
    best = min(usable, key=rank)
    home = next((q for q in usable if q.store == profile.home_store), None)
    if (
        home
        and home is not best
        and rank(home)[:2] <= rank(best)[:2]
        and home.estimated_total <= best.estimated_total * Decimal("1.02")
    ):
        best = home  # within 2 %: stay with the store we know
    fee_text = f" (uden {best.unknown_fee})" if best.unknown_fee else ""
    parts = [f"Handl i {best.store}: {best.total} kr. inkl. gebyrer{fee_text}."]
    others = [q for q in usable if q is not best]
    if others:
        diffs = ", ".join(f"{q.store} {q.estimated_total} kr." for q in others)
        parts.append(f"Til sammenligning, med skøn for varer de mangler: {diffs}")
    if best.missing:
        parts.append(f"Mangler eller udsolgt: {', '.join(best.missing)}.")
    if best.needs_check:
        what = allergy.words(
            [
                *(["gluten"] if profile.gluten_free else []),
                *(a for a in profile.allergies() if a != "gluten"),
            ]
        )
        parts.append(f"Tjek etiketten for {what}: {', '.join(best.needs_check)}.")
    if best.minimum_met is False:
        parts.append(f"Under minimumskøb på {best.minimum_order} kr.")
    within = best.total <= budget
    parts.append(
        f"Inden for budgettet på {budget} kr." if within else f"Over budgettet på {budget} kr."
    )
    return Comparison(
        plan_id=plan_id, stores=quotes, recommended=best.store, summary=" ".join(parts),
        budget_per_week=budget, within_budget=within, allergies=profile.allergies(),
        ordinary=profile.ordinary, organic=profile.organic,
    )  # fmt: skip


async def _raw_comparison(
    gw: st.StoreGateway, lines: list[str], stores: list[str]
) -> dict[str, Any]:
    """compare_basket for lists of any length. handle-mcp looks up one line at a time in each
    store, so the list is asked for in a few parts side by side."""
    size = min(MAX_LINES, max(MIN_PART, -(-len(lines) // PARTS)))
    parts = [lines[start : start + size] for start in range(0, len(lines), size)]
    merged: dict[str, Any] = {}
    for raw in await asyncio.gather(*(st.compare_basket(gw, part, stores) for part in parts)):
        for store, quote in (raw.get("stores") or {}).items():
            first = merged.get(store)
            if first is None or "error" in quote:
                merged[store] = quote
            elif "error" not in first:
                first["lines"] = [*first.get("lines", []), *quote.get("lines", [])]
                first["missing"] = [*first.get("missing", []), *quote.get("missing", [])]
    return {"stores": merged}


def usual_queries(name: str) -> list[str]:
    """With "glutenfri" nemlig and REMA 1000 mostly give other gluten-free goods, so spice pastes,
    baking powder and the like are also searched for without it. Never bread or pasta: there the
    plain word only finds gluten."""
    query = search_query(name)
    if query == "madlavningsfløde":  # most of it has wheat, so look for the other kind too
        return [query, "cremefine"]
    if asks_for_fat(name) and query in ("hakket svinekød", "hakket grisekød"):
        return [query, "hakket kalv"]  # that will do too, see ``same_food``
    plain = query.removeprefix("glutenfri ")
    if plain == query or classify(plain).status == GlutenStatus.CONTAINS:
        return [query]
    return [query, plain]


async def _find_favourites(
    gw: st.StoreGateway,
    raw: dict[str, Any],
    profile: Profile,
    source: DeclarationSource | None,
) -> None:
    """Search for the household's favourites, as compare_basket only gives the usual products."""

    async def one(store: str, line: dict[str, Any]) -> None:
        wish = favourites.wish_for(item_name(line["item"]), profile)
        if wish is None:
            return
        if not line.get("candidates") and line.get("product"):
            line["candidates"] = [{**line["product"], "quantity": line.get("quantity"),
                                   "line_total": line.get("line_total")}]  # fmt: skip
        found = line["candidates"] = list(line.get("candidates") or [])
        await find_favourite(gw, wish, store, found, source)

    jobs = []
    for store, quote in raw["stores"].items():
        if "error" in quote:
            continue
        quote["lines"] = [*quote.get("lines", []), *({"item": i} for i in quote.get("missing", []))]
        quote["missing"] = []
        jobs += [one(store, line) for line in quote["lines"]]
    await asyncio.gather(*jobs)


async def find_favourite(
    gw: st.StoreGateway,
    wish: favourites.Wish,
    store: str,
    products: list[dict[str, Any]],
    source: DeclarationSource | None,
) -> None:
    """Add what the store has of a favourite to ``products``. Stops at the first in stock. The
    very product they chose is searched for by its name before another of the same kind will do."""
    usual = favourites.Standing.FAVOURITE if wish.likes else favourites.Standing.ALLOWED
    aim = favourites.Standing.CHOSEN if wish.pin(store) else usual

    async def there() -> bool:
        await favourites.read_layers(source, wish, store, products)
        return any(
            c.get("available") is not False and favourites.standing(wish, store, c) <= aim
            for c in products
        )

    for query in favourites.searches(wish, store):
        if await there():
            return
        try:
            more = (await st.search_products(gw, query, [store], limit=25)).get(store)
        except st.StoreError:
            return
        if isinstance(more, list):
            known = {str(c.get("id")) for c in products}
            products += [c for c in more if str(c.get("id")) not in known]
        aim = usual
    await there()


async def _search_again(gw: st.StoreGateway, raw: dict[str, Any], profile: Profile) -> None:
    """Search by our own words for each line without a safe product, and add what we find.

    compare_basket gives 5 candidates by name only, so it misses e.g. "Fusilli" with
    "glutenfri" in the size text when we ask for gluten-free pasta. Minced meat is always searched
    for, as an offer on another percentage of fat may not be among the 5.
    """

    async def one(store: str, line: dict[str, Any]) -> None:
        meat = asks_for_fat(item_name(line["item"]))
        if not meat and _choose(line, store, profile).status == "ok":
            return
        queries = usual_queries(item_name(line["item"]))
        # A cream that must be checked has mostly wheat, so there it takes a safe one.
        enough = ("ok",) if "cremefine" in queries else ("ok", "tjek")
        for query in queries:
            try:
                found = (await st.search_products(gw, query, [store], limit=25)).get(store)
            except st.StoreError:
                return
            if isinstance(found, list):
                known = {str(c.get("id")) for c in line.get("candidates") or []}
                line["candidates"] = [
                    *(line.get("candidates") or []),
                    *(p for p in found if str(p.get("id")) not in known),
                ]
            if not meat and _choose(line, store, profile).status in enough:
                return

    jobs = []
    for store, quote in raw["stores"].items():
        if "error" in quote:
            continue
        quote["lines"] = [*quote.get("lines", []), *({"item": i} for i in quote.get("missing", []))]
        quote["missing"] = []
        jobs += [one(store, line) for line in quote["lines"]]
    await asyncio.gather(*jobs)


async def read_lists(
    source: DeclarationSource | None, raw: dict[str, Any], profile: Profile
) -> None:
    """Read the ingredient list of the product we are about to choose for each line, and of the
    next best ones while there is still a doubt. What it says can move the choice to another
    product, so look again a few times. Approved products are read too: recipes change."""
    if source is None:
        return
    approved = profile.approved_keys()

    async def in_store(store: str, lines: list[dict[str, Any]]) -> None:
        for _ in range(ROUNDS):
            ask: list[dict[str, Any]] = []
            for line in lines:
                rated = _rate(line, store, profile)
                _, usable = _fitting(line.get("item", ""), rated, profile, store)
                if not usable:
                    continue
                best, verdict = usable[0]
                if verdict.status == GlutenStatus.SAFE:
                    ours = product_key(store, str(best.get("id"))) in approved
                    plain = is_fresh(best.get("category")) and not ours
                    unread = [] if plain or "declaration" in best else [best]
                else:
                    unread = [c for c, _ in usable if "declaration" not in c][:LOOK_UP]
                if verdict.status == GlutenStatus.SAFE and asks_for_fat(item_name(line["item"])):
                    # An offer on the same meat may only be behind because its list is not read.
                    offers = (
                        c for c, _ in usable if c.get("offer_text") and "declaration" not in c
                    )
                    unread += [c for c in offers if c not in unread][:LOOK_UP]
                ask += unread
            if not ask:
                return
            await add_to(source, store, ask)

    await asyncio.gather(
        *(in_store(s, q.get("lines", [])) for s, q in raw["stores"].items() if "error" not in q)
    )


def for_days(profile: Profile, days: int) -> Profile:
    """The weekly budget scaled to the plan's length (14 days: twice as much)."""
    if days == 7:
        return profile
    budget = (profile.rules.budget_per_week * days / 7).quantize(Decimal(1), ROUND_HALF_UP)
    rules = profile.rules.model_copy(update={"budget_per_week": budget})
    return profile.model_copy(update={"rules": rules})


async def _look_up(
    gw: st.StoreGateway, lines: list[str], profile: Profile, source: DeclarationSource | None
) -> dict[str, Any]:
    raw = await _raw_comparison(gw, lines, list(profile.stores))
    await _find_favourites(gw, raw, profile, source)
    await read_lists(source, raw, profile)  # it may settle a line without another search
    await _search_again(gw, raw, profile)
    await read_lists(source, raw, profile)
    return raw


async def _look_up_new(
    gw: st.StoreGateway,
    lines: list[str],
    profile: Profile,
    source: DeclarationSource | None,
    memory: StockMemory,
) -> dict[str, Any]:
    """As ``_look_up``, but each store is only asked about what it has not just answered."""
    items = {i: item_name(i) for i in lines}
    ask: dict[tuple[str, ...], list[str]] = {}
    for store in profile.stores:
        if new := memory.missing(store, items, profile):
            ask.setdefault(new, []).append(store)
    errors: dict[str, Any] = {}

    async def one(new: tuple[str, ...], stores: list[str]) -> None:
        asked = profile.model_copy(update={"stores": stores})
        raw = await _look_up(gw, list(new), asked, source)
        memory.keep(raw, items, profile)
        errors.update({s: q for s, q in raw["stores"].items() if "error" in q})

    await asyncio.gather(*(one(new, stores) for new, stores in ask.items()))
    answers: dict[str, Any] = {}
    for store in profile.stores:
        if store in errors:
            answers[store] = errors[store]
        elif not memory.missing(store, items, profile):
            answers[store] = memory.answer(store, items, profile)
        else:
            answers[store] = {"error": "Butikken svarede ikke på hele listen. Prøv igen."}
    return {"stores": answers}


async def compare(
    gw: st.StoreGateway,
    shopping: ShoppingList,
    profile: Profile,
    days: int = 7,
    source: DeclarationSource | None = None,
    memory: StockMemory | None = None,
) -> Comparison:
    """``days``: the plan's length (see ``for_days``). ``source``: where ingredient lists are.
    ``memory``: what the stores answered within the last half hour is not asked for again."""
    profile = for_days(profile, days)
    if memory is None or not shopping.lines:
        raw = await _look_up(gw, shopping.lines, profile, source)
    else:
        raw = await _look_up_new(gw, shopping.lines, profile, source, memory)
    return analyse(raw, profile, shopping.plan_id).model_copy(
        update={
            "lines": shopping.lines,
            "check": CHECK,
            "allergies": profile.allergies(),
            "ordinary": profile.ordinary,
        }
    )


async def reprice(
    gw: st.StoreGateway,
    comparison: Comparison,
    profile: Profile,
    store: str,
    days: int = 7,
    source: DeclarationSource | None = None,
    again: str | None = None,
) -> Comparison:
    """The saved prices after they chose another product, by looking up only the lines it is about.
    ``again``: a line to look up also when the choice is the same, as they just approved it.
    Everything is checked as in ``compare``. ``store``: where they chose it, so it must answer."""
    keys = {i: favourites.key_for(item_name(i), profile) for i in comparison.lines or []}
    quotes = [q.model_copy(deep=True) for q in comparison.stores]
    ours = [ln for q in quotes if q.ok for ln in q.lines if not ln.grocery]
    changed = [
        i for i in keys
        if i == again or any(ln.item == i and ln.favourite_key != keys[i] for ln in ours)
    ]  # fmt: skip
    if not changed:
        return comparison
    asked = profile.model_copy(update={"stores": [q.store for q in quotes if q.ok]})
    raw = await _look_up(gw, changed, for_days(asked, days), source)
    found = {q.store: q for q in analyse(raw, profile).stores}
    if store not in found or not found[store].ok:
        raise st.StoreError(found[store].error if store in found else "Butikken svarede ikke.")
    for quote in quotes:
        new = found.get(quote.store)
        fresh = {ln.item: ln for ln in new.lines} if new and new.ok else {}
        for at, ln in enumerate(quote.lines):
            if ln.grocery or ln.item not in changed:
                continue
            # A store that did not answer keeps the product it had, which was checked then.
            quote.lines[at] = fresh.get(ln.item, ln)
            quote.lines[at].favourite_key = keys[ln.item]
    settled = settle(quotes, for_days(profile, days), comparison.plan_id)
    return settled.model_copy(
        update={k: getattr(comparison, k) for k in ("lines", "check", "allergies", "ordinary")}
    )


def wishes(lines: list[str], profile: Profile) -> dict[str, str]:
    """What they have chosen for the lines. Different from when the cart was filled: fill again."""
    keys = {i: favourites.key_for(item_name(i), profile) for i in lines}
    return {i: key for i, key in keys.items() if key}


def counts_in(lines: list[str], counts: dict[str, dict[str, int]], store: str) -> dict[str, int]:
    """The numbers they have chosen in a store for what is on the list. As with ``wishes``."""
    return {i: counts[i][store] for i in lines if store in counts.get(i, {})}


async def check_approved(
    source: DeclarationSource | None, comparison: Comparison, store: str, profile: Profile
) -> Comparison:
    """Read the ingredient lists of the approved products once more, just before they go in the
    cart: the prices may be days old. A product that names gluten or one of their allergens now is taken off its line, unless they
    added it anyway."""
    approvals = profile.approvals()
    comparison = comparison.model_copy(deep=True)
    lines = [
        (ln, ln.product.model_dump(include={"id", "name", "size", "brand", "category", "labels"}))
        for q in comparison.stores if q.store == store and q.ok
        for ln in q.lines
        if ln.product and not ln.anyway and product_key(store, ln.product.id) in approvals
    ]  # fmt: skip
    if source is None or not lines:
        return comparison
    await add_to(source, store, [c for _, c in lines])
    changed = False
    for ln, c in lines:
        verdict = allergy.rate(store, c, profile)
        holds = verdict.withdrawn or (verdict.allergens and verdict.status == GlutenStatus.CONTAINS)
        if not holds or not ln.product:
            continue
        changed = True
        ln.gluten, ln.note, ln.withdrawn = verdict, verdict.reason, withdrawn(store, [(c, verdict)])
        if verdict.status == GlutenStatus.CONTAINS:
            ln.status, ln.product = "ikke_glutenfri", None
        else:
            ln.status, ln.product = (
                "tjek",
                ln.product.model_copy(update=evidence(c, store, profile)),
            )
    if not changed:
        return comparison
    settled = settle(comparison.stores, profile, comparison.plan_id)
    settled.lines, settled.check = comparison.lines, comparison.check
    return settled


class CheckoutResult(BaseModel):
    store: str
    url: str | None
    added: dict[str, int]
    skipped: list[str]
    withdrawn: list[str] = Field(
        default_factory=list, description="Varer, I har godkendt, som nu nævner gluten."
    )
    failed: list[str] = Field(
        default_factory=list, description="Varer, butikken ikke tog imod. Antal 0 i added."
    )
    kept: list[str] = Field(
        default_factory=list, description="Varer fra sidst, der ikke kunne tages ud af kurven."
    )
    stuck: dict[str, int] = Field(
        default_factory=dict, exclude=True, description="De samme, {id: antal}."
    )
    cart_total: Decimal | None = None
    message: str
    before: dict[str, int] | None = Field(
        None, exclude=True, description="Kurven før vi fyldte den. None: den kunne ikke læses."
    )


class CartOrder(BaseModel):
    """What the app has put in a store's cart for one week. Shared by every phone, so filling
    the cart twice (or from two phones) never doubles the products."""

    week_start: str
    store: str
    plan_id: str
    added: dict[str, int] = Field(default_factory=dict)
    stuck: dict[str, int] = Field(
        default_factory=dict,
        description="Lagt i tidligere og ikke til at fjerne. De er stadig vores at tage ud.",
    )
    url: str | None = None
    cart_total: Decimal | None = None
    skipped: list[str] = Field(default_factory=list)
    filled_at: str
    lines: list[str] | None = Field(None, description="Indkøbslisten, da kurven blev fyldt.")
    outdated: bool = Field(False, description="Listen er ændret siden: kurven skal fyldes igen.")
    ordinary: bool = Field(False, description="Fyldt med almindelige varer, der kan have gluten.")
    known_orders: list[str] | None = Field(
        None, description="Ordrer der allerede fandtes, da kurven blev fyldt. None: ukendt."
    )
    groceries: dict[str, str] = Field(
        default_factory=dict, description="Daglivarerne, som de var, da kurven blev fyldt."
    )
    wishes: dict[str, str] | None = Field(
        None, description="Valgte varer, da kurven blev fyldt. None: fra før, det blev gemt."
    )
    counts: dict[str, int] = Field(
        default_factory=dict, description="Antal, de selv havde valgt, da kurven blev fyldt."
    )
    checked: list[str] = Field(
        default_factory=list, description="Varer, hvis etiket de havde læst, kun til denne kurv."
    )

    def ours(self) -> dict[str, int]:
        """Everything of the app's that may be in the cart."""
        return {**self.stuck, **{p: n + self.stuck.get(p, 0) for p, n in self.added.items()}}


class CartLine(BaseModel):
    product_id: str
    name: str
    quantity: int
    line_total: Decimal | None = None
    left: int | None = Field(None, description="Så mange kan butikken levere. Tom: dem alle.")


class ForeignLine(BaseModel):
    """Something in the store's cart that is not for the plan it is about to be filled for."""

    product_id: str
    name: str
    quantity: int = Field(description="Så mange af dem er ikke planens.")
    other_week: bool = Field(False, description="Appen lagde den i til en anden madplan.")


class StoreCart(BaseModel):
    """What is in a store's cart right now, also what the household put there itself."""

    store: str
    lines: list[CartLine] = Field(default_factory=list)
    total: Decimal | None = None
    url: str | None = None
    own: list[str] = Field(
        default_factory=list, description="Varer, appen ikke har lagt i og derfor ikke har tjekket."
    )
    other_weeks: list[str] = Field(
        default_factory=list, description="Varer, appen har lagt i til en anden madplan."
    )
    foreign: list[ForeignLine] = Field(
        default_factory=list,
        description="Alt, der ikke er planens. Kun når der spørges med en plan.",
    )
    changing_order: bool = Field(
        False, description="En bestilt ordre er ved at blive ændret, så noget kan være ordrens."
    )


class CartCheck(BaseModel):
    """What really is in the store's cart now, of what the app put there for one plan."""

    store: str
    status: Literal["filled", "partial", "empty", "bought", "unknown"] = Field(
        description="unknown: butikken kunne ikke læses, så vi gætter ikke."
    )
    missing: list[str] = Field(default_factory=list, description="Navne på varer, der er væk.")
    expected: int = 0
    total: Decimal | None = None
    count: int = Field(0, description="Varer i kurven i alt.")
    own: list[str] = Field(default_factory=list, description="Som i StoreCart.")
    short: list[CartLine] = Field(
        default_factory=list, description="Udsolgt i butikkens kurv, eller færre end bestilt."
    )
    prices_changed: bool = Field(
        False, description="En vare er lige meldt udsolgt, så priserne skal hentes igen herfra."
    )
    plan_changed: bool = Field(
        False, description="Ikke betalt, så de dage, der er gået, er taget ud af planen."
    )


def own_products(cart: StoreCart, ours: dict[str, int]) -> list[str]:
    """Names of what the household put in the cart itself. ``ours``: what the app put there. One
    more of a product the app added counts too."""
    return [ln.name or "en vare" for ln in cart.lines if ln.quantity > ours.get(ln.product_id, 0)]


def other_weeks(cart: StoreCart, ours: dict[str, int], this_week: dict[str, int]) -> list[str]:
    """Names of what the app put there for another week. This week's own are replaced when the cart
    is filled again, never doubled."""
    return [
        ln.name or "en vare" for ln in cart.lines
        if min(ln.quantity, ours.get(ln.product_id, 0)) > this_week.get(ln.product_id, 0)
    ]  # fmt: skip


def foreign(cart: StoreCart, ours: dict[str, int], this_week: dict[str, int]) -> list[ForeignLine]:
    """All that is not this week's, as in ``own_products`` and ``other_weeks``."""
    found = []
    for ln in cart.lines:
        theirs = max(0, ln.quantity - this_week.get(ln.product_id, 0))
        if theirs:
            found.append(ForeignLine(
                product_id=ln.product_id, name=ln.name or "en vare", quantity=theirs,
                other_week=ln.quantity <= ours.get(ln.product_id, 0),
            ))  # fmt: skip
    return found


def cost(price: Decimal, offer_text: str | None, quantity: int) -> Decimal:
    """With "3 for 30" when they buy enough. The store's own cart shows the final price."""
    multi = multi_price(offer_text, price)
    sets = quantity // multi.count if multi else 0
    total = (
        price * (quantity - sets * multi.count) + sets * multi.total if multi else price * quantity
    )
    return total.quantize(CENT, ROUND_HALF_UP)


def with_counts(quotes: list[StoreQuote], counts: dict[str, dict[str, int]]) -> list[StoreQuote]:
    """The number of packs they have chosen themselves for the plan's goods, else the app's own.
    ``counts`` is for the line with its amount: more people or another dish, and the app counts again.
    Can be done again and again: the app's number is kept beside theirs."""
    for quote in quotes:
        for ln in quote.lines:
            if ln.grocery:
                continue
            mine = counts.get(ln.item, {}).get(quote.store)
            for p in filter(None, [ln.product, *ln.alternatives]):
                if p.planned:
                    p.quantity, p.line_total, p.planned = (
                        p.planned.quantity,
                        p.planned.line_total,
                        None,
                    )
                if mine and mine != p.quantity and p.price is not None:
                    p.planned = Planned(quantity=p.quantity, line_total=p.line_total)
                    p.quantity, p.line_total = mine, cost(p.price, p.offer_text, mine)
    return quotes


def recount(
    comparison: Comparison, counts: dict[str, dict[str, int]], profile: Profile
) -> Comparison:
    """The saved prices with the numbers they have chosen now. ``profile``: as in ``for_days``."""
    quotes = with_counts([q.model_copy(deep=True) for q in comparison.stores], counts)
    settled = settle(quotes, profile, comparison.plan_id)
    keep = ("lines", "check", "allergies", "ordinary", "organic")
    return settled.model_copy(update={k: getattr(comparison, k) for k in keep})


def sold_out(
    comparison: Comparison, store: str, ids: set[str], profile: Profile
) -> Comparison | None:
    """The prices after the store's own cart said that these are sold out: they are missing now.
    None: nothing changed. ``profile``: as in ``for_days``."""
    quotes = [q.model_copy(deep=True) for q in comparison.stores]
    hit = [
        ln for q in quotes if q.store == store and q.ok
        for ln in q.lines if ln.product and ln.product.id in ids
    ]  # fmt: skip
    if not hit:
        return None
    for ln in hit:
        ln.status, ln.note, ln.product = "mangler", f"{ln.product.name} er udsolgt", None
        ln.favourite = ln.picked = False
        ln.alternatives = [a for a in ln.alternatives if a.id not in ids]
    settled = settle(quotes, profile, comparison.plan_id)
    keep = ("lines", "check", "allergies", "ordinary", "organic")
    return settled.model_copy(update={k: getattr(comparison, k) for k in keep})


def check_cart(order: CartOrder, cart: StoreCart, comparison: Comparison | None) -> CartCheck:
    """Compare the cart with what we put in it. Only products that are gone count as missing:
    a store may lower a quantity, and so may the household."""
    here = {ln.product_id for ln in cart.lines}
    gone = [pid for pid, n in order.added.items() if not n or pid not in here]
    names: dict[str, str] = {}
    quote = (
        next((q for q in comparison.stores if q.store == order.store), None) if comparison else None
    )
    for ln in quote.lines if quote else []:
        for p in [ln.product, *ln.alternatives]:
            if p:
                names.setdefault(p.id, p.name)
    status = (
        "empty" if not here or len(gone) == len(order.added) else "partial" if gone else "filled"
    )
    return CartCheck(
        store=order.store, status=status, expected=len(order.added), total=cart.total,
        count=sum(max(1, ln.quantity) for ln in cart.lines), own=cart.own,
        short=[ln for ln in cart.lines if ln.left is not None],
        missing=[names.get(pid, "en vare") for pid in gone] if status == "partial" else [],
    )  # fmt: skip


async def read_cart(gw: st.StoreGateway, store: str, stock: bool = False) -> StoreCart:
    """``stock``: also ask what is sold out. The store takes such products and only marks them."""
    raw = await st.get_cart(gw, store)
    if not isinstance(raw.get("lines"), list):  # never take a strange answer for an empty cart
        raise st.StoreError("Butikkens kurv kunne ikke læses.")
    lines = [
        CartLine(product_id=str(x["product_id"]), name=str(x.get("name") or ""),
                 quantity=int(x.get("quantity") or 0), line_total=_dec(x.get("line_total")))
        for x in raw["lines"] if x.get("product_id") is not None
    ]  # fmt: skip
    short = await st.cart_short(gw, store) if stock and lines else {}
    for ln in lines:
        if short.get(ln.product_id, ln.quantity) < ln.quantity:
            ln.left = short[ln.product_id]
    return StoreCart(store=store, lines=[ln for ln in lines if ln.quantity > 0],
                     total=_dec(raw.get("total")), url=raw.get("url"))  # fmt: skip


async def empty_cart(gw: st.StoreGateway, store: str) -> StoreCart:
    """Take everything out of the store's cart, and return the cart as it is afterwards. Never
    touches an order that is already placed."""
    ids = list(dict.fromkeys(ln.product_id for ln in (await read_cart(gw, store)).lines))
    if ids and await st.clear_cart(gw, store):
        ids = [ln.product_id for ln in (await read_cart(gw, store)).lines]  # recipes may stay
    for start in range(0, len(ids), MAX_LINES):
        await st.set_cart_quantities(gw, store, dict.fromkeys(ids[start : start + MAX_LINES], 0))
    return await read_cart(gw, store)  # read again: the store may have kept something


def _quantities(cart: dict[str, Any]) -> dict[str, int]:
    here: dict[str, int] = {}
    for x in cart.get("lines") or []:
        pid = str(x.get("product_id"))
        here[pid] = here.get(pid, 0) + int(x.get("quantity") or 0)
    return here


async def _set_all(
    gw: st.StoreGateway,
    store: str,
    quantities: dict[str, int],
    lowered: set[str] | frozenset[str] = frozenset(),
) -> tuple[dict[str, Any], set[str]]:
    """Set all quantities, at most MAX_LINES at a time. Returns the cart afterwards and the ids the
    store refused. If a part fails, what came in anyway is found in the cart and the rest counts as
    refused, so we still remember what we added and never add it twice. ``lowered``: some of these
    should go, so one that is still there in a larger number was refused too."""
    cart: dict[str, Any] = {}
    refused: set[str] = set()
    order = sorted(quantities, key=lambda pid: quantities[pid] > 0)  # first what must go
    for start in range(0, len(order), MAX_LINES):
        part = order[start : start + MAX_LINES]
        try:
            result = await st.set_cart_quantities(gw, store, {p: quantities[p] for p in part})
        except st.StoreError:
            # The answer may be lost after the store took some of it. Look, or those would be taken
            # for the household's own next time, and bought twice.
            try:
                now = await read_cart(gw, store)
            except st.StoreError:
                now = None
            here = {ln.product_id: ln.quantity for ln in now.lines} if now else {}
            came = {p for p in part if now and here.get(p, 0) == quantities[p]}
            if start == 0 and not any(quantities[p] for p in came):
                raise
            refused.update(p for p in order[start:] if p not in came)
            if now:
                cart = {"url": now.url or cart.get("url"), "total": now.total,
                        "lines": [ln.model_dump() for ln in now.lines]}  # fmt: skip
            break
        cart = result.get("cart") or {}
        refused.update(
            str(r.get("product_id")) for r in result.get("results", []) if not r.get("ok", True)
        )
    if isinstance(cart.get("lines"), list):  # a store may say yes and not do it
        here = _quantities(cart)
        refused.update(pid for pid, qty in quantities.items() if (qty > 0) != (pid in here))
        refused.update(pid for pid in lowered if here.get(pid, 0) > quantities.get(pid, 0))
    return cart, refused


def goes_in(
    quote: StoreQuote,
    profile: Profile,
    include_checked: list[str] | None = None,
    swaps: dict[str, str] | None = None,
) -> tuple[dict[str, int], dict[str, str], list[str]]:
    """What may be put in the cart: ({id: number}, {id: name}, the lines left out). The last look at
    gluten, allergies and what they never buy."""
    include = set(include_checked or [])
    approvals, blocked = profile.approvals(), set(profile.blocked_products)
    omit = profile.omitted()
    swaps = swaps or {}
    wanted: dict[str, int] = {}
    names: dict[str, str] = {}
    skipped: list[str] = []
    for ln in quote.lines:
        product = ln.product
        if ln.item in swaps:
            product = next(
                (a for a in [ln.product, *ln.alternatives] if a and a.id == swaps[ln.item]), None
            )
        key = product_key(quote.store, product.id) if product else ""
        chosen_by_us = ln.item in swaps and product is not None
        if product is None or (ln.status in ("mangler", "ikke_glutenfri") and not chosen_by_us):
            skipped.append(ln.item)
            continue
        # A comparison saved before products had their own check: the line's status counts.
        safe = product.check == GlutenStatus.SAFE if product.check else ln.status == "ok"
        approved = key in approvals and approval_holds(
            product.check, product.names, approvals[key], product.list_mark
        )
        gluten = product.names and product.check == GlutenStatus.CONTAINS
        checked = approved or (product.id in include and not gluten)
        # Theirs in spite of the warning: that very product, for this time.
        anyway = ln.anyway and ln.item not in swaps
        label_read = (
            anyway or product.id in include or set(product.allergens) <= profile.checked_for(key)
        )
        # Beer they picked themselves, knowing it has gluten: that very product, never a swap.
        wished = anyway or (ln.with_gluten and bool(ln.grocery) and ln.item not in swaps)
        if key in blocked or not (safe or checked or wished) or not label_read:
            skipped.append(ln.item)
            continue
        if found_in(f"{item_name(ln.item)} {product.name}", omit):  # the last stop: never bought
            skipped.append(ln.item)
            continue
        wanted[product.id] = wanted.get(product.id, 0) + product.quantity
        names[product.id] = product.name
    return wanted, names, skipped


def checks_changed(order: CartOrder, comparison: Comparison | None, profile: Profile) -> bool:
    """Is there something they have approved since the cart was filled, or something in it that they
    have turned down, or that lost its approval?"""
    quote = (
        next((q for q in comparison.stores if q.store == order.store), None) if comparison else None
    )
    if quote is None or not quote.ok:
        return False
    wanted, _, left_out = goes_in(quote, profile, order.checked)
    out, before, approved = set(left_out), set(order.skipped), profile.approvals()
    # What could not be taken out the last time was told then: filling again would not help.
    here = {pid for pid, n in order.added.items() if n}
    for ln in quote.lines:
        if ln.withdrawn and ln.withdrawn.id in here:
            return True
        if ln.product is None or ln.status == "mangler":  # sold out has its own words
            continue
        if ln.item in out:
            if ln.product.id in here and ln.product.id not in wanted:
                return True
        elif ln.item in before and product_key(order.store, ln.product.id) in approved:
            return True
    return any(product_key(order.store, pid) in profile.blocked_products for pid in here)


async def fill_cart(
    gw: st.StoreGateway,
    comparison: Comparison,
    store: str,
    profile: Profile,
    *,
    include_checked: list[str] | None = None,
    swaps: dict[str, str] | None = None,
    previous: dict[str, int] | None = None,
    remove: dict[str, int] | None = None,
) -> CheckoutResult:
    """Put the chosen products in the store's cart. Never orders or pays: handle-mcp cannot.

    ``include_checked``: ids of products marked "tjek" whose label the household has checked.
    Products it has approved before are always included. Both count for that exact product only:
    another brand on the same line must be checked itself.
    ``swaps``: {item: product_id} to use one of the alternatives instead.
    Products already in the cart keep their quantity; ours are added on top.
    ``previous``: what we added earlier this week. It is taken out first, so filling again (from
    any phone, or after a new plan for the same week) gives the cart this plan, not twice.
    ``remove``: {id: how many} of what is not ours, that the household chose to have taken out.
    Never more than that, also when they have put in more since.
    """
    quote = next((q for q in comparison.stores if q.store == store and q.ok), None)
    if quote is None:
        raise ValueError(f"{store} er ikke med i sammenligningen.")
    if comparison.ordinary != profile.ordinary:
        raise ValueError("Jeres valg om gluten er ændret. Hent priserne igen først.")
    if comparison.allergies != profile.allergies():  # the products were not checked for these
        raise ValueError("Jeres allergier er ændret. Hent priserne igen først.")
    wanted, names, skipped = goes_in(quote, profile, include_checked, swaps)
    if not wanted:
        raise ValueError("Ingen varer at lægge i kurven.")
    # Never without knowing what is there: their own products must stay as they are.
    cart = await read_cart(gw, store)
    current = {ln.product_id: ln.quantity for ln in cart.lines}
    before = current
    for ln in cart.lines:
        names.setdefault(ln.product_id, ln.name or "en vare")
    previous = previous or {}
    base = {pid: max(0, current.get(pid, 0) - previous.get(pid, 0)) for pid in current}
    for pid, qty in (remove or {}).items():
        if pid in base:
            gone = min(base[pid], max(0, qty))
            base[pid] -= gone
            before = {**before, pid: before[pid] - gone}
    absolute = {pid: base.get(pid, 0) + qty for pid, qty in wanted.items()}
    for pid in [*previous, *(remove or {})]:  # not in this plan: take them out
        if pid not in absolute and pid in current:
            absolute[pid] = base[pid]
    old = set(absolute) - set(wanted)
    after, refused = await _set_all(gw, store, absolute, old)
    if again := {pid: absolute[pid] for pid in absolute if pid in refused and pid not in wanted}:
        try:  # what should be gone must not be paid for, so try once more
            after, still = await _set_all(gw, store, again, old & set(again))
            refused = {pid for pid in refused if pid not in again} | still
        except st.StoreError:
            pass
    failed = [pid for pid in wanted if pid in refused]
    kept = [pid for pid in absolute if pid in refused and pid not in wanted]
    here = _quantities(after)

    def came(pid: str) -> int:
        """The store may take fewer than asked. Those are ours too, or they would never go again."""
        return min(wanted[pid], max(0, here.get(pid, 0) - base.get(pid, 0)))

    def still_ours(pid: str) -> int:
        """Never more than what is there besides their own, or theirs would go with it later."""
        return min(previous.get(pid, 0), max(0, here.get(pid, 0) - base.get(pid, 0)))

    message = "Kurven er klar. Åbn linket, vælg leveringstid og betal."
    if failed:
        message += f" {len(failed)} vare(r) kunne ikke lægges i kurven: se butikken."
    if kept:
        message += f" {len(kept)} vare(r) fra sidst kunne ikke fjernes: se butikken."
    if skipped:
        message += f" Ikke lagt i kurven: {', '.join(skipped)}."
    return CheckoutResult(
        store=store, url=after.get("url"), skipped=skipped,
        added={pid: came(pid) if pid in failed else qty for pid, qty in wanted.items()},
        stuck={pid: n for pid in kept if (n := still_ours(pid))},
        failed=[names[pid] for pid in failed], kept=[names[pid] for pid in kept],
        withdrawn=[ln.withdrawn.name for ln in quote.lines if ln.withdrawn and ln.item in skipped],
        cart_total=_dec(after.get("total")), message=message, before=before,
    )  # fmt: skip
