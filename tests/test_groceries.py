"""Everyday goods beside the meal plan. Always against the demo store, never a real one."""

import gzip
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from madplan import groceries as g
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.gluten import classify
from madplan.matching import same_grocery
from madplan.profile import Profile
from madplan.stores import StoreError


@pytest.fixture
def world(tmp_path):
    gw = DemoGateway()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        c.gw, c.data = gw, tmp_path
        yield c


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def make_plan(c, weeks=1, **more):
    today = date.today()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=weeks)
    return ok(c.post("/plans", json={"seed": 1, "week_start": monday.isoformat(), **more}))["id"]


def add(c, name, plan=None, **more):
    return ok(c.post("/groceries", json={"name": name, "plan_id": plan, **more}))


def line_of(comparison, name, store="nemlig"):
    quote = next(q for q in comparison["stores"] if q["store"] == store)
    return next(ln for ln in quote["lines"] if ln["grocery"] and ln["item"].startswith(name))


def product(name, pid="1", price="10", **more):
    return {"id": pid, "name": name, "price": price, "available": True, **more}


def pick(query, products, profile=None, **more):
    item = g.Grocery(name=query, query=query, **more)
    return g.choose(item, "nemlig", products, profile or Profile())


# Matching and gluten ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("wanted", "name", "fits"),
    [
        ("mælk", "Letmælk 1,5%", True),
        ("mælk", "Kokosmælk", False),
        ("letmælk", "Minimælk", False),
        ("kaffe", "MØRKRISTET KAFFE", True),
        ("kaffe", "Kaffefiltre 1x4", False),
        ("sukker", "Rørsukker", True),
        ("smør", "Jordnøddesmør", False),
        ("olie", "Tun i olie", False),
        ("toiletpapir", "Lambi Toiletpapir 3-lags", True),
    ],
)
def test_same_grocery(wanted, name, fits):
    assert same_grocery(wanted, name) is fits


@pytest.mark.parametrize(
    ("name", "category", "free"),
    [
        ("Toiletpapir 3-lags", None, True),
        ("Neutral shampoo", None, True),
        ("Opvasketabs all in one", None, True),
        ("Ukendt ting", "Husholdning", True),
        ("Balsamico", None, False),
        ("Husholdningseddike", "Husholdning", False),
        ("Vitamin C", "Personlig pleje", False),
        ("Proteinbar", "Personlig pleje > Helse", False),
        ("Kaffe", None, False),
    ],
)
def test_only_what_is_surely_not_food_skips_the_gluten_check(name, category, free):
    assert g.not_food(name, category) is free


def test_soap_with_lemon_is_never_a_lemon():
    found = [product("Opvaskemiddel citron", price="5", category="Husholdning")]
    assert pick("citron", found).status == "mangler"


def test_flour_with_gluten_is_never_chosen():
    line = pick("mel", [product("Hvedemel"), product("Mel", "2")])
    assert line.status == "ikke_glutenfri" and line.product is None


def test_a_chosen_product_is_still_checked_and_never_swapped():
    beer = g.Pin(id="1", name="Pilsner øl")
    found = [product("Pilsner øl"), product("Glutenfri øl", "2")]
    assert pick("øl", found, pins={"nemlig": beer}).status == "ikke_glutenfri"
    gone = pick("øl", found[1:], pins={"nemlig": beer})
    assert gone.status == "mangler" and gone.product is None


def test_unknown_food_needs_a_look_at_the_label_and_approval_counts():
    line = pick("kaffe", [product("Kaffe")])
    assert line.status == "tjek" and line.product.check == "uncertain"
    profile = Profile(approved_products=[{"store": "nemlig", "product_id": "1", "name": "Kaffe"}])
    assert pick("kaffe", [product("Kaffe")], profile).status == "ok"


def test_allergy_friendly_first_for_the_home_and_nothing_claimed():
    found = [
        product("Toiletpapir", price="20", brand="Lambi"),
        product("Toiletpapir", "2", "40", brand="Neutral"),
    ]
    line = pick("toiletpapir", found)
    assert line.status == "ok" and line.product.id == "2" and line.gluten is None
    assert line.product.allergy == "Mærke: Neutral"
    assert pick("toiletpapir", found[:1]).product.allergy is None


