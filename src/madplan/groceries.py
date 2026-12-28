"""Everyday goods the household buys beside the meal plan: milk, coffee, toilet paper ...

They belong to a week, like the store's cart, so a new plan for the same week keeps them. What is
added while no week is open for shopping waits for the next plan. Everything ever added is
remembered, so it can be bought again with one tap or put on the list every week.

Each good is found in every store, so the stores can be compared. The household can choose the
exact product in a store (a "pin"); elsewhere we choose. Food passes the same gluten check as the
plan's food, on the exact product. Only what is surely not food is let off (see ``not_food``).
"""

from __future__ import annotations

import asyncio
import itertools
import re
import secrets
import statistics
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator

from . import allergy, drink_words, favourites
from . import stores as st
from .basket import (
    ChosenProduct,
    Comparison,
    LineChoice,
    cost,
    evidence,
    find_favourite,
    refused,
    settle,
    with_what,
    withdrawn,
)
from .brands import maker
from .declarations import DeclarationSource, add_to
from .gluten import GlutenStatus, GlutenVerdict, classify_product, product_key
from .matching import divided, not_a_bag, other_searches, right_aisle, same_grocery, special
from .offers_tab import allergy_text, kind_of, normal_of, short_title
from .omit import found_in
from .profile import Pin, Profile, StoreName
from .stock import FRESH

MAX_ITEMS = 100
MAX_REGULARS = 60
MAX_QUANTITY = 20
MAX_REMOVED = 10  # that can be put back
MAX_BOUGHT = 12  # purchases to remember of each good
SOON = 3  # days before it runs out that we say so
REST = 7  # days without a reminder after "Ikke nu"
SEARCH_LIMIT = 25  # handle-mcp's most
SEARCH_READ = 8  # ingredient lists to read in each store for one search
LOOK_UPS = 4  # how many times the choice may move because of an ingredient list


class Good(BaseModel):
    id: str = Field(default_factory=lambda: secrets.token_hex(4))
    name: str = Field(min_length=1, max_length=60)
    query: str = Field(min_length=1, max_length=60, description="Det, vi søger efter.")
    quantity: int = Field(1, ge=1, le=MAX_QUANTITY, description="Pakker.")
    pins: dict[StoreName, Pin] = Field(default_factory=dict)
    drink: drink_words.Look | None = Field(None, description="Slags drikkevare. Kun til ikonet.")

    @field_validator("name", "query", mode="before")
    @classmethod
    def _one_line(cls, value: Any) -> Any:
        return " ".join(value.split()) if isinstance(value, str) else value


class Grocery(Good):
    double_ok: bool = Field(False, description="De ved, at madplanen også køber den.")
    with_gluten: bool = Field(
        False, description="Øl med gluten, som de selv har valgt. Kun netop den vare."
    )


class Bought(BaseModel):
    plan: str
    on: date
    quantity: int


class Regular(Good):
    """Something they have bought before."""

    weekly: bool = Field(False, description="Kommer på listen i hver ny madplan.")
    used: int = 0
    bought: list[Bought] = Field(
        default_factory=list, description="Bekræftede køb, ældste først. Ikke det i kurven."
    )
    rest_until: date | None = Field(None, description="Ikke nu: mind først om den igen her.")


class Removed(BaseModel):
    """Taken off a list, and where it was."""

    week: str | None
    at: int
    item: Grocery


