"""The first look at the prices, from the night's products. It must never say more than we know:
no product is gluten-free without an ingredient list read lately, and nothing can be bought from it."""

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from madplan import catalogue as cat
from madplan import night_prices
from madplan.api import create_app
from madplan.basket import item_name
from madplan.config import Settings
from madplan.gluten import classify_product
from madplan.matching import NameIndex, same_food
from madplan.profile import Pin, Profile

STORE = "rema1000"
HOUSE = Profile(stores=[STORE], home_store=STORE)


def product(pid, name, price="10.00", **more):
    return cat.Product(STORE, pid, name, price, **{"size": "500 g", "category": "Kolonial", **more})


@pytest.fixture
def goods(tmp_path):
    return cat.Catalogue(tmp_path / "catalogue.sqlite")


def look(goods, *lines, profile=HOUSE):
    return night_prices.prices(goods, SimpleNamespace(lines=list(lines)), profile, 7).stores


def test_only_a_list_read_lately_makes_a_product_gluten_free(goods, monkeypatch):
    goods.replace(STORE, [product("1", "Kikærter")])
    [quote] = look(goods, "kikærter 400 g")
    assert quote.lines[0].check  # never read
    goods.put_lists(STORE, {"1": ("Kikærter, vand, salt", False)})
    [quote] = look(goods, "kikærter 400 g")
    assert not quote.lines[0].check and quote.products_total == 10

    # Two nights without a new list, while the products themselves are new.
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + cat.FRESH + 60)
    goods.replace(STORE, [product("1", "Kikærter")])
    [quote] = look(goods, "kikærter 400 g")
    assert quote.lines[0].check


def test_a_product_that_was_read_goes_before_a_cheaper_one_that_was_not(goods):
    goods.replace(STORE, [product("1", "Kikærter", "5.00"), product("2", "Kikærter øko", "9.00")])
    goods.put_lists(STORE, {"2": ("Kikærter, vand", False)})
    [quote] = look(goods, "kikærter 400 g")
    assert quote.lines[0].product.id == "2" and not quote.lines[0].check


def test_gluten_is_never_among_the_prices(goods):
    goods.replace(STORE, [product("1", "Bouillon")])
    goods.put_lists(STORE, {"1": ("Salt, HVEDEMEL, gær", False)})
    [quote] = look(goods, "bouillon 1 stk")
    assert not quote.lines and quote.not_found == ["bouillon 1 stk"] and quote.products_total == 0


def test_the_same_food_under_another_name_and_their_own_choice(goods):
    goods.replace(STORE, [
        product("1", "Courgette", size="1 stk", category="Frugt & grønt"),
        product("2", "Fusilli glutenfri"), product("3", "Frisk pasta glutenfri", "30.00"),
    ])  # fmt: skip
    goods.put_lists(STORE, {i: ("Majs, vand", False) for i in "123"})
    names = {item_name(ln.item): ln.product.id for ln in look(goods, "squash 1 stk")[0].lines}
    assert names == {"squash": "1"}
    picked = {"glutenfri pasta": {STORE: Pin(id="3", name="Frisk pasta glutenfri")}}
    mine = HOUSE.model_copy(update={"picks": picked})
    [quote] = look(goods, "glutenfri pasta 400 g", profile=mine)
    assert quote.lines[0].product.id == "3"


def test_old_prices_are_not_shown(goods, monkeypatch):
    goods.replace(STORE, [product("1", "Kikærter")])
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + cat.FRESH + 60)
    assert look(goods, "kikærter 400 g") == []


def test_nothing_goes_in_a_cart_from_the_first_look(tmp_path, goods):
    goods.replace(STORE, [product("1", "Kartofler"), product("2", "Gulerødder")])
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    app = create_app(settings, goods=goods)
    assert TestClient(app).get("/plans/x/night-prices").status_code == 401
    client = TestClient(app, headers={"Authorization": "Bearer t"})
    profile = client.get("/profile").json()
    client.put("/profile", json={**profile, "stores": [STORE], "home_store": STORE})
    plan = client.post("/plans", json={"seed": 1}).json()["id"]
    assert client.get(f"/plans/{plan}/night-prices").json()["stores"]
    assert client.get(f"/plans/{plan}/compare").status_code == 404  # not saved
    res = client.post(f"/plans/{plan}/checkout", json={"store": STORE, "confirm": True})
    assert res.status_code == 409


def test_new_products_and_new_lists_are_seen_at_once(goods, monkeypatch):
    """What is kept in memory to be quick must never outlive the night it came from."""
    goods.replace(STORE, [product("1", "Kikærter")])
    goods.put_lists(STORE, {"1": ("Kikærter, vand", False)})
    assert not look(goods, "kikærter 400 g")[0].lines[0].check
    goods.put_lists(STORE, {"1": ("Kikærter, HVEDEMEL", False)})
    assert look(goods, "kikærter 400 g")[0].lines == []
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 3600)
    goods.replace(STORE, [product("2", "Kikærter øko")])
    goods.put_lists(STORE, {"2": ("Kikærter, vand", False)})
    assert look(goods, "kikærter 400 g")[0].lines[0].product.id == "2"


def test_a_remembered_gluten_answer_cannot_be_changed_by_who_asked():
    asked = {"name": "Kikærter", "declaration": "Kikærter, vand"}
    first = classify_product(asked)
    first.status = "contains"
    assert classify_product(asked).status == "safe"
    assert classify_product({**asked, "declaration": "Kikærter, hvede"}).status == "contains"
    assert classify_product({**asked, "brand": "M/KRYDDERI", "declaration": None}).status != "safe"


def test_the_index_says_the_same_as_one_name_at_a_time():
    sold = ["Kartofler", "Søde kartofler", "Courgette", "Tun i vand", "Makrel i tomat", "Tomater",
            "Laksestykker", "Fusilli glutenfri", "Rød peberfrugt", "Majs tortilla", "Kikærter"]  # fmt: skip
    index = NameIndex(sold)
    for food in ["kartofler", "squash", "tun i vand", "tomater", "laksefilet", "pasta", "", "ost"]:
        assert index.fitting(food) == [n for n, s in enumerate(sold) if same_food(food, s)]