def test_best_unit_price_but_not_the_giant_pack():
    found = [
        product("Sukker", "1", "15", unit_price="15"),
        product("Sukker", "2", "12", unit_price="24"),
        product("Sukker", "3", "250", unit_price="10"),
    ]
    assert pick("sukker", found).product.id == "1"


def test_carrots_are_a_bag_and_not_one_loose_carrot():
    loose = product("Gulerødder", "1", "1.13", size="0,08 kg", unit_price="14")
    bag = product("Gulerødder", "2", "15", size="1 kg", unit_price="15")
    assert pick("gulerødder", [loose, bag]).product.id == "2"
    assert pick("gulerødder", [loose]).product.id == "1"  # better than nothing


def test_one_loose_apple_before_a_jar_with_apple_in_its_name():
    jar = product("HYBEN ÆBLE", "1", "15.95", size="400 g", category="Kolonial")
    apple = product("ROYAL GALA ÆBLER", "2", "2.50", size="1 STK", category="Frugt & grønt")
    assert pick("æbler", [jar, apple]).product.id == "2"


def test_multi_buy_counts():
    line = pick("smør", [product("Smør", price="20", offer_text="2 for 30")], quantity=3)
    assert line.product.line_total == Decimal("50.00")


# The list -----------------------------------------------------------------------------------


def test_goods_count_in_list_price_and_cart(world):
    plan = make_plan(world)
    before = ok(world.post(f"/plans/{plan}/compare"))
    view = add(world, "toiletpapir", plan, quantity=2)
    assert [i["name"] for i in view["items"]] == ["toiletpapir"]
    after = ok(world.post(f"/groceries/prices?plan_id={plan}"))
    for old, new in zip(before["stores"], after["stores"], strict=True):
        line = line_of(after, "toiletpapir", new["store"])
        extra = Decimal(line["product"]["line_total"])
        assert Decimal(new["total"]) == Decimal(old["total"]) + extra > Decimal(old["total"])
    assert ok(world.get(f"/plans/{plan}/compare")) == after

    pid = line_of(after, "toiletpapir")["product"]["id"]
    body = {"store": "nemlig", "confirm": True}
    assert ok(world.post(f"/plans/{plan}/checkout", json=body))["added"][pid] == 2
    assert world.gw.carts["nemlig"][pid] == 2
    seen = ok(world.post(f"/plans/{plan}/checkout/check"))
    assert seen["status"] == "filled"
    del world.gw.carts["nemlig"][pid]  # the cart check knows the goods by name
    assert ok(world.post(f"/plans/{plan}/checkout/check"))["missing"] == [
        "Toiletpapir ekstra blødt"
    ]


def test_a_filled_cart_is_out_of_date_after_a_change_and_filling_again_fixes_it(world):
    plan = make_plan(world)
    ok(world.post(f"/plans/{plan}/compare"))
    body = {"store": "nemlig", "confirm": True}
    ok(world.post(f"/plans/{plan}/checkout", json=body))
    assert ok(world.get(f"/groceries?plan_id={plan}"))["cart_outdated"] is False
    view = add(world, "toiletpapir", plan)
    assert view["cart_outdated"] is True
    # Not priced yet: the checkout finds it itself.
    added = ok(world.post(f"/plans/{plan}/checkout", json=body))["added"]
    pid = next(p for p in added if "toiletpapir" in p)
    assert world.gw.carts["nemlig"][pid] == 1
    assert ok(world.get(f"/groceries?plan_id={plan}"))["cart_outdated"] is False

    view = ok(world.delete(f"/groceries/{view['items'][0]['id']}?plan_id={plan}"))
    assert view["items"] == [] and view["cart_outdated"] is True
    ok(world.post(f"/plans/{plan}/checkout", json=body))
    assert pid not in world.gw.carts["nemlig"]


def test_food_that_needs_a_check_is_not_put_in_the_cart(world):
    plan = make_plan(world)
    add(world, "kaffe", plan)
    comparison = ok(world.post(f"/plans/{plan}/compare"))
    line = line_of(comparison, "kaffe")
    assert line["status"] == "tjek"
    res = ok(world.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True}))
    assert line["product"]["id"] not in res["added"] and "kaffe 1 stk" in res["skipped"]


def test_bread_is_found_gluten_free(world):
    plan = make_plan(world)
    view = add(world, "rugbrød", plan)
    assert view["items"][0]["gluten"]["status"] == "contains"
    line = line_of(ok(world.post(f"/plans/{plan}/compare")), "rugbrød")
    assert line["status"] == "ok" and line["product"]["name"] == "Glutenfri rugbrød"


