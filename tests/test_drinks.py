"""Drinks on the list, and what the gluten check says of them. ``test_menus.py`` has the menu."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import groceries as g
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.drink_words import kind
from madplan.gluten import classify_product
from madplan.profile import Member, Profile


@pytest.fixture
def world(tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def rated(name, size="", brand=None, category=None, aisle=None):
    return classify_product(
        {"name": name, "size": size, "brand": brand, "category": category, "aisle": aisle}
    )


# The gluten check ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "product",
    [
        ("Pak choi", "1 stk"), ("Rosenkål",), ("Kinakål",), ("Granatæble",), ("Knoldselleri",),
        ("Hvidvin", "1 stk"), ("Cola",), ("FAXE KONDI", "1.5 LTR.", "0 KCAL", "Drikkevarer > Sodavand"),
        ("Tuborg Squash", "1,50 l"), ("Danskvand",), ("Appelsinjuice",), ("Rødvin",),
        ("PRIMITIVO 14%", "75 CL.", "IL CAPOLAVORO", "Drikkevarer > Rødvin"),
        ("Mikkeller Burst", "0,33 l / glutenfri / Mikkeller"), ("Glutenfri øl",),
        ("Fuji æbler", "1 kg", None, None, "frugt og grønt"),
        ("SAMSØ KARTOFLER", "1 KG.", "LAND SE VARE", "Frugt & grønt > Kartofler"),
        ("Snackpeber", "200 g", None, None, "frugt og grønt"),
    ],
)  # fmt: skip
def test_plain_fruit_vegetables_and_soda_need_no_look_at_the_label(product):
    assert rated(*product).status == "safe"


@pytest.mark.parametrize(
    "product",
    [
        ("GRØN TUBORG 4,6%", "33 CL."), ("Guld Tuborg (dåse)", "6 x 0,33 l"), ("Vitamalt", "33 cl"),
        ("ROYAL 4,6%", "33 CL.", "IPA", "Drikkevarer > Øl"),
        ("1664 BLANC", "33 CL.", "0,0%", "Drikkevarer > Alkoholfri øl/vin"),
        ("Hop Shop Hazy IPA (dåse)", "0,33 l / Mikkeller", None, None, "drikkevarer"),
        ("Smoothie m. havre", "", None, None, "drikkevarer"),
        ("Paneret squash", "", None, None, "frugt og grønt"),
    ],
)  # fmt: skip
def test_beer_and_grain_have_gluten(product):
    assert rated(*product).status == "contains"


@pytest.mark.parametrize(
    "product",
    [
        ("Cæsarsalat", "", None, None, "frugt og grønt"), ("Kartoffelsalat",),
        ("Salat m. dressing", "", None, None, "frugt og grønt"), ("Rødbedesalat",),
        ("Blomkålsbund", "", None, None, "frugt og grønt"), ("Haribo cola", "100 g"),
        ("Kyllingelår i cola", "", None, None, "kød og fisk"), ("Iste", "1 l"),
        ("Pærecider", "0,75 l"), ("Rosenkål m. bacon",), ("Pak choi i sauce",), ("Kaffe",),
    ],
)  # fmt: skip
def test_what_is_made_of_something_must_still_be_checked(product):
    assert rated(*product).status == "uncertain"


def test_a_declaration_with_gluten_weighs_more_than_the_name():
    cola = {"name": "Cola", "size": "1 l", "declaration": "Vand, sukker, BYGMALT."}
    assert classify_product(cola).status != "safe"


def test_a_beer_brewed_without_gluten_is_not_called_gluten_free_when_the_store_does_not_say_it():
    beer = rated("ESTRELLA DAMM 5,4%", "33 CL.", "DAURA", "Drikkevarer > Specialøl")
    assert beer.status == "uncertain" and "tjek etiketten" in beer.reason


# In the chosen store ------------------------------------------------------------------------


def test_a_chosen_beer_is_that_very_product_and_one_with_gluten_is_refused(world):
    beers = [
        {"id": "1", "name": "Hoppy Ale glutenfri", "size": "0,50 l", "brand": "Svaneke"},
        {"id": "2", "name": "Daura", "size": "0,33 l / glutenfri", "brand": "Estrella Damm"},
    ]  # the name of the last alone looks like ordinary beer
    for p in beers:
        body = {"name": p["name"], "query": p["name"], "product": {**p, "store": "nemlig"}}
        answer = ok(world.post("/groceries", json=body))
    assert len(answer["items"]) == len(beers)
    assert {g["pins"]["nemlig"]["id"] for g in answer["items"]} == {p["id"] for p in beers}
    bad = {"store": "nemlig", "id": "9", "name": "Hvedeøl 5,0%", "brand": "Erdinger"}
    assert world.post("/groceries", json={"name": "Hvedeøl", "product": bad}).status_code == 422


# Undo, and what is saved --------------------------------------------------------------------


def test_undo_puts_back_the_same_good_in_its_place(world):
    for name in ("Kaffe", "Mælk", "Sukker"):
        ok(world.post("/groceries", json={"name": name, "quantity": 2}))
    items = ok(world.get("/groceries"))["items"]
    gone = items[1]["id"]
    assert len(ok(world.delete(f"/groceries/{gone}"))["items"]) == 2
    back = ok(world.post(f"/groceries/{gone}/restore"))["items"]
    assert [(i["id"], i["quantity"]) for i in back] == [(i["id"], i["quantity"]) for i in items]
    assert world.post(f"/groceries/{gone}/restore").status_code == 404  # only once


def test_undo_does_not_double_what_was_added_again(world):
    item = ok(world.post("/groceries", json={"name": "Kaffe", "quantity": 3}))["items"][0]
    ok(world.delete(f"/groceries/{item['id']}"))
    ok(world.post("/groceries", json={"name": "Kaffe"}))
    back = ok(world.post(f"/groceries/{item['id']}/restore"))["items"]
    assert [i["quantity"] for i in back] == [1]


def test_undo_forget(world):
    ok(world.post("/groceries", json={"name": "Kaffe"}))
    known = ok(world.get("/groceries"))["regulars"][0]["id"]
    ok(world.delete(f"/groceries/regulars/{known}"))
    assert ok(world.get("/groceries"))["regulars"] == []
    ok(world.post(f"/groceries/regulars/{known}/restore"))
    assert ok(world.get("/groceries"))["regulars"][0]["id"] == known


# Beer with gluten, when they ask for it -----------------------------------------------------


BEER = {
    "store": "nemlig", "id": "nemlig-øl-0", "name": "Pilsner 4,6%", "size": "33 cl",
    "brand": "Tuborg", "category": "Drikkevarer > Øl",
}  # fmt: skip


def take_beer(c, plan=None, **more):
    body = {"name": "Tuborg Pilsner 33 cl", "product": BEER, "with_gluten": True, "plan_id": plan}
    return ok(c.post("/groceries", json={**body, **more}))


def make_plan(c):
    today = date.today()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=1)
    return ok(c.post("/plans", json={"seed": 1, "week_start": monday.isoformat()}))["id"]


def test_beer_with_gluten_is_marked_and_never_remembered(world):
    answer = take_beer(world)
    [item] = answer["items"]
    assert item["with_gluten"] and item["name"].endswith("(med gluten)")
    assert answer["regulars"] == [] and answer["due"] == []
    assert not (ok(world.get("/profile")).get("approved_products"))
    ok(world.delete(f"/groceries/{item['id']}"))
    [back] = ok(world.post(f"/groceries/{item['id']}/restore"))["items"]
    assert back["with_gluten"]


def test_only_beer_can_be_picked_with_gluten(world):
    bread = {"store": "nemlig", "id": "1", "name": "Hvedebrød"}
    for product in (bread, None, {**BEER, "name": "Glutenfri pilsner"}):
        body = {"name": "Vare", "product": product, "with_gluten": True}
        assert world.post("/groceries", json=body).status_code == 422
    without = {"name": "Pilsner", "product": BEER}
    assert world.post("/groceries", json=without).status_code == 422


def test_the_picked_beer_is_never_another_product_or_store_and_goes_in_the_cart(world):
    plan = make_plan(world)
    [item] = take_beer(world, plan, quantity=2)["items"]
    other = {"plan_id": plan, "product": {**BEER, "id": "x", "name": "Glutenfri øl"}}
    assert world.patch(f"/groceries/{item['id']}", json=other).status_code == 422
    comparison = ok(world.post(f"/plans/{plan}/compare"))
    lines = {
        q["store"]: next(ln for ln in q["lines"] if ln["grocery"] == item["id"])
        for q in comparison["stores"]
    }
    assert lines["nemlig"]["with_gluten"] and lines["nemlig"]["product"]["id"] == BEER["id"]
    assert lines["nemlig"]["product"]["check"] == "contains"
    assert lines["bilkatogo"]["status"] == "mangler" and lines["bilkatogo"]["product"] is None
    done = ok(world.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True}))
    assert done["added"][BEER["id"]] == 2


def test_a_picked_beer_that_is_sold_out_is_not_swapped():
    item = g.Grocery(
        name="Pilsner (med gluten)", query="Pilsner", with_gluten=True,
        pins={"nemlig": g.Pin(id="1", name="Pilsner")},
    )  # fmt: skip
    other = {"id": "2", "name": "Pilsner", "price": "5", "size": "33 cl", "available": True}
    line = g.choose(item, "nemlig", [other, {**other, "id": "1", "available": False}], Profile())
    assert line.status == "mangler" and line.product is None


def test_ordinary_good_with_gluten_still_never_goes_in_the_cart():
    item = g.Grocery(
        name="Pilsner", query="Pilsner", pins={"nemlig": g.Pin(id="1", name="Pilsner")}
    )
    beer = {"id": "1", "name": "Pilsner", "price": "5", "size": "33 cl", "available": True}
    assert g.choose(item, "nemlig", [beer], Profile()).status == "ikke_glutenfri"


def test_another_allergy_still_stops_the_beer():
    milk = Profile(members=[Member(name="A", allergies=["mælk"])])
    item = g.Grocery(
        name="Stout (med gluten)", query="Stout", with_gluten=True,
        pins={"nemlig": g.Pin(id="1", name="Stout")},
    )  # fmt: skip
    stout = {"id": "1", "name": "Stout", "price": "5", "size": "33 cl", "available": True}
    assert g.choose(item, "nemlig", [stout], milk).product is None  # the store does not say
    told = {**stout, "declaration": "Vand, BYGMALT, MÆLK, humle, gær."}
    assert g.choose(item, "nemlig", [told], milk).product is None


# The shelves as each store writes them -------------------------------------------------------


def test_wine_juice_and_water_are_found_on_every_stores_shelves():
    assert kind("Santa Rita 120 Cabernet", "Chile / 0,75 l / rødvin", "VIN") == "red"
    assert kind("Faina Vinho Blanco", "Portugal / 1 l brik / hvidvin", "VIN") == "white"
    assert kind("Appelsinjuice", "0,85 l / ex. pant / Valsølille", "Køl") == "juice"
    shelf = "Drikkevarer > Vand & danskvand > Danskvand > Vand m. brus"
    assert kind("Vand m. brus citrus", "2 l Harboe", shelf) == "water"
    assert kind("Hyldeblomstbrus", "1.5 l", "Drikkevarer > Sodavand") == "soda"


@pytest.mark.parametrize(
    ("name", "size", "category"),
    [
        ("Appelsiner til Juice øko.", "2 kg", "Grønt"),
        ("Kylling i cola", "500 g", "Køl"),
        ("Coca-Cola", "0,5 l", "Køl"),
        ("Juicy burgerbøf", "0,5 kg", "Køl"),
        ("Smoothie m. æblejuice og havre", "0,25 l", "Køl"),
        ("Gløgg m. rødvin", "0,75 l", "VIN"),
        ("Vandmelonbrød", "300 g", "Drikke"),
    ],
)
def test_the_new_shelves_make_nothing_else_a_drink(name, size, category):
    assert kind(name, size, category) is None


@pytest.mark.parametrize(
    ("name", "size", "category"),
    [
        ("Ribbensteg i æblemost", "0,5 l", "Køl"),
        ("Frikadeller æblemost", "0,5 l", "Køl"),
        ("Dressing med appelsinjuice", "0,5 l", "Køl"),
        ("Frokostpakke m. juice", "0,5 l", "Køl"),
        ("Juice og sandwich", "0,5 l", "Køl"),
        ("Boost juice fuldkorn", "0,5 l", "Køl"),
        ("Appelsinjuice m. byg", "0,5 l", "Køl"),
        ("Juice med maltekstrakt", "0,5 l", "Køl"),
        ("Havrejuice", "0,5 l", "Køl"),
        ("Æblemost øl", "0,5 l", "Køl"),
        ("Glögg hvid", "0,75 l / rødvin", "VIN"),
        ("Maltvin", "0,75 l / rødvin", "VIN"),
        ("Gavekurv", "0,75 l / rødvin", "VIN"),
        ("Hugo spritz mousserende", "0,75 l", "VIN"),
        ("Vand m. malt", "0,5 l", "Drikkevarer > Vand & danskvand"),
        ("Vand m. havre", "0,5 l", "Drikkevarer > Vand & danskvand"),
        ("Vand med øl", "0,5 l", "Drikkevarer > Vand & danskvand"),
        ("Vand og kiks", "0,5 l", "Drikke"),
    ],
)
def test_the_new_shelves_call_nothing_doubtful_gluten_free(name, size, category):
    product = {"name": name, "size": size, "category": category}
    assert classify_product(product).status != "safe"


@pytest.mark.parametrize(
    ("name", "size", "category"),
    [
        ("Appelsinjuice", "0,85 l", "Køl"),
        ("Santa Rita 120 Cabernet", "0,75 l / rødvin", "VIN"),
        ("Vand m. brus citrus", "2 l Harboe", "Drikkevarer > Vand & danskvand"),
    ],
)
def test_the_label_weighs_more_than_the_shelf(name, size, category):
    product = {"name": name, "size": size, "category": category}
    assert classify_product(product).status == "safe"
    assert classify_product({**product, "declaration": "Vand, BYGMALT."}).status == "contains"