class GroceryBook(BaseModel):
    weeks: dict[str, list[Grocery]] = Field(default_factory=dict)
    waiting: list[Grocery] = Field(default_factory=list, description="Til næste madplan.")
    regulars: list[Regular] = Field(default_factory=list)
    removed: list[Removed] = Field(default_factory=list, description="Til knappen Fortryd.")
    forgotten: list[Regular] = Field(default_factory=list, description="Til knappen Fortryd.")

    def take_off(self, week: str | None, item: Grocery) -> None:
        goods = self.items(week)
        self.removed.append(Removed(week=week, at=goods.index(item), item=item))
        self.removed = self.removed[-MAX_REMOVED:]
        goods.remove(item)

    def take_all_off(self, week: str | None) -> list[str]:
        """Empty the week's list. Returns the ids in the list's order: put back from the first,
        they stand as before."""
        gone = [*self.items(week)]
        self.removed += [Removed(week=week, at=n, item=g) for n, g in enumerate(gone)]
        self.removed = self.removed[-max(MAX_REMOVED, len(gone)) :]
        self.items(week).clear()
        return [g.id for g in gone]

    def put_back(self, week: str | None, grocery_id: str) -> bool:
        """Undo ``take_off``, at the same place and with the same product. If the good was added
        again meanwhile, that one stays as it is."""
        old = next((r for r in self.removed if r.week == week and r.item.id == grocery_id), None)
        if old is None:
            return False
        self.removed.remove(old)
        goods = self.items(week)
        if len(goods) < MAX_ITEMS and not any(
            g.name.casefold() == old.item.name.casefold() for g in goods
        ):
            goods.insert(old.at, old.item)
        return True

    def forget(self, regular_id: str) -> None:
        gone = [r for r in self.regulars if r.id == regular_id]
        self.regulars = [r for r in self.regulars if r.id != regular_id]
        self.forgotten = [*self.forgotten, *gone][-MAX_REMOVED:]

    def remember(self, regular_id: str) -> bool:
        """Undo ``forget``."""
        old = next((r for r in self.forgotten if r.id == regular_id), None)
        if old is None:
            return False
        self.forgotten.remove(old)
        if self.regular(old.name) is None:
            self.regulars.append(old)
            self.regulars.sort(key=lambda r: (not r.weekly, -r.used))
        return True

    def items(self, week: str | None) -> list[Grocery]:
        return self.waiting if week is None else self.weeks.setdefault(week, [])

    def regular(self, name: str) -> Regular | None:
        return next((r for r in self.regulars if r.name.casefold() == name.casefold()), None)

    def free_name(self, week: str | None, name: str, store: str, product_id: str) -> str:
        """The name, or "name 2" when the list has it for another product in the store."""
        taken = {
            g.name.casefold() for g in self.items(week)
            if (pin := g.pins.get(store)) is None or pin.id != product_id
        }  # fmt: skip
        free = (name[:60] if n == 1 else f"{name[:56]} {n}" for n in itertools.count(1))
        return next(n for n in free if n.casefold() not in taken)

    def add(self, week: str | None, new: Grocery) -> Grocery:
        """Put it on the week's list. The same good again only raises the quantity."""
        item = _put(self.items(week), new)
        if new.with_gluten:  # never remembered, so the app never suggests it
            return item
        known = self.regular(item.name)
        if known is None:
            known = Regular(name=item.name, query=item.query)
            self.regulars.append(known)
        known.used += 1
        known.quantity = new.quantity
        known.pins.update({s: p for s, p in new.pins.items() if not p.anyway})
        known.drink = new.drink or known.drink
        self.regulars.sort(key=lambda r: (not r.weekly, -r.used))
        while len(self.regulars) > MAX_REGULARS:  # forget the least used, never the new one
            drop = next(
                (r for r in reversed(self.regulars) if not r.weekly and r is not known), None
            )
            if drop is None:
                break
            self.regulars.remove(drop)
        return item

    def note_bought(self, week: str, plan: str, on: date, left_out: set[str]) -> None:
        """The week's shopping is paid for. ``left_out``: ids that never came in the cart."""
        self.forget_bought(plan)
        for item in self.weeks.get(week, []):
            known = self.regular(item.name)
            if known and item.id not in left_out:
                known.bought.append(Bought(plan=plan, on=on, quantity=item.quantity))
                known.bought = sorted(known.bought, key=lambda b: b.on)[-MAX_BOUGHT:]
                known.rest_until = None

    def forget_bought(self, plan: str) -> None:
        for known in self.regulars:
            known.bought = [b for b in known.bought if b.plan != plan]

    def begin(self, week: str, days: int, bought: bool) -> None:
        """A plan was made for the week. The weekly goods come on the first time only, so one
        they took off stays off. After the week is bought, a new plan starts with an empty list."""
        new = week not in self.weeks
        if new:
            times = max(1, round(days / 7))
            self.weeks[week] = [_fresh(r, times) for r in self.regulars if r.weekly]
        elif bought:
            self.weeks[week] = []
        weekly = {g.name.casefold(): g for g in self.weeks[week]} if new else {}
        for item in self.waiting:
            if coming := weekly.get(item.name.casefold()):  # asked for, but it comes anyway
                coming.quantity = max(coming.quantity, item.quantity)
                coming.pins.update(item.pins)
            else:
                _put(self.weeks[week], item)
        self.waiting = []
        oldest = (date.fromisoformat(week) - timedelta(days=90)).isoformat()
        self.weeks = {w: goods for w, goods in self.weeks.items() if w >= oldest}


class Due(BaseModel):
    """Something it is about time to buy again."""

    id: str = Field(description="Id på varen under Køb igen.")
    name: str
    quantity: int
    days_since: int
    lasts_days: int = Field(description="Så længe plejer det, de sidst købte, at holde.")