def test_search_hides_gluten_and_a_product_with_gluten_is_refused(world):
    found = ok(world.get("/groceries/search?q=rugbrød"))
    assert {p["name"] for p in found["products"]} == {"Glutenfri rugbrød"} and found["hidden"]
    bad = {"name": "rugbrød", "product": {"store": "nemlig", "id": "x", "name": "Rugbrød"}}
    assert world.post("/groceries", json=bad).status_code == 422
    assert world.get("/groceries/search?q=a").status_code == 422


def test_the_same_good_twice_is_one_line_and_the_plans_milk_is_shown(world):
    plan = make_plan(world)
    lines = ok(world.get(f"/plans/{plan}/shopping-list"))["items"]
    name = next(i["name"] for i in lines if i["gluten"]["status"] == "safe")
    add(world, name, plan)
    view = add(world, name.upper(), plan)
    assert len(view["items"]) == 1 and view["items"][0]["quantity"] == 2
    assert view["items"][0]["in_plan"]["used_in"] and not view["items"][0]["double_ok"]
    gid = view["items"][0]["id"]
    view = ok(world.patch(f"/groceries/{gid}", json={"plan_id": plan, "double_ok": True}))
    assert view["items"][0]["double_ok"]


def test_chosen_product_is_used_in_its_store_and_remembered(world):
    plan = make_plan(world)
    chosen = {"store": "nemlig", "id": "nemlig-toiletpapir-0", "name": "Toiletpapir 3-lags"}
    view = add(world, "toiletpapir", plan, product=chosen)
    comparison = ok(world.post(f"/plans/{plan}/compare"))
    assert line_of(comparison, "toiletpapir")["product"]["id"] == "nemlig-toiletpapir-0"
    other = line_of(comparison, "toiletpapir", "bilkatogo")
    assert other["product"]["id"] == "bilkatogo-toiletpapir-1"
    ok(world.delete(f"/groceries/{view['items'][0]['id']}?plan_id={plan}"))
    again = add(world, "toiletpapir", plan)
    assert again["items"][0]["pins"]["nemlig"]["id"] == "nemlig-toiletpapir-0"


def test_every_week_and_waiting_goods(world):
    view = add(world, "kaffe")  # no plan yet: it waits
    assert view["plan_id"] is None and len(view["items"]) == 1
    regular = view["regulars"][0]["id"]
    ok(world.put(f"/groceries/regulars/{regular}", json={"weekly": True}))

    first = make_plan(world)
    view = ok(world.get(f"/groceries?plan_id={first}"))
    assert [(i["name"], i["quantity"]) for i in view["items"]] == [("kaffe", 1)]  # not twice
    ok(world.delete(f"/groceries/{view['items'][0]['id']}?plan_id={first}"))
    again = make_plan(world)  # a new plan for the same week: what they took off stays off
    assert ok(world.get(f"/groceries?plan_id={again}"))["items"] == []

    ok(world.put(f"/plans/{again}/purchase", json={}))
    assert add(world, "sukker", again)["plan_id"] is None  # bought: goes with the next one
    second = make_plan(world, weeks=2)
    view = ok(world.get(f"/groceries?plan_id={second}"))
    assert [i["name"] for i in view["items"]] == ["kaffe", "sukker"]
    assert ok(world.get(f"/groceries?plan_id={again}"))["plan_id"] == second

    ok(world.delete(f"/groceries/regulars/{regular}"))
    assert "kaffe" not in [r["name"] for r in ok(world.get("/groceries"))["regulars"]]


def test_a_store_that_does_not_answer_is_asked_again(world):
    plan = make_plan(world)
    ok(world.post(f"/plans/{plan}/compare"))
    add(world, "toiletpapir", plan)
    real = world.gw._search_products

    def broken(*_, **__):
        raise StoreError("nede")

    world.gw._search_products = broken
    line = line_of(ok(world.post(f"/groceries/prices?plan_id={plan}")), "toiletpapir")
    assert line["status"] == "mangler" and "svarede ikke" in line["note"]
    world.gw._search_products = real
    line = line_of(ok(world.post(f"/groceries/prices?plan_id={plan}")), "toiletpapir")
    assert line["status"] == "ok"


