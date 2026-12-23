"""What the offers have cost before, so a "tilbud" can be seen for what it is, and what the
household has spent.

The stores call much an offer that is on offer every month. Each time offers are fetched, their
prices are kept as periods: {"store:product": [[first day, last day, øre], ...]}. It is the stores'
own prices and says nothing about any household.
"""

from __future__ import annotations

import gzip
import json
import logging
import threading
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .files import write_whole
from .offers_tab import TabOffer, multi_price
from .profile import Profile
from .storage import Storage

log = logging.getLogger(__name__)

KEPT = timedelta(days=400)
SAME = timedelta(days=4)  # a gap this short (a store was down) does not end a period
KNOWN = timedelta(days=28)  # what we have seen for less than this says nothing
WORTH = Decimal("1.05")  # a few øre cheaper is not worth a word
MONTHS = [
    "januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september",
    "oktober", "november", "december",
]  # fmt: skip

Period = list[Any]  # [first day, last day, øre]


def _ore(price: Decimal) -> int:
    return int((price * 100).quantize(Decimal(1), ROUND_HALF_UP))


def _month(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{MONTHS[day.month - 1]} {day.year}"


class PriceHistory:
    """``file`` None: only in memory (demo and tests)."""

    def __init__(self, file: Path | None = None) -> None:
        self._file = file
        self._lock = threading.Lock()
        self._seen: dict[str, list[Period]] = {}
        if file and file.exists():
            try:
                self._seen = json.loads(gzip.decompress(file.read_bytes()))
            except (OSError, EOFError, ValueError):
                log.warning("the price history could not be read, so it starts again")

    def note(self, store: str, answers: Iterable[dict[str, Any]], today: date) -> None:
        """The store's offers, as handle-mcp gives them."""
        prices: dict[str, int] = {}
        for answer in answers:
            found = answer.get(store)
            for p in found if isinstance(found, list) else ():
                try:
                    price = Decimal(str(p["price"]))
                    multi = multi_price(p.get("offer_text"), price)
                    ore = _ore(multi.total / multi.count if multi else price)
                except (ArithmeticError, KeyError, ValueError):
                    continue
                if ore > 0:
                    prices[f"{store}:{p.get('id')}"] = ore
        now, recent = today.isoformat(), (today - SAME).isoformat()
        oldest = (today - KEPT).isoformat()
        with self._lock:
            for key, ore in prices.items():
                periods = self._seen.setdefault(key, [])
                if periods and periods[-1][2] == ore and periods[-1][1] >= recent:
                    periods[-1][1] = now
                else:
                    periods.append([now, now, ore])
            self._seen = {
                key: kept
                for key, periods in self._seen.items()
                if (kept := [p for p in periods if p[1] >= oldest])
            }
            if self._file and prices:
                write_whole(self._file, gzip.compress(json.dumps(self._seen).encode(), 6))

    def judge(self, offer: TabOffer, today: date) -> tuple[bool, str] | None:
        """Is it a good price? None when we have not seen it on offer before, or not for long."""
        with self._lock:
            periods = [list(p) for p in self._seen.get(f"{offer.store}:{offer.id}", ())]
        pay = _ore(offer.multi.total / offer.multi.count if offer.multi else offer.price)
        if periods and periods[-1][2] == pay and periods[-1][1] >= (today - SAME).isoformat():
            periods.pop()  # that is this offer
        if not periods or periods[0][0] > (today - KNOWN).isoformat():
            return None
        low = min(periods, key=lambda p: (p[2], -date.fromisoformat(p[1]).toordinal()))
        if pay > low[2] * WORTH:
            kroner = f"{Decimal(low[2]) / 100:.2f}".replace(".", ",").removesuffix(",00")
            return False, f"Set til {kroner} kr i {_month(low[1])}."
        if pay > low[2]:
            return None
        return True, f"Den laveste tilbudspris, appen har set siden {_month(periods[0][0])}."

    def mark(self, offers: list[TabOffer], today: date) -> list[TabOffer]:
        for offer in offers:
            if verdict := self.judge(offer, today):
                offer.price_good, offer.price_note = verdict
        return offers


# What they have spent ------------------------------------------------------------------------


class Shop(BaseModel):
    plan_id: str
    week_start: date
    days: int
    store: str
    total: Decimal
    estimated: bool = Field(description="Regnet ud fra appens priser, ikke fra butikkens ordre.")


class Month(BaseModel):
    month: str = Field(description="fx 2026-12")
    spent: Decimal
    budget: Decimal = Field(description="For de dage, der er købt ind til.")
    days: int
    shops: list[Shop]


PERIODS = 30  # about half a year of weeks


def spending(storage: Storage, profile: Profile) -> list[Month]:
    """The plans they have bought, by the month they begin in, the newest first."""
    shops: list[Shop] = []
    for plan in storage.periods(PERIODS):
        if plan.purchase is None:
            continue
        store, total, estimated = plan.purchase.store, plan.purchase.total, False
        if total is None:
            saved = storage.load_comparison(plan.id)
            quotes = saved.stores if saved else []
            quote = next((q for q in quotes if q.store == store and q.ok), None)
            if quote is None:
                continue
            total, estimated = quote.total, True
        try:
            amount = Decimal(str(total)).quantize(Decimal("0.01"))
        except ArithmeticError:
            continue
        shops.append(
            Shop(
                plan_id=plan.id, week_start=plan.week_start, days=plan.days, store=store,
                total=amount, estimated=estimated,
            )
        )  # fmt: skip
    months: dict[str, list[Shop]] = {}
    for shop in shops:
        months.setdefault(shop.week_start.isoformat()[:7], []).append(shop)
    out = []
    for month, bought in list(months.items())[:6]:
        days = sum(s.days for s in bought)
        budget = (profile.rules.budget_per_week * days / 7).quantize(Decimal(1), ROUND_HALF_UP)
        spent = sum((s.total for s in bought), Decimal(0))
        out.append(Month(month=month, spent=spent, budget=budget, days=days, shops=bought))
    return out