def due(regular: Regular, today: date) -> Due | None:
    """Whether it is about time again, from how fast they used it before. One purchase says
    nothing about that, so there must be two. Bought every week already, or put off: no."""
    if regular.weekly or (regular.rest_until and today < regular.rest_until):
        return None
    days: dict[date, int] = {}
    for b in regular.bought:
        days[b.on] = days.get(b.on, 0) + b.quantity
    dates = sorted(days)
    if len(dates) < 2:
        return None
    each = [(b - a).days / days[a] for a, b in itertools.pairwise(dates)]
    lasts = max(1, round(statistics.median(each) * days[dates[-1]]))
    since = (today - dates[-1]).days
    # Long overdue: they have stopped buying it, or buy it elsewhere.
    if not lasts - SOON <= since <= lasts * 3 + REST or since < 1:
        return None
    return Due(id=regular.id, name=regular.name, quantity=regular.quantity, days_since=since,
               lasts_days=lasts)  # fmt: skip


def reminders(
    book: GroceryBook, items: list[Grocery], plan_items: list[Any], today: date
) -> list[Due]:
    """What it is about time to buy, that neither the list nor the plan has. Most overdue first."""
    on_list = {i.name.casefold() for i in items}
    found = [
        d for r in book.regulars
        if r.name.casefold() not in on_list and (d := due(r, today)) and not in_the_plan(r, plan_items)
    ]  # fmt: skip
    return sorted(found, key=lambda d: d.lasts_days - d.days_since)


def _fresh(regular: Regular, times: int = 1) -> Grocery:
    return Grocery(
        name=regular.name, query=regular.query, pins=dict(regular.pins), drink=regular.drink,
        quantity=min(MAX_QUANTITY, regular.quantity * times),
    )  # fmt: skip


def _put(goods: list[Grocery], new: Grocery) -> Grocery:
    old = next(
        (g for g in goods
         if g.name.casefold() == new.name.casefold() and g.with_gluten == new.with_gluten), None
    )  # fmt: skip
    if old is None:
        goods.append(new)
        return new
    old.quantity = min(MAX_QUANTITY, old.quantity + new.quantity)
    old.pins.update(new.pins)
    old.drink = new.drink or old.drink
    return old


# What is food ------------------------------------------------------------------------------

_HOME_AISLE = re.compile(
    r"husholdning|personlig pleje|^pleje|rengøring|dyremad|kæledyr|"
    r"> babypleje|> bleer & tilbehør",
    re.IGNORECASE,
)
_HOME_WORD = re.compile(
    r"\bble(?:er)?\b|zinkcreme|zinksalve|\bhuggies\b|\bdrynites\b|flaskesut|vaskeklud|"
    r"\w+bleer\b|vådserviet|\bservietter\b|vatpind|vatrondel|tampon|hygiejnebind|"
    r"trusseindlæg|batteri(?:er)?\b|stearinlys|fyrfadslys|lyspære|tændstik|kattegrus|kattemad|"
    r"kattefoder|hundemad|hundefoder|barberskum|barberblad|tandbørste|karklud|kaffefilt|"
    r"tandtråd|mundskyl|bodylotion|håndcreme|solcreme|\bplast(?:er|re)\b",
    re.IGNORECASE,
)
# Sold in the same aisles, but swallowed: pills and bars can hold gluten.
_SWALLOWED = re.compile(
    r"vitamin|kosttilskud|tilskud|mineral|protein|\bbar(?:er)?\b|shake|pastil|bolsje|tyggegummi|"
    r"kapsler|\bpiller|omega|fiskeolie|\bte\b|\bdrik|smoothie|grød|snack|mælkesyre|sødetablet|"
    r"sødemiddel|elektrolyt|brusetablet|kiks|mos\b|modermælk|"
    r"eddike|natron|citronsyre|chokolade|slik|olivenolie|madolie",
    re.IGNORECASE,
)


def not_food(name: str, category: str | None = None) -> bool:
    """Surely not something to eat, so it needs no gluten check. In doubt it counts as food."""
    if _SWALLOWED.search(name) and not re.search(r"opvask|vaske?kaps", name, re.IGNORECASE):
        return False
    return bool(
        kind_of(name)
        or _HOME_WORD.search(name)
        # "Sutter mix" on the shelf with sweets is wine gums
        or (re.search(r"\bsut(?:ter)?\b", name.lower()) and "baby" in (category or "").lower())
        or (category and _HOME_AISLE.search(category))
    )