def test_limits_and_unknown_ids(world):
    assert world.post("/groceries", json={"name": "  "}).status_code == 422
    assert world.post("/groceries", json={"name": "te", "quantity": 0}).status_code == 422
    assert world.post("/groceries", json={"name": "te", "quantity": 500}).status_code == 422
    assert world.delete("/groceries/findes-ikke").status_code == 404
    assert world.get("/groceries", headers={"Authorization": "Bearer x"}).status_code == 401


def test_regulars_never_grow_without_end():
    book = g.GroceryBook()
    for n in range(g.MAX_REGULARS + 5):
        book.add(None, g.Grocery(name=f"vare {n}", query="vare"))
    assert len(book.regulars) == g.MAX_REGULARS
    assert book.regular(f"vare {g.MAX_REGULARS + 4}")


# Real names from the stores, and the mistakes they led to -------------------------------------


@pytest.mark.parametrize(
    ("wanted", "name", "details", "fits"),
    [
        ("toiletpapir", "Toiletpapir", "8 rl. / Comfort / Lotus", True),
        ("toiletpapir", "Fugtigt toiletpapir", "42 stk.", False),
        ("toiletpapir", "Toiletpapir", "42 stk. / fugtigt / Lotus", False),
        ("toiletpapir", "Vådt toiletpapir", None, False),
        ("fugtigt toiletpapir", "Fugtigt toiletpapir", "42 stk.", True),
        ("opvasketabs", "Maskinopvask (tabs)", "44 stk. / Neophos", True),
        ("opvasketabs", "Opvasketabletter", None, True),
        ("opvasketabs", "Maskinopvask (afspænding)", None, False),
        ("opvasketabs", "Maskinopvask (salt)", None, False),
        ("vaskemiddel", "Vaskemiddel til kulørt vask", "1,75 l / Neutral", True),
        ("vaskemiddel", "Opvaskemiddel", None, False),
        ("opvaskemiddel", "Opvaskemiddel", None, True),
        ("køkkenrulle", "Køkkenrulle", "4 rl. / Premium / Lotus", True),
        ("køkkenrulle", "Køkkenrulleholder", None, False),
        ("håndsæbe", "Håndsæbe (flydende)", "0,25 l / sensitive skin / Neutral", True),
        ("letmælk", "Letmælk 25% jersey øko.", "1 l / Naturmælk", True),
        ("smør", "Smør øko.", "200 g / Arla ØKO", True),
        ("æg", "Frilandsæg str. S/M/L", "10 stk. / Danæg", True),
        ("æg", "Kogte æg", None, False),
        ("sukker", "Flødeskum", "250 g / uden tilsat sukker", False),
        ("sukker", "Tuborg Squash Sukkerfri", None, False),
        ("sukker", "Vanillesukker", None, False),
        ("sukker", "Vaniljesukker", None, False),
        ("sukker", "RØDBEDER U/SUKKER", "370 GR. SAMSØ", False),
        ("sukker", "COLA NUL SUKKER", None, False),
        ("sukker", "Rørsukker øko.", "1 kg", True),
        ("toiletpapir", "TOILETPAPIR", "42 STK. LOTUS FUGTIGT SENSITIVE", False),
        ("vaskemiddel", "FLYDENDE VASK", "1 LTR. REMA 1000 PARFUMEFRI KULØRT", True),
        ("æg", "ÆG & BACON SANDWICH", None, False),
        ("salt", "HJORTETAKSALT", None, False),
        ("salt", "Fint salt", None, True),
        ("salt", "Croutoner m. havsalt", None, False),
        ("salt", "Popcorn salt", None, False),
        ("olie", "Ekstra jomfru olivenolie", "1 l / koldpresset", True),
        ("olie", "Babyolie", None, False),
        ("kaffe", "Qualita Rossa", "340 g / malet kaffe / Lavazza", True),
        ("kaffe", "Qualità Oro", "10 kaffekapsler / intensitet 8 / Lavazza", False),
    ],
)
def test_common_goods(wanted, name, details, fits):
    assert same_grocery(wanted, name, details) is fits


def test_an_ordinary_product_before_a_refill_or_one_for_babies():
    found = [
        product("Shampoo og bad (baby)", "1", "10", size="0,25 l / Neutral"),
        product("Shampoo (normalt hår)", "2", "30", size="0,25 l / Lux"),
        product("Shampoo (normalt hår)", "3", "40", size="0,25 l / Neutral"),
    ]
    assert pick("shampoo", found).product.id == "3"
    assert pick("baby shampoo", found).product.id == "1"


