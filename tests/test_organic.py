"""Øko: the other version of each product, the cart's two prices and the switch between them."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from madplan import basket, organic
from madplan import groceries as g
from madplan.api import create_app
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Pin, Profile

from .test_favourites import make_plan, ok

PROFILE = Profile(stores=["nemlig", "rema1000"])


def product(pid, name, price="10", store="nemlig", size="1 kg", category="Kolonial", **more):
    return Product(store, pid, name, price, size=size, category=category, **more)


@pytest.fixture
def goods(tmp_path):
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    goods.replace("nemlig", [
        product("1", "Hakkede tomater", "7", size="400 g"),
        product("2", "Hakkede tomater øko.", "9", size="400 g"),
        product("3", "Hakkede tomater m. chili øko.", "5", size="400 g"),
        product("4", "Gulerødder", "12", category="Frugt og grønt"),
        product("5", "Gulerødder", "15", category="Frugt og grønt", labels=("Øko (dansk)",)),
        product("6", "Rapsolie", "19", size="1 l"),
        product("7", "Spaghetti øko.", "12", size="500 g"),
        product("8", "Majsspaghetti glutenfri", "15", size="500 g"),
        product("9", "Toiletpapir", "30", size="8 ruller", category="Husholdning"),
    ])  # fmt: skip
    goods.replace("rema1000", [product("20", "ØKO. RAPSOLIE", "33", "rema1000", size="1 LTR.")])
    return goods


def other(goods, pid, want=True, store="nemlig", item=None, profile=PROFILE):
    found = organic.version(goods, store, goods.get(store, [pid])[pid], profile, want, item)
    return found and found["id"]


def test_the_other_version_is_the_same_food_in_the_same_store(goods):
    assert other(goods, "1") == "2" and other(goods, "2", want=False) == "1"
    assert other(goods, "4") == "5" and other(goods, "5", want=False) == "4"  # the store's mark
    assert other(goods, "6") is None  # only REMA has it
    assert other(goods, "1", item="hakkede tomater 400 g") == "2"


def test_a_version_never_has_gluten_and_is_never_less_sure(goods):
    assert other(goods, "8") is None  # the organic spaghetti is made of wheat
    assert (
        other(goods, "1", profile=PROFILE.model_copy(update={"blocked_products": ["nemlig:2"]}))
        is None
    )
    goods.put_lists("nemlig", {"2": ("Tomat, HVEDEMEL", False)})
    assert other(goods, "1") is None


def line(goods, pid, item=None, qty=1, **more):
    c = goods.get("nemlig", [pid])[pid]
    return basket.LineChoice(
        item=item or f"{c['name'].lower()} 400 g", status="ok",
        product=basket._product("nemlig", c, qty, PROFILE), **more,
    )  # fmt: skip


def compared(*lines, profile=PROFILE):
    return basket.settle([basket.StoreQuote(store="nemlig", lines=list(lines))], profile, "p")


def test_the_two_prices_and_what_has_no_organic_version(goods):
    lines = [
        line(goods, "1"),
        line(goods, "5", "gulerødder 1000 g"),
        line(goods, "6"),
        line(goods, "9"),
    ]
    cart = organic.cart(goods, compared(*lines).stores[0], PROFILE)
    now = Decimal(7 + 15 + 19 + 30)
    assert cart.with_organic == now + 2 and cart.without == now - 3
    assert [x.name for x in cart.missing] == ["Rapsolie"]  # paper is not food


def test_all_are_changed_and_changed_back(goods):
    comparison = compared(line(goods, "1"), line(goods, "4", "gulerødder 3 stk", 3, grocery="x"))
    chosen = organic.switch(goods, comparison, "nemlig", PROFILE, True)
    first, second = comparison.stores[0].lines
    assert (first.product.id, second.product.id, second.product.quantity) == ("2", "5", 3)
    assert {k: (gid, pin.id) for k, (gid, pin) in chosen.items()} == {
        "hakkede tomater 400 g": (None, "2"), "gulerødder 3 stk": ("x", "5")}  # fmt: skip
    organic.switch(goods, comparison, "nemlig", PROFILE, False)
    assert [ln.product.id for ln in comparison.stores[0].lines] == ["1", "4"]


def test_the_number_they_chose_is_kept(goods):
    counts = {"hakkede tomater 400 g": {"nemlig": 3}}
    comparison = basket.recount(compared(line(goods, "1")), counts, PROFILE)
    assert organic.cart(goods, comparison.stores[0], PROFILE).with_organic == 3 * 9
    organic.switch(goods, comparison, "nemlig", PROFILE, True)
    for found in (comparison, basket.recount(comparison, counts, PROFILE)):
        p = found.stores[0].lines[0].product
        assert (p.id, p.quantity, p.line_total, p.planned.quantity) == ("2", 3, 27, 1)
    assert basket.recount(comparison, {}, PROFILE).stores[0].total == 9


def test_organic_is_preferred_only_when_they_want_it(goods):
    wants = PROFILE.model_copy(update={"organic": True})

    def ids(*lines, profile=wants, items=()):
        found = organic.prefer(goods, compared(*lines, profile=profile), list(items), profile)
        return [ln.product.id for ln in found.stores[0].lines]

    assert ids(line(goods, "1")) == ["2"] and ids(line(goods, "1"), profile=PROFILE) == ["1"]
    assert ids(line(goods, "1", picked=True)) == ["1"]  # their own choice
    mine = g.Grocery(id="x", name="T", query="t", pins={"nemlig": Pin(id="1", name="T")})
    assert ids(line(goods, "1", grocery="x"), items=[mine]) == ["1"]
    offer = line(goods, "1")
    offer.product.offer_text, offer.product.normal_price = "Tilbud", Decimal(11)
    assert ids(offer) == ["1"]  # the ordinary one is on offer
    offer.product.line_total = offer.product.price = Decimal("9.50")
    assert ids(offer) == ["2"]  # an offer that costs more is none


def test_through_the_app(tmp_path):
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods
    )
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        plan = make_plan(c)
        url = f"/plans/{plan}/organic"
        assert ok(c.get(f"{url}?store=nemlig")) is None  # no prices yet
        lines = next(
            q for q in ok(c.post(f"/plans/{plan}/compare"))["stores"] if q["store"] == "nemlig"
        )["lines"]
        picked = next(ln for ln in lines if ln["status"] == "ok" and not ln["grocery"]
                      and ln["item"].startswith(("løg", "gulerødder", "kartofler", "hvidløg")))  # fmt: skip
        name = basket.item_name(picked["item"])
        goods.replace(
            "nemlig", [product("77", f"{name.capitalize()} øko.", "99", category="Frugt og grønt")]
        )
        cart = ok(c.get(f"{url}?store=nemlig"))
        assert float(cart["with_organic"]) > float(cart["without"]) and cart["missing"]
        answer = ok(c.post(url, json={"store": "nemlig", "organic": True}))
        for comparison in (answer["comparison"], ok(c.get(f"/plans/{plan}/compare"))):
            quote = next(q for q in comparison["stores"] if q["store"] == "nemlig")
            line = next(ln for ln in quote["lines"] if ln["item"] == picked["item"])
            assert line["product"]["id"] == "77" and line["picked"]
        assert ok(c.get(f"/plans/{plan}"))["picks"][name.lower()]["nemlig"]["id"] == "77"
        assert c.post(url, json={"store": "x", "organic": True}).status_code == 422
        assert ok(c.put(f"/plans/{plan}/purchase", json={}))["purchase"]
        bought = c.post(url, json={"store": "nemlig", "organic": False})
        assert bought.status_code == 422 and "allerede købt" in bought.json()["detail"]
        ok(c.delete(f"/plans/{plan}/purchase"))
        # Another wish asks for new prices.
        profile = ok(c.get("/profile"))
        ok(c.put("/profile", json={**profile, "organic": True}))
        assert c.get(f"/plans/{plan}/compare").status_code == 404
