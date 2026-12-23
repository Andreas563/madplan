"""Earlier offer prices, and what the household has spent."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.gluten import classify
from madplan.offers import OfferCache, OfferProduct
from madplan.offers_tab import Section, view
from madplan.planner import Purchase
from madplan.prices import PriceHistory
from madplan.profile import Profile
from madplan.storage import Storage

DAY = date(2026, 12, 23)


def offer(price, text=None):
    return {"id": "1", "name": "Kaffe", "price": price, "offer_text": text}


def shown(price, text=None):
    return view(
        OfferProduct(store="rema1000", gluten=classify("Kaffe"), **offer(price, text)),
        Section.OTHER,
    )


def note(history, days_ago, *offers):
    history.note("rema1000", [{"rema1000": list(offers)}], DAY - timedelta(days=days_ago))


def test_an_offer_is_held_against_the_earlier_ones(tmp_path):
    file = tmp_path / "prices.json.gz"
    history = PriceHistory(file)
    note(history, 60, offer("30"))
    note(history, 58, offer("30"))
    note(history, 30, offer("35"))
    note(history, 0, offer("40"))
    history = PriceHistory(file)  # the server starts again
    assert history.judge(shown("40"), DAY) == (False, "Set til 30 kr i oktober 2026.")
    good = (True, "Den laveste tilbudspris, appen har set siden oktober 2026.")
    assert history.judge(shown("29.50"), DAY) == good
    assert history.judge(shown("31"), DAY) is None  # a krone more is not worth a word
    assert history.judge(shown("50", "2 for 60"), DAY) == good  # what one costs
    assert len(history._seen["rema1000:1"]) == 3


def test_nothing_is_said_before_we_know_enough():
    history = PriceHistory()
    assert history.judge(shown("40"), DAY) is None
    note(history, 40, offer("40"))
    for days in range(38, -1, -2):
        note(history, days, offer("40"))
    assert history.judge(shown("40"), DAY) is None  # the same offer all the time
    young = PriceHistory()
    note(young, 10, offer("30"))
    note(young, 0, offer("40"))
    assert young.judge(shown("40"), DAY) is None


def test_old_prices_are_forgotten_and_odd_answers_skipped(tmp_path):
    history = PriceHistory(tmp_path / "p.gz")
    note(history, 500, offer("10"))
    note(history, 0, offer("40"), {"id": "2"}, offer("gratis"), {**offer("0"), "id": "3"})
    history.note("nemlig", [{"nemlig": {"error": "nede"}}], DAY)
    assert list(history._seen) == ["rema1000:1"] and len(history._seen["rema1000:1"]) == 1
    (tmp_path / "p.gz").write_bytes(b"half a file")
    assert PriceHistory(tmp_path / "p.gz")._seen == {}


async def test_fetched_offers_are_noted_and_a_mistake_there_costs_nothing():
    seen = []

    def broken(store, answers):
        seen.append(store)
        raise OSError("full disk")

    cache = OfferCache(DemoGateway(), on_new=broken)
    assert (await cache.get(Profile(stores=["nemlig", "rema1000"])))[0]
    assert sorted(seen) == ["nemlig", "rema1000"]
    await cache.aclose()


def test_the_spending_counts_what_was_bought(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), DemoGateway())
    storage = Storage(tmp_path)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        ids = [
            c.post("/plans", json={"seed": 1, "week_start": day}).json()["id"]
            for day in ("2026-11-23", "2026-12-07", "2026-12-14", "2026-12-21")
        ]
        assert c.get("/spending").json() == []
        c.post(f"/plans/{ids[1]}/compare")
        for i, total in ((0, "1200.50"), (1, None), (3, None)):  # the last one has no prices
            plan = storage.load_plan(ids[i])
            plan.purchase = Purchase(store="nemlig", at=datetime(2026, 12, 1), total=total)
            storage.save_plan(plan)
        december, november = c.get("/spending").json()
        assert (november["month"], november["spent"]) == ("2026-11", "1200.50")
        assert november["budget"] == "1000" and not november["shops"][0]["estimated"]
        quote = next(q for q in storage.load_comparison(ids[1]).stores if q.store == "nemlig")
        assert Decimal(december["spent"]) == quote.total and december["shops"][0]["estimated"]
        assert c.get("/spending", headers={"Authorization": "x"}).status_code == 401