def test_unit_prices_of_different_kinds_are_not_compared():
    found = [
        product("Håndsæbe", "1", "20", unit_price="2", unit="stk"),
        product("Håndsæbe", "2", "13", unit_price="52", unit="l"),
    ]
    assert pick("håndsæbe", found).product.id == "2"


def test_searches_again_under_the_stores_own_word(world):
    asked = []

    def shop(query, stores, limit=10):
        asked.append(query)
        tabs = product("Maskinopvask (tabs)", size="44 stk. / Neophos")
        return {s: [tabs] if query == "maskinopvask" else [] for s in stores}

    world.gw._search_products = shop
    assert ok(world.get("/groceries/search?q=opvasketabs"))["products"]
    plan = make_plan(world)
    add(world, "opvasketabs", plan)
    line = line_of(ok(world.post(f"/plans/{plan}/compare")), "opvasketabs")
    assert line["status"] == "ok" and line["product"]["name"] == "Maskinopvask (tabs)"
    assert asked.count("opvasketabs") == 2 and "opvasketabletter" not in asked


def test_ground_coffee_before_whole_beans():
    found = [
        product("Hele bønner øko", "1", "139", unit_price="139", unit="kg"),
        product("Original formalet kaffe", "2", "30", unit_price="75", unit="kg"),
        product("Instant kaffe", "3", "32", unit_price="320", unit="kg"),
    ]
    assert pick("kaffe", found).product.id == "2"
    assert pick("hele bønner", found).product.id == "1"


def test_salted_butter_is_plain_butter_but_not_other_salted_food():
    assert pick("smør", [product("Smør (saltet)")]).status == "ok"
    assert pick("smør", [product("Saltet smør med hvidløg")]).status != "ok"
    assert classify("Saltet kød").status == "uncertain"


def test_garlic_butter_is_never_put_in_the_cart_unseen():
    line = pick("hvidløgssmør", [product("Hvidløgssmør")])
    assert line.status == "tjek" and line.product.check == "uncertain"
    assert not same_grocery("smør", "Hvidløgssmør")


def test_prices_saved_under_a_looser_gluten_check_are_found_again(world):
    plan = make_plan(world)
    ok(world.post(f"/plans/{plan}/compare"))
    path = next((world.data / "comparisons").glob("*.json.gz"))
    saved = gzip.decompress(path.read_bytes()).decode()
    path.write_bytes(gzip.compress(re.sub(r'("product":\{"id":"[^"]+","name":)"[^"]+"',
                           r'\1"Hvidløgssmør"', saved).encode()))  # fmt: skip
    assert world.get(f"/plans/{plan}/compare").status_code == 404
    body = {"store": "nemlig", "confirm": True}
    assert world.post(f"/plans/{plan}/checkout", json=body).status_code == 409
    assert world.gw.carts["nemlig"] == {}


def test_looks_for_ground_coffee_when_only_beans_are_found(world):
    beans = product("Kaffe øko.", "1", size="400 g / hele bønner / nemlig basic")
    ground = product("Qualita Rossa", "2", "63", size="340 g / malet kaffe / Lavazza")
    world.gw._search_products = lambda query, stores, limit=10: {
        s: [ground] if query == "malet kaffe" else [beans] for s in stores
    }
    plan = make_plan(world)
    add(world, "kaffe", plan)
    line = line_of(ok(world.post(f"/plans/{plan}/compare")), "kaffe")
    assert line["product"]["name"] == "Qualita Rossa"
    names = [p["name"] for p in ok(world.get("/groceries/search?q=kaffe"))["products"]]
    assert names[0] == "Qualita Rossa" and "Kaffe øko." in names


async def test_a_compound_the_store_does_not_know_is_asked_for_as_two_words():
    asked = []

    class Store:
        async def call(self, tool, arguments):
            asked.append(arguments["query"])
            ham = {"id": "1", "name": "Kyllingebryst i skiver", "price": "20", "available": True}
            return {"nemlig": [ham] if arguments["query"] == "kyllinge pålæg" else []}

    found = await g.search(Store(), "kyllingepålæg", ["nemlig"], Profile())
    assert asked == ["kyllingepålæg", "kyllinge pålæg"]
    assert [p.name for p in found.products] == ["Kyllingebryst i skiver"]