def rate(store: str, product: dict[str, Any], profile: Profile) -> GlutenVerdict | None:
    """The gluten verdict on one product, or None when it is not food."""
    if not_food(product.get("name") or "", product.get("category")):
        return None
    return allergy.rate(store, product, profile)


def rate_name(name: str, profile: Profile) -> GlutenVerdict | None:
    return None if not_food(name) else allergy.name_verdict(name, profile)


def store_query(query: str, profile: Profile) -> str:
    """Bread, pasta and the like are searched for as gluten-free."""
    verdict = rate_name(query, profile)
    return f"glutenfri {query}" if verdict and verdict.status == GlutenStatus.CONTAINS else query


# Finding and pricing -----------------------------------------------------------------------


def _product(store: str, c: dict[str, Any], quantity: int, profile: Profile) -> ChosenProduct:
    name, price = c.get("name") or "", Decimal(str(c.get("price") or 0))
    home = not_food(name, c.get("category"))
    return ChosenProduct(
        id=str(c.get("id")), name=name, size=c.get("size"), price=price, quantity=quantity,
        line_total=cost(price, c.get("offer_text"), quantity), offer_text=c.get("offer_text"),
        normal_price=normal_of(c), brand=maker(store, c.get("brand"), c.get("size")),
        **({} if home else evidence(c, store, profile)),
        allergy=allergy_text(store, name, c.get("brand"), c.get("size")) if home else None,
    )  # fmt: skip


def _key(item: Good, store: str, profile: Profile) -> str:
    pin = item.pins.get(store)
    wish = favourites.key_for(item.query, profile)
    return (
        f"{item.query}|{pin.id if pin else ''}{'!' if pin and pin.anyway else ''}"
        + (f"|{wish}" if wish else "")
        + ("|almindelig" if profile.ordinary else "")
        + ("|med gluten" if item.with_gluten else "")
    )


def _line_key(item: Good, store: str, profile: Profile) -> str:
    """Change the number when the choice gets better, so saved lines are chosen again."""
    omit = ",".join(profile.omitted())
    return f"10|{_key(item, store, profile)}" + (f"|uden {omit}" if omit else "")


def _details(c: dict[str, Any]) -> str:
    return f"{c.get('size') or ''} {c.get('brand') or ''}"


def _fits(query: str, c: dict[str, Any]) -> bool:
    name = c.get("name") or ""
    return same_grocery(query, name, _details(c)) and right_aisle(query, name, c.get("category"))


def signature(items: list[Grocery], store: str, profile: Profile) -> dict[str, str]:
    """What the goods are in one store: another signature means the cart is out of date."""
    return {g.id: f"{g.quantity}|{_key(g, store, profile)}" for g in items}


def never_text(word: str) -> str:
    return f"I har valgt aldrig at købe {word}. Det kan ændres under Indstillinger → Undgå."


WITH_GLUTEN = " (med gluten)"


def beer_with_gluten(product: dict[str, Any], profile: Profile) -> bool:
    """Beer that only the gluten speaks against, which a gluten-free household may pick for the
    one who can drink it. Nothing else with gluten can be picked."""
    details, shelf = _details(product), product.get("category") or product.get("aisle")
    return (
        drink_words.kind(product.get("name") or "", details, shelf) == "beer"
        and classify_product(product).status == GlutenStatus.CONTAINS
        and not allergy.check(product, [*profile.allergies(), *profile.avoids()]).has
    )


def _choose_with_gluten(
    item: Grocery, store: str, found: list[dict[str, Any]], profile: Profile
) -> LineChoice:
    """Exactly the beer they picked, or nothing: never another, and never in another store."""

    def line(status: str, note: str | None = None, **more: Any) -> LineChoice:
        return LineChoice(item=f"{item.name} {item.quantity} stk", status=status, note=note,
                          grocery=item.id, grocery_key=_line_key(item, store, profile), **more)  # fmt: skip

    pin = item.pins.get(store)
    if pin is None:
        return line("mangler", "Øl med gluten vælger I selv. Den her er valgt i en anden butik.")
    c = next((c for c in found if str(c.get("id")) == pin.id), None)
    if c is None or c.get("available") is False or Decimal(str(c.get("price") or 0)) <= 0:
        return line("mangler", f"{short_title(pin.name)} er ikke på lager.")
    key = product_key(store, pin.id)
    if key in profile.blocked_products:
        return line("mangler", "I har valgt aldrig at købe den vare.")
    if word := found_in(f"{item.query} {c.get('name') or ''}", profile.omitted()):
        return line("mangler", never_text(word))
    others = allergy.check(c, [*profile.allergies(), *profile.avoids()])
    if others.has:
        return line("mangler", f"Indeholder {allergy.words(others.has)}.")
    unsure = set(allergy.check(c, profile.allergies()).unsure) - profile.checked_for(key)
    if unsure:
        return line("mangler", f"Butikken skriver ikke, om den indeholder "
                               f"{allergy.words(sorted(unsure))}. Læs etiketten i butikken.")  # fmt: skip
    return line("ok", with_gluten=True, gluten=classify_product(c),
                product=_product(store, c, item.quantity, profile))  # fmt: skip


