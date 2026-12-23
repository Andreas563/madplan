"""Favourite products, "always 3 layers" and the reminders. Always against the demo store."""

import asyncio
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import basket, everyday, offers_tab, planner
from madplan import favourites as fav
from madplan import groceries as g
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.offers import parse_offers
from madplan.profile import Favourite, Member, Pin, Profile

MILK = Favourite(good="mælk", name="Arla laktosefri mælk", brand="Arla", needs=["laktosefri"])
PAPER = Favourite(good="toiletpapir", name="3-lags toiletpapir", needs=["3-lags"], only=True)
SEED_MILK = {"good": "mælk", "brand": "Arla", "needs": ["laktosefri"]}
SEED_PAPER = {"good": "toiletpapir", "needs": ["3-lags"], "only": True}


def product(name, pid="1", price="10", brand=None, **more):
    return {"id": pid, "name": name, "price": price, "available": True, "brand": brand, **more}


ORDINARY = product("Letmælk 1,5%", "let", "8", "Arla")
OTHER = product("Laktosefri letmælk 1,5%", "x", "9", "Naturli")
ARLA = product("Laktosefri letmælk 1,5%", "arla", "19", "Arla")


def home(*wishes, **choices):
    return Profile(
        members=[Member(name="A", **choices)],
        favourite_products=[w.model_copy(deep=True) for w in wishes],
    )


def pick(query, products, profile, store="nemlig", **more):
    return g.choose(g.Grocery(name=query, query=query, **more), store, products, profile)


def choose(item, products, profile, store="nemlig"):
    raw = [{**p, "quantity": 1, "line_total": p["price"]} for p in products]
    return basket._choose({"item": item, "candidates": raw}, store, profile)


# What is the favourite --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("store", "given", "is_it"),
    [
        ("rema1000", product("LETMÆLK 1,5%", size="1 LTR.", brand="ARLA, LACTOFREE"), True),
        ("rema1000", product("LETMÆLK 1,5%", size="1 LTR.", brand="ARLA"), False),
        ("bilkatogo", product("Laktosefri mælkedrik 1,5%", brand="Arla"), True),
        ("nemlig", product("Mælkedrik (laktosefri)", brand="Arla LactoFREE"), True),
        ("nemlig", product("Laktosefri letmælk", brand="Naturli"), False),
        ("nemlig", product("Laktosefri kakaomælk", brand="Arla"), False),
        ("nemlig", product("Laktosefri skyr", brand="Arla"), False),
        ("nemlig", product("Laktosefri piskefløde", brand="Arla"), False),
        ("nemlig", product("Havredrik laktosefri", brand="Arla"), False),
    ],
)
def test_the_favourite_is_found_in_each_stores_own_words(store, given, is_it):
    assert fav.fits(MILK, store, given) is is_it


@pytest.mark.parametrize(
    ("given", "count"),
    [
        (product("Toiletpapir 3-lags"), 3),
        (product("TOILETPAPIR", brand="REMA 1000 SOFT 3-LAGS"), 3),
        (product("Toiletpapir 4 lags"), 4),
        (product("Toiletpapir", declaration="**Antal lag:** 2"), 2),
        (product("Toiletpapir", declaration="Antal lag: 3"), 3),
        (product("Toiletpapir 24 ruller", size="24 rl"), None),
    ],
)
def test_layers(given, count):
    assert fav.layers(given) == count


# Choosing ---------------------------------------------------------------------------------------


def test_the_favourite_goes_before_a_cheaper_and_an_ordinary_one():
    for line in (
        pick("mælk", [ORDINARY, OTHER, ARLA], home(MILK)),
        choose("mælk 1000 ml", [ORDINARY, OTHER, ARLA], home(MILK)),
    ):
        assert line.product.id == "arla" and line.favourite and line.favourite_note is None
    assert pick("mælk", [ORDINARY, OTHER, ARLA], home()).product.id == "let"


@pytest.mark.parametrize(
    ("milk", "why"),
    [([], "ikke fundet"), ([{**ARLA, "available": False}], "udsolgt")],
)
def test_without_the_favourite_another_is_shown_with_the_reason(milk, why):
    for line in (
        pick("mælk", [ORDINARY, *milk], home(MILK)),
        choose("letmælk 1000 ml", [ORDINARY, *milk], home(MILK)),
    ):
        assert line.product.id == "let" and not line.favourite
        assert "Arla laktosefri mælk" in line.favourite_note and why in line.favourite_note


