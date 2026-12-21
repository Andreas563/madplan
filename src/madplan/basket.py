"""Compare the shopping list across stores and fill the cart in the one store we pick.

We shop in one store only. For each store we show the total with fees, what is missing or
sold out, and which products need a label check. A product that is not in stock is not
offered by handle-mcp at all, so it shows up as missing.

Gluten: for every line we pick the first candidate that is safe (or approved by the
household). A line where only uncertain products fit is marked "tjek" and is not put in the
cart unless the household says yes. A line where every candidate has gluten is "ikke glutenfri".
"""

from __future__ import annotations

import statistics
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from . import stores as st
from .gluten import GlutenStatus, GlutenVerdict, classify, product_key
from .profile import Profile
from .shopping import ShoppingList
from .units import packs_needed, parse_size

LineStatus = Literal["ok", "tjek", "ikke_glutenfri", "mangler"]
CENT = Decimal("0.01")


class ChosenProduct(BaseModel):
    id: str
    name: str
    size: str | None = None
    price: Decimal | None = None
    quantity: int
    line_total: Decimal
    offer_text: str | None = None


class LineChoice(BaseModel):
    item: str
    status: LineStatus
    product: ChosenProduct | None = None
    gluten: GlutenVerdict | None = None
    alternatives: list[ChosenProduct] = Field(
        default_factory=list, description="Andre glutenfri eller usikre varer der passer."
    )
    note: str | None = None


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


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except ArithmeticError:
        return None


def _product(c: dict[str, Any], quantity: int | None = None) -> ChosenProduct:
    q = int(c.get("quantity") or 1)
    total = _dec(c.get("line_total")) or (_dec(c.get("price")) or Decimal(0)) * q
    if quantity is not None and quantity != q and q > 0:
        total = (total * quantity / q).quantize(CENT, ROUND_HALF_UP)
        q = quantity
    return ChosenProduct(
        id=str(c.get("id")), name=c.get("name", ""), size=c.get("size"),
        price=_dec(c.get("price")), quantity=q, line_total=total, offer_text=c.get("offer_text"),
    )  # fmt: skip


def _needed(item: str) -> tuple[float, str] | None:
    """The amount on our own list line, e.g. 'kartofler 2000 g' -> (2000, 'g')."""
    parts = item.rsplit(" ", 2)
    if len(parts) == 3 and parts[2] in ("g", "ml", "stk"):
        try:
            return float(parts[1]), parts[2]
        except ValueError:
            return None
    return None


def _fit_packs(item: str, c: dict[str, Any], tolerance: float) -> tuple[int | None, str | None]:
    """Fewer packs when the last one would only cover a small rest (pack_tolerance)."""
    need = _needed(item)
    size = parse_size(c.get("size"), need[1] if need else None)
    q = int(c.get("quantity") or 1)
    if not need or not size or need[1] != size[1] or q <= 1:
        return None, None
    fitted = packs_needed(need[0], size[0], tolerance)
    if fitted < q:
        return fitted, f"{fitted} pakke(r) i stedet for {q}: resten er så lille, at I klarer jer."
    return None, None