def choose(item: Grocery, store: str, found: list[dict[str, Any]], profile: Profile) -> LineChoice:
    """The product for one good in one store. A product chosen for the good is never swapped for
    another, unless it is known to break one of their rules (``favourites.py``)."""
    if item.with_gluten:
        return _choose_with_gluten(item, store, found, profile)
    blocked = set(profile.blocked_products)
    pin = item.pins.get(store)
    wish = favourites.wish_for(item.query, profile)

    def stands(c: dict[str, Any]) -> int:
        return favourites.standing(wish, store, c) if wish else favourites.Standing.ALLOWED

    if pin and any(
        str(c.get("id")) == pin.id and stands(c) == favourites.Standing.AGAINST for c in found
    ):
        pin = None

    def line(status: str, note: str | None = None, **more: Any) -> LineChoice:
        return LineChoice(item=f"{item.name} {item.quantity} stk", status=status, note=note,
                          grocery=item.id, grocery_key=_line_key(item, store, profile), **more)  # fmt: skip

    omit = profile.omitted()
    if word := found_in(item.query, omit):
        return line("mangler", never_text(word))
    rated = [
        (c, rate(store, c, profile))
        for c in found
        if c.get("available") is not False
        and not found_in(c.get("name") or "", omit)
        and Decimal(str(c.get("price") or 0)) > 0
        and product_key(store, str(c.get("id"))) not in blocked
    ]
    if pin:
        fitting = [(c, v) for c, v in rated if str(c.get("id")) == pin.id]
        if not fitting:
            return line("mangler", f"{short_title(pin.name)} er ikke på lager. Vælg en anden vare.")
    else:
        home = not_food(item.query)
        fitting = [
            (c, v) for c, v in rated
            if (v is None) == home and stands(c) <= favourites.Standing.ALLOWED
            and (_fits(item.query, c) or stands(c) <= favourites.Standing.FAVOURITE)
        ]  # fmt: skip
        if not fitting and wish and wish.rules:
            return line("mangler", favourites.rule_note(wish, store, found))
        if not fitting:
            return line("mangler", "Ingen vare passer sikkert. Vælg selv en vare.")
    stopped = withdrawn(store, fitting)
    if pin and pin.anyway and (no := fitting[0][1]) and no.status != GlutenStatus.SAFE:
        return line("ok", anyway=True, gluten=no,
                    product=_product(store, fitting[0][0], item.quantity, profile))  # fmt: skip
    usable = [(c, v) for c, v in fitting if v is None or v.status != GlutenStatus.CONTAINS]
    if not usable:
        why = fitting[0][1]
        note = (
            f"{why.reason} Vælg en anden vare."
            if pin
            else f"Butikken har den kun med {with_what(why)}."
        )
        return line("ikke_glutenfri", note, gluten=why, withdrawn=stopped,
                    refused=refused(store, *fitting[0]) if pin else None)  # fmt: skip

    # The best price per kg, l or piece, but not the giant pack.
    # Prices per kg and per piece cannot be compared.
    per_unit = len({c.get("unit") for c, _ in usable}) == 1
    usual = statistics.median(Decimal(str(c["price"])) for c, _ in usable)

    def rank(cv: tuple[dict[str, Any], GlutenVerdict | None]) -> tuple:
        c, v = cv
        price = Decimal(str(c["price"]))
        labelled = v is None and allergy_text(store, c["name"], c.get("brand"), c.get("size"))
        ours = stands(c) <= favourites.Standing.FAVOURITE
        return (
            stands(c),
            ours and favourites.closeness(item.query, c),
            not ours and special(item.query, c["name"], _details(c)),
            0 if ours else not_a_bag(item.query, c.get("size"), c.get("category")),
            v is not None and allergy.second_best(item.query, c, v, profile),
            v is None and not labelled,  # for the home they prefer allergy-friendly
            price > usual * Decimal("1.5"),
            Decimal(str((per_unit and c.get("unit_price")) or price)),
            price,
        )

    chosen, verdict = min(usable, key=rank)
    sure = verdict is None or verdict.status == GlutenStatus.SAFE
    ours = stands(chosen) <= favourites.Standing.FAVOURITE
    other = wish and not pin and favourites.missed(wish, store, str(chosen.get("id")), ours)
    no = favourites.refused_one(wish, store, found, profile) if other else None
    return line("ok" if sure else "tjek", None if sure else verdict.reason, gluten=verdict,
                withdrawn=stopped, product=_product(store, chosen, item.quantity, profile),
                favourite=ours,
                refused=refused(store, *no) if no else None,
                favourite_note=favourites.missing_text(wish, store, found, profile) if other else None)  # fmt: skip