def test_a_favourite_never_goes_around_gluten_or_the_allergies():
    bread = Favourite(good="rugbrød", name="Rugbrød", pins={"nemlig": Pin(id="r", name="Rugbrød")})
    rye = product("Rugbrød med hvede", "r")
    safe = product("Glutenfri rugbrød", "s")
    line = pick("rugbrød", [rye, safe], home(bread))
    assert line.product.id == "s" and "passer ikke" in line.favourite_note
    assert choose("rugbrød 500 g", [rye, safe], home(bread)).product.id != "r"
    assert pick("rugbrød", [rye], home(bread)).status == "ikke_glutenfri"

    no_milk = home(MILK, allergies=["mælk"])
    assert pick("mælk", [ARLA], no_milk).status == "ikke_glutenfri"
    assert choose("mælk 1000 ml", [ARLA], no_milk).status == "ikke_glutenfri"

    unsure = Favourite(good="leverpostej", name="P", pins={"nemlig": Pin(id="p", name="P")})
    line = pick("leverpostej", [product("Leverpostej", "p")], home(unsure))
    assert line.status == "tjek"  # the label must still be looked at


def test_a_blocked_favourite_is_not_used():
    profile = home(MILK)
    profile.blocked_products = ["nemlig:arla"]
    assert pick("mælk", [ORDINARY, ARLA], profile).product.id == "let"


def test_only_three_layers():
    two = product("Toiletpapir 2-lags", "2", "10")
    three = product("Toiletpapir 3-lags", "3", "50")
    unknown = product("Toiletpapir", "0", "10")
    assert pick("toiletpapir", [two, unknown, three], home(PAPER)).product.id == "3"
    line = pick("toiletpapir", [two, unknown], home(PAPER))
    assert line.status == "mangler" and line.product is None and "oplyser det ikke" in line.note
    line = pick("toiletpapir", [two], home(PAPER))
    assert line.status == "mangler" and "ikke fundet" in line.note
    # Chosen before the rule: a product known to break it is not bought, one we cannot tell is.
    assert pick("toiletpapir", [two, three], home(PAPER),
                pins={"nemlig": Pin(id="2", name="x")}).product.id == "3"  # fmt: skip
    assert pick("toiletpapir", [unknown, three], home(PAPER),
                pins={"nemlig": Pin(id="0", name="x")}).product.id == "0"  # fmt: skip


def test_the_layers_are_read_on_the_products_page(monkeypatch):
    seen = [product("Toiletpapir", "a"), product("Toiletpapir", "b")]

    async def pages(source, store, products):
        for p in products:
            p["declaration"] = "Antal lag: 3" if p["id"] == "b" else "Antal lag: 2"

    monkeypatch.setattr(fav, "add_to", pages)
    wish = fav.wish_for("toiletpapir", home(PAPER))
    asyncio.run(fav.read_layers(None, wish, "nemlig", seen))
    assert pick("toiletpapir", seen, home(PAPER)).product.id == "b"


# Offers -----------------------------------------------------------------------------------------


def offers(*products, profile):
    raw = [{"before_price": "90", "aisle": "mejeri", **p} for p in products]
    return parse_offers({"nemlig": raw}, profile)[0]


def test_only_the_favourite_is_suggested_on_offer():
    profile = home(MILK)
    found = everyday.suggest(offers(ORDINARY, OTHER, ARLA, profile=profile), profile, [], [], [])
    assert [(o.id, o.favourite, o.good) for o in found] == [("arla", True, "Mælk")]


def test_offers_on_paper_that_break_the_rule_are_hidden():
    profile = home(PAPER)
    paper = [product(f"Toiletpapir {n} uden parfume", n or "?", aisle="husholdning")
             for n in ("2-lags", "3-lags", "")]  # fmt: skip
    found = offers(*paper, profile=profile)
    tab = offers_tab.household(found, profile)
    assert {o.id: o.rule_note for o in tab} == {"3-lags": None, "?": "3-lags ikke oplyst"}
    assert [o.id for o in everyday.suggest(found, profile, [], [], [])] == ["3-lags"]


# Through the app --------------------------------------------------------------------------------


@pytest.fixture
def world(tmp_path):
    gw = DemoGateway()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def make_plan(c, weeks=1):
    today = date.today()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=weeks)
    return ok(c.post("/plans", json={"seed": 1, "week_start": monday.isoformat()}))["id"]