def _choose(line: dict[str, Any], store: str, profile: Profile) -> LineChoice:
    item = line.get("item", "")
    approved, blocked = profile.approved_keys(), set(profile.blocked_products)
    candidates = list(line.get("candidates") or [])
    if not candidates and line.get("product"):
        candidates = [{**line["product"], "quantity": line.get("quantity"),
                       "line_total": line.get("line_total")}]  # fmt: skip
    rated: list[tuple[dict[str, Any], GlutenVerdict]] = []
    for c in candidates:
        key = product_key(store, str(c.get("id")))
        if key in blocked or c.get("available") is False:
            continue
        verdict = (
            GlutenVerdict(status=GlutenStatus.SAFE, reason="Godkendt af jer efter tjek af etiket.")
            if key in approved
            else classify(c.get("name", ""), c.get("category"), c.get("size"))
        )
        rated.append((c, verdict))
    if not rated:
        return LineChoice(item=item, status="mangler", note="Ikke på lager eller ikke fundet.")
    safe = [(c, v) for c, v in rated if v.status == GlutenStatus.SAFE]
    unsure = [(c, v) for c, v in rated if v.status == GlutenStatus.UNCERTAIN]
    if profile.rules.offers_only:  # among equally safe products, prefer one on offer
        safe.sort(key=lambda cv: 0 if cv[0].get("offer_text") else 1)
    pick, status = (safe[0], "ok") if safe else ((unsure[0], "tjek") if unsure else (None, None))
    if pick is None:
        return LineChoice(
            item=item, status="ikke_glutenfri", gluten=rated[0][1],
            note="Alle varer butikken foreslår indeholder gluten. Søg efter en glutenfri variant.",
        )  # fmt: skip
    chosen, verdict = pick
    fitted, fit_note = _fit_packs(item, chosen, profile.rules.pack_tolerance)
    notes = [n for n in (fit_note, line.get("note") if not line.get("sure", True) else None) if n]
    if line.get("guess"):
        status = "tjek"
        notes.append("Butikken gættede på varen. Tjek at den passer.")
    alternatives = [_product(c) for c, _ in [*safe, *unsure] if c is not chosen][:3]
    return LineChoice(
        item=item, status=status, product=_product(chosen, fitted), gluten=verdict,
        alternatives=alternatives, note=" ".join(notes) or None,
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
        counted = [ln for ln in lines if ln.status in ("ok", "tjek") and ln.product]
        products_total = sum((ln.product.line_total for ln in counted), Decimal(0))
        fees = {k: _dec(v) or Decimal(0) for k, v in (q.get("fees") or {}).items()}
        minimum = _dec(q.get("minimum_order"))
        quotes.append(StoreQuote(
            store=store, lines=lines, products_total=products_total, fees=fees,
            total=products_total + sum(fees.values(), Decimal(0)), minimum_order=minimum,
            minimum_met=None if minimum is None else products_total >= minimum,
            missing=[ln.item for ln in lines if ln.status == "mangler"],
            needs_check=[ln.item for ln in lines if ln.status == "tjek"],
            not_gluten_free=[ln.item for ln in lines if ln.status == "ikke_glutenfri"],
            on_offer=sum(1 for ln in counted if ln.product.offer_text),
            delivery_mode=q.get("delivery_mode"), pickup_store=q.get("pickup_store"),
            unknown_fee=q.get("unknown_fee"), notes=list(q.get("notes") or []),
        ))  # fmt: skip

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


def _recommend(quotes: list[StoreQuote], profile: Profile, plan_id: str | None) -> Comparison:
    budget = profile.rules.budget_per_week
    usable = [q for q in quotes if q.ok and q.lines]
    if not usable:
        errors = "; ".join(f"{q.store}: {q.error}" for q in quotes if q.error)
        return Comparison(plan_id=plan_id, stores=quotes, recommended=None, budget_per_week=budget,
                          summary=f"Ingen butik kunne prise listen. {errors}".strip())  # fmt: skip

    def rank(q: StoreQuote) -> tuple[int, Decimal]:
        problems = len(q.missing) + len(q.not_gluten_free) + (q.minimum_met is False)
        return (problems, q.estimated_total)

    usable.sort(key=lambda q: q.estimated_total)
    best = min(usable, key=rank)
    home = next((q for q in usable if q.store == profile.home_store), None)
    if (
        home
        and home is not best
        and rank(home)[0] <= rank(best)[0]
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
        parts.append(f"Tjek etiketten for gluten: {', '.join(best.needs_check)}.")
    if best.minimum_met is False:
        parts.append(f"Under minimumskøb på {best.minimum_order} kr.")
    within = best.total <= budget
    parts.append(
        f"Inden for budgettet på {budget} kr." if within else f"Over budgettet på {budget} kr."
    )
    return Comparison(
        plan_id=plan_id, stores=quotes, recommended=best.store, summary=" ".join(parts),
        budget_per_week=budget, within_budget=within,
    )  # fmt: skip


async def compare(gw: st.StoreGateway, shopping: ShoppingList, profile: Profile) -> Comparison:
    raw = await st.compare_basket(gw, shopping.lines, list(profile.stores))
    return analyse(raw, profile, shopping.plan_id)


class CheckoutResult(BaseModel):
    store: str
    url: str | None
    added: dict[str, int]
    skipped: list[str]
    cart_total: Decimal | None = None
    message: str


async def fill_cart(
    gw: st.StoreGateway,
    comparison: Comparison,
    store: str,
    profile: Profile,
    *,
    include_checked: list[str] | None = None,
    swaps: dict[str, str] | None = None,
) -> CheckoutResult:
    """Put the chosen products in the store's cart. Never orders or pays: handle-mcp cannot.

    ``include_checked``: items marked "tjek" whose label the household has checked.
    ``swaps``: {item: product_id} to use one of the alternatives instead.
    Products already in the cart keep their quantity; ours are added on top.
    """
    quote = next((q for q in comparison.stores if q.store == store and q.ok), None)
    if quote is None:
        raise ValueError(f"{store} er ikke med i sammenligningen.")
    include = set(include_checked or [])
    swaps = swaps or {}
    wanted: dict[str, int] = {}
    skipped: list[str] = []
    for ln in quote.lines:
        product = ln.product
        if ln.item in swaps:
            product = next(
                (a for a in [ln.product, *ln.alternatives] if a and a.id == swaps[ln.item]), None
            )
        if product is None or ln.status in ("mangler", "ikke_glutenfri"):
            skipped.append(ln.item)
            continue
        if ln.status == "tjek" and ln.item not in include:
            skipped.append(ln.item)
            continue
        wanted[product.id] = wanted.get(product.id, 0) + product.quantity
    if not wanted:
        raise ValueError("Ingen varer at lægge i kurven.")
    current: dict[str, int] = {}
    try:
        cart = await st.get_cart(gw, store)
        current = {
            str(x.get("product_id")): int(x.get("quantity", 0)) for x in cart.get("lines", [])
        }
    except st.StoreError:
        pass
    absolute = {pid: current.get(pid, 0) + qty for pid, qty in wanted.items()}
    result = await st.set_cart_quantities(gw, store, absolute)
    cart = result.get("cart") or {}
    failed = [r.get("product_id") for r in result.get("results", []) if not r.get("ok", True)]
    message = "Kurven er klar. Åbn linket, vælg leveringstid og betal."
    if failed:
        message += f" {len(failed)} vare(r) kunne ikke lægges i kurven: se butikken."
    if skipped:
        message += f" Ikke lagt i kurven: {', '.join(skipped)}."
    return CheckoutResult(
        store=store, url=cart.get("url"), added=wanted, skipped=skipped,
        cart_total=_dec(cart.get("total")), message=message,
    )  # fmt: skip