async def _search(
    gw: st.StoreGateway, query: str, stores: list[str]
) -> dict[str, list[dict[str, Any]] | None]:
    """What each store has. None: the store did not answer."""
    try:
        raw = await st.search_products(gw, query, stores, limit=SEARCH_LIMIT)
    except st.StoreError:
        raw = {}
    return {s: raw[s] if isinstance(raw.get(s), list) else None for s in stores}


def _ordinary(query: str, products: list[dict[str, Any]]) -> bool:
    """Is there an ordinary product in stock among them, not only a variant?"""
    return any(
        c.get("available") is not False
        and _fits(query, c)
        and not special(query, c.get("name") or "", _details(c))
        for c in products
    )


def _join(first: list[dict[str, Any]], more: list[dict[str, Any]]) -> list[dict[str, Any]]:
    known = {str(c.get("id")) for c in first}
    return [*first, *(c for c in more if str(c.get("id")) not in known)]


async def _choose_and_read(
    source: DeclarationSource | None,
    item: Grocery,
    store: str,
    products: list[dict[str, Any]],
    profile: Profile,
) -> LineChoice:
    """Choose, read the ingredient list of what we chose, and choose again if that rules it out
    or leaves a doubt."""
    if item.with_gluten:
        pin = item.pins.get(store)
        if source and pin:
            await add_to(source, store, [c for c in products if str(c.get("id")) == pin.id])
        return choose(item, store, products, profile)
    for _ in range(LOOK_UPS):
        line = choose(item, store, products, profile)
        if source is None or line.product is None or line.gluten is None:
            break  # nothing to eat, or nothing found
        chosen = [c for c in products if str(c.get("id")) == line.product.id]
        if line.status == "tjek" and store not in item.pins:  # the others that fit may be fine
            chosen += [
                c for c in products
                if c not in chosen and "declaration" not in c and c.get("available") is not False
                and _fits(item.query, c)
                and (v := rate(store, c, profile)) and v.status == GlutenStatus.UNCERTAIN
            ][:3]  # fmt: skip
        if all("declaration" in c for c in chosen):
            break
        await add_to(source, store, chosen)
    return choose(item, store, products, profile)


async def _find(
    gw: st.StoreGateway,
    item: Grocery,
    stores: list[str],
    profile: Profile,
    source: DeclarationSource | None = None,
) -> dict[str, LineChoice]:
    lines: dict[str, LineChoice] = {}
    found: dict[str, list[dict[str, Any]] | None] = {}
    if item.with_gluten:  # only the store they picked it in is asked
        lines = {s: choose(item, s, [], profile) for s in stores if s not in item.pins}
        stores = [s for s in stores if s in item.pins]
    free = [s for s in stores if s not in item.pins]
    if free:
        found = await _search(gw, store_query(item.query, profile), free)
    for store in stores:
        if pin := item.pins.get(store):
            for query in dict.fromkeys((pin.name, item.query)):
                answer = (await _search(gw, query, [store]))[store]
                if answer is not None:
                    found[store] = answer
                if any(str(c.get("id")) == pin.id for c in answer or []):
                    break
        products = found.get(store)
        wish = None if item.with_gluten else favourites.wish_for(item.query, profile)
        if wish and products is not None:
            if store in item.pins:  # it may break a rule, and the store may only say so on its page
                await favourites.read_layers(source, wish, store, products)
            if store not in item.pins or wish.rules:
                await find_favourite(gw, wish, store, products, source)
        if products is None:
            lines[store] = LineChoice(
                item=f"{item.name} {item.quantity} stk", status="mangler", grocery=item.id,
                note="Butikken svarede ikke. Opdater priserne.",
            )  # fmt: skip  # no key, so the next look tries again
        else:
            lines[store] = await _choose_and_read(source, item, store, products, profile)
    for query in other_searches(item.query):
        left = [
            s
            for s in free
            if (have := found.get(s)) is not None and not _ordinary(item.query, have)
        ]
        if not left:
            break
        for store, more in (await _search(gw, query, left)).items():
            found[store] = _join(found[store] or [], more or [])
            lines[store] = await _choose_and_read(source, item, store, found[store] or [], profile)
    return lines