def test_a_favourite_changes_nothing_else_in_the_profile(world):
    before = ok(world.get("/profile"))
    ok(world.post("/profile/favourite-products", json=SEED_PAPER))
    after = ok(world.post("/profile/favourite-products", json=SEED_MILK))
    again = ok(world.post("/profile/favourite-products", json=SEED_MILK))
    assert len(again["favourite_products"]) == 2  # asking twice gives no copy
    wishes = after.pop("favourite_products")
    assert before.pop("favourite_products") == [] and before == after
    assert [(w["good"], w["only"]) for w in wishes] == [("toiletpapir", True), ("mælk", False)]
    left = ok(world.delete(f"/profile/favourite-products/{wishes[0]['id']}"))
    assert [w["good"] for w in left["favourite_products"]] == ["mælk"]


def test_the_favourite_is_bought_in_every_store_and_saved_prices_are_dropped(world):
    plan = make_plan(world)
    ok(world.post("/groceries", json={"name": "Mælk", "plan_id": plan}))
    ok(world.post(f"/plans/{plan}/compare"))
    ok(world.post("/profile/favourite-products", json=SEED_MILK))
    priced = ok(world.post(f"/plans/{plan}/compare"))
    for quote in priced["stores"]:
        line = next(ln for ln in quote["lines"] if ln["grocery"])
        assert line["favourite"] and line["product"]["name"].startswith("Laktosefri")
        for ln in quote["lines"]:
            if ln["item"].split()[0] in ("mælk", "letmælk"):
                assert ln["favourite"], ln
    assert ok(world.get(f"/plans/{plan}/compare"))["stores"]


def test_favourite_from_a_search(world):
    body = {"good": "Arla letmælk", "product": {
        "store": "rema1000", "id": "21474", "name": "LETMÆLK 1,5%", "size": "1 LTR.",
        "brand": "ARLA, LACTOFREE"}}  # fmt: skip
    wish = ok(world.post("/profile/favourite-products", json=body))["favourite_products"][0]
    assert (wish["good"], wish["brand"], wish["needs"]) == ("mælk", "Arla", ["laktosefri"])
    assert wish["pins"]["rema1000"]["id"] == "21474" and "laktosefri" in wish["name"].lower()


def test_gluten_and_two_layers_are_refused_as_favourites(world):
    def ask(good, name):
        return world.post("/profile/favourite-products", json={
            "good": good, "product": {"store": "nemlig", "id": "1", "name": name}}).status_code  # fmt: skip

    assert ask("pasta", "Pasta af durumhvede") == 422
    ok(world.post("/profile/favourite-products", json=SEED_PAPER))
    assert ask("toiletpapir", "Toiletpapir 2-lags") == 422
    assert ask("toiletpapir", "Toiletpapir 3-lags") == 200
    assert world.post("/profile/favourite-products", json={"good": "mælk"}).status_code == 422


# Reminders --------------------------------------------------------------------------------------


TODAY = date(2026, 12, 22)


def bought(*ago, **more):
    return g.Regular(name="Kaffe", query="kaffe", **more, bought=[
        g.Bought(plan=str(d), on=TODAY - timedelta(days=d), quantity=q) for d, q in ago])  # fmt: skip


def test_when_it_is_time_again():
    assert g.due(bought((30, 1)), TODAY) is None  # one purchase says nothing
    d = g.due(bought((56, 1), (28, 1)), TODAY)
    assert (d.lasts_days, d.days_since) == (28, 28)
    assert g.due(bought((56, 1), (28, 2)), TODAY) is None  # bought two, so it lasts longer
    assert g.due(bought((38, 1), (10, 1)), TODAY) is None
    assert g.due(bought((300, 1), (272, 1)), TODAY) is None  # they have stopped
    assert g.due(bought((56, 1), (28, 1), weekly=True), TODAY) is None
    assert g.due(bought((56, 1), (28, 1), rest_until=TODAY + timedelta(days=1)), TODAY) is None


def test_only_a_confirmed_purchase_counts_and_it_can_be_undone(world):
    plan = make_plan(world)
    ok(world.post("/groceries", json={"name": "Kaffe", "plan_id": plan}))

    def dates():
        found = ok(world.get(f"/groceries?plan_id={plan}"))["regulars"]
        return next(r for r in found if r["name"] == "Kaffe")["bought"]

    assert dates() == []
    ok(world.put(f"/plans/{plan}/purchase", json={"store": "nemlig"}))
    assert len(dates()) == 1
    ok(world.delete(f"/plans/{plan}/purchase"))
    assert dates() == []


def test_not_now_rests_a_week(world):
    listed = ok(world.post("/groceries", json={"name": "Kaffe"}))
    regular = listed["regulars"][0]["id"]
    ok(world.put(f"/groceries/regulars/{regular}", json={"later": True}))
    rest = ok(world.get("/groceries"))["regulars"][0]
    assert rest["rest_until"] == (planner.today() + timedelta(days=7)).isoformat()
    assert rest["weekly"] is False