def still_fresh(new: Comparison, old: Comparison | None) -> None:
    """The goods the stores were asked about within the last half hour go along in ``new``, so
    ``price_in`` does not ask about them again."""
    if old is None or (old.allergies, old.ordinary, old.check) != (
        new.allergies, new.ordinary, new.check,
    ):  # fmt: skip
        return
    since = time.time() - FRESH
    before = {q.store: q.lines for q in old.stores if q.ok}
    for quote in new.stores:
        if quote.ok:
            quote.lines += [
                ln.model_copy(deep=True) for ln in before.get(quote.store, [])
                if ln.grocery and ln.grocery_key and (ln.looked or 0) > since
            ]  # fmt: skip


async def price_in(
    gw: st.StoreGateway,
    comparison: Comparison,
    items: list[Grocery],
    profile: Profile,
    source: DeclarationSource | None = None,
) -> Comparison:
    """The comparison with exactly these goods in every store. Only asks the stores about what is
    new or changed. ``profile`` has the budget for the plan's length (``basket.for_days``)."""
    quotes = [q.model_copy(deep=True) for q in comparison.stores]
    known = {q.store: {ln.grocery: ln for ln in q.lines if ln.grocery} for q in quotes}
    blocked = set(profile.blocked_products)
    for quote in quotes:
        quote.lines = [ln for ln in quote.lines if not ln.grocery]

    async def one(item: Grocery) -> dict[str, LineChoice]:
        fresh: dict[str, LineChoice] = {}
        ask = []
        for quote in quotes:
            if not quote.ok:
                continue
            line = known[quote.store].get(item.id)
            if (
                line is None
                or line.grocery_key != _line_key(item, quote.store, profile)
                or (line.product and product_key(quote.store, line.product.id) in blocked)
            ):
                ask.append(quote.store)
                continue
            line.item = f"{item.name} {item.quantity} stk"
            if line.product:
                p = line.product
                p.quantity = item.quantity
                p.line_total = cost(p.price or Decimal(0), p.offer_text, item.quantity)
            fresh[quote.store] = line
        if ask:
            found = await _find(gw, item, ask, profile, source)
            for line in found.values():
                line.looked = time.time()
            fresh.update(found)
        return fresh

    for fresh in await asyncio.gather(*map(one, items)):
        for quote in quotes:
            if quote.ok:
                quote.lines.append(fresh[quote.store])
    priced = settle(quotes, profile, comparison.plan_id)
    priced.lines = comparison.lines  # the plan's own list, which has not changed
    priced.check, priced.allergies = comparison.check, comparison.allergies
    return priced


# Search ------------------------------------------------------------------------------------


class Found(BaseModel):
    """A product to choose from."""

    store: str
    id: str
    name: str
    title: str
    brand: str | None = None
    size: str | None = None
    price: Decimal
    before_price: Decimal | None = None
    offer_text: str | None = None
    available: bool = True
    checked: datetime | None = Field(None, description="Hvornår varedeklarationen er læst.")
    picture: str | None = None
    category: str | None = Field(None, description="Butikkens afdeling, til ikonet.")
    drink: drink_words.Look | None = Field(None, description="Slags drikkevare, til ikonet.")
    layers: int | None = Field(None, description="Toiletpapir og køkkenrulle: antal lag.")
    favourite: str | None = Field(None, description="Id på favoritten, som varen er.")
    gluten: GlutenVerdict | None = Field(None, description="Tom: det er ikke mad.")
    allergy: str | None = None


class SearchAnswer(BaseModel):
    products: list[Found] = Field(default_factory=list)
    hidden: int = Field(
        0, description="Varer med gluten eller husstandens allergener, som ikke vises."
    )
    failed: dict[str, str] = Field(default_factory=dict, description="{butik: fejl}")


async def _read_top(
    source: DeclarationSource | None, query: str, store: str, products: Any, profile: Profile
) -> None:
    """Read the ingredient lists of the first uncertain products, the ones they see first, and
    of those they have approved."""
    if source is None or not isinstance(products, list):
        return
    approved = profile.approved_keys()
    unsure = [
        p for p in products
        if p.get("available") is not False
        and (v := rate(store, p, profile))
        and (v.status == GlutenStatus.UNCERTAIN or product_key(store, str(p.get("id"))) in approved)
    ]  # fmt: skip
    unsure.sort(key=lambda p: not same_grocery(query, p.get("name") or "", _details(p)))
    await add_to(source, store, unsure[:SEARCH_READ])


async def search(
    gw: st.StoreGateway,
    query: str,
    stores: list[str],
    profile: Profile,
    source: DeclarationSource | None = None,
) -> SearchAnswer:
    """Products in stock, the ones that surely fit first. Never one with gluten."""
    answer = SearchAnswer()
    try:
        raw = await st.search_products(gw, store_query(query, profile), stores, limit=SEARCH_LIMIT)
    except st.StoreError as exc:
        answer.failed = {s: st.for_the_app(str(exc)) for s in stores}
        return answer
    for other in other_searches(query):  # nemlig has nothing called "opvasketabs"
        left = [s for s in stores if isinstance(raw.get(s), list) and not _ordinary(query, raw[s])]
        if not left:
            break
        more = await _search(gw, other, left)
        raw = {**raw, **{s: _join(raw[s], more[s] or []) for s in left}}
    two = divided(query)  # nemlig has nothing called "kyllingepålæg"
    if two and (left := [s for s in stores if raw.get(s) == []]):
        raw = {**raw, **{s: found or [] for s, found in (await _search(gw, two, left)).items()}}
    blocked, omit = set(profile.blocked_products), profile.omitted()
    await asyncio.gather(*(_read_top(source, query, s, raw.get(s), profile) for s in stores))
    if favourites.is_paper(query) and source is not None:  # nemlig has the layers on another page
        await asyncio.gather(*(
            add_to(source, s, [p for p in raw[s] if favourites.is_paper(p.get("name") or "")
                               and favourites.layers(p) is None][:favourites.READ])
            for s in stores if isinstance(raw.get(s), list)
        ))  # fmt: skip
    for store in stores:
        products = raw.get(store)
        if not isinstance(products, list):
            error = products.get("error") if isinstance(products, dict) else None
            answer.failed[store] = st.for_the_app(str(error or "Butikken svarede ikke."))
            continue
        for p in products:
            price = Decimal(str(p.get("price") or 0))
            if (
                p.get("available") is False
                or price <= 0
                or product_key(store, str(p.get("id"))) in blocked
                or found_in(p.get("name") or "", omit)
            ):
                continue
            verdict = rate(store, p, profile)
            if verdict and verdict.status == GlutenStatus.CONTAINS:
                answer.hidden += 1
                continue
            answer.products.append(as_found(store, p, profile, verdict))
    sort_found(answer.products, query)
    return answer


def as_found(
    store: str, p: dict[str, Any], profile: Profile, verdict: GlutenVerdict | None
) -> Found:
    name = p.get("name") or ""
    return Found(
        store=store, id=str(p.get("id")), name=name, title=short_title(name),
        brand=maker(store, p.get("brand"), p.get("size")), size=p.get("size"),
        price=Decimal(str(p.get("price") or 0)), before_price=p.get("before_price"),
        offer_text=p.get("offer_text"), category=p.get("category"), gluten=verdict,
        available=p.get("available") is not False, checked=p.get("checked"),
        drink=drink_words.look(name, _details(p), p.get("category")),
        layers=favourites.layers(p) if favourites.is_paper(name) else None,
        favourite=next(
            (f.id for f in profile.favourite_products
             if not f.only and favourites.fits(f, store, p)), None,
        ),
        allergy=None if verdict else allergy_text(store, name, p.get("brand"), p.get("size")),
    )  # fmt: skip


def sort_found(products: list[Found], query: str) -> None:
    """The ones that surely fit first."""
    products.sort(
        key=lambda f: (
            not f.favourite,
            not same_grocery(query, f.name, f"{f.size or ''} {f.brand or ''}"),
            special(query, f.name, f.size),
            f.gluten is None and f.allergy is None,
        )
    )


def short_query(name: str) -> str:
    """What to look for in the other stores, from an offer's name: "Neutral Storvask Sensitive"
    is "storvask", as they do not sell that very product."""
    title = short_title(name)
    if not_food(title):
        words = [w for w in re.findall(r"[\w-]+", title) if kind_of(w) or _HOME_WORD.search(w)]
        if words:
            return words[0].lower()
    return title[:60]


def in_the_plan(item: Good, plan_items: list[Any]) -> Any | None:
    """The plan's own line for the same food, so nothing is bought twice unseen."""
    if not_food(item.query) or getattr(item, "with_gluten", False):
        return None
    return next(
        (p for p in plan_items
         if same_grocery(item.query, p.name) or same_grocery(p.name, item.query)), None
    )  # fmt: skip
