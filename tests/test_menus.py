"""Drikkevarer, Dagligvarer, Færdigretter, Sødt og salt and Baby og barn from the night's catalogue. Never a real store."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from madplan import fields, menus
from madplan.api import create_app
from madplan.catalogue import Catalogue, Product, from_nemlig
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.gluten import classify
from madplan.groceries import Regular
from madplan.offers import OfferProduct
from madplan.profile import Member, Profile

DRINK = "Drikkevarer"
SNACKS = "Chips, slik og snacks"
SHELF = {
    "ipa": f"{DRINK} > Oel > Lyse-ale-ipa", "pils": f"{DRINK} > Oel > Pilsner-og-lager",
    "soda": f"{DRINK} > Sodavand > Cola",
}  # fmt: skip


def product(pid, name, price="20.00", **more):
    return Product("nemlig", pid, name, price, **{"size": "0,50 l", "category": DRINK, **more})


GOODS = [
    product("1", "Mosaic IPA (dåse)", place=SHELF["ipa"]),
    product("2", "American Ale glutenfri IPA", place=SHELF["ipa"], labels=("Glutenfri",)),
    product("3", "Carlsberg Pilsner", place=SHELF["pils"], before_price="30.00", offer_text="Tilbud"),
    product("4", "Peach & Harmony", place=SHELF["ipa"]),  # nothing says that it is beer but the shelf
    product("5", "Coca-Cola", place=SHELF["soda"], size="1,50 l"),
    product("6", "Coca-Cola Zero", "10.00", place=SHELF["soda"], size="1,50 l", before_price="20.00",
            offer_text="Tilbud, før 20 kr"),
    product("7", "Pepsi Max", "10.00", place=SHELF["soda"], offer_text="2 stk. 18,-"),
    product("8", "Gave-cola", "0.00", place=SHELF["soda"], before_price="9.00", offer_text="Tilbud"),
    product("20", "Rapsolie", size="1 l", category="Ris, pasta og konserves"),
    product("21", "Lasagne", size="400 g", category="Færdig mad", place="Færdig mad > Middagsretter"),
    product("22", "Glutenfri lasagne", size="400 g", category="Færdig mad",
            place="Færdig mad > Middagsretter", labels=("Glutenfri",)),
    product("30", "Vingummi", size="300 g", category=SNACKS, place=f"{SNACKS} > Slik > Vingummi",
            before_price="30.00", offer_text="Tilbud"),
    product("31", "Digestive", size="400 g", category="Brød, kiks og kager",
            place="Brød, kiks og kager > Kiks-muslibarer-og-frugtstaenger > Chokolade-og-soede-kiks"),
    product("32", "Lakrids", size="100 g", category=SNACKS, place=f"{SNACKS} > Slik > Lakrids"),
]  # fmt: skip


@pytest.fixture
def goods(tmp_path):
    found = Catalogue(tmp_path / "c.sqlite")
    found.replace("nemlig", GOODS)
    found.put_lists("nemlig", {"21": ("Vand, HVEDEMEL, oksekød", False)})
    return found


@pytest.fixture
def client(tmp_path, goods):
    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods
    )
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def show(goods, menu, *on, profile=None):
    return menus.show(goods, profile or Profile(), menu, "nemlig", on)


def names_of(products):
    return [p["name"] for p in products]


def names(products):
    return [p.name for p in products]


ORDINARY = Profile(members=[Member(name="A")], ordinary_goods=True)


# Gluten -------------------------------------------------------------------------------------


def test_beer_alone_shows_only_what_they_can_drink(goods):
    for on in ("ol", "ol-glutenfri"):
        found = show(goods, "drikkevarer", on)
        assert names(found.products) == ["American Ale glutenfri IPA"]
        assert found.with_gluten == [] and found.hidden == 3


def test_a_kind_of_beer_shows_the_ordinary_ones_apart(goods):
    found = show(goods, "drikkevarer", "ol-ipa")
    assert names(found.products) == ["American Ale glutenfri IPA"]
    assert names(found.with_gluten) == ["Mosaic IPA (dåse)"]
    # The unknown one is neither called gluten-free nor beer with gluten.
    assert found.hidden == 1


def test_offers_never_show_beer_with_gluten(goods):
    found = show(goods, "drikkevarer")
    assert names(found.products) == ["Coca-Cola Zero"] and found.with_gluten == []


def test_a_household_that_eats_gluten_sees_all_beer(goods):
    found = show(goods, "drikkevarer", "ol", profile=ORDINARY)
    assert len(found.products) == 4 and found.with_gluten == []
    assert names(show(goods, "drikkevarer", "ol-glutenfri", profile=ORDINARY).products) == [
        "American Ale glutenfri IPA"
    ]


def test_a_ready_meal_with_gluten_is_never_shown(goods):
    found = show(goods, "faerdigretter", "ret-middag")
    assert names(found.products) == ["Glutenfri lasagne"]
    assert found.hidden == 1 and found.with_gluten == []


def test_another_allergy_hides_the_product(goods):
    asked = Profile(members=[Member(name="A", celiac=True, allergies=["sulfitter"])])
    goods.put_lists("nemlig", {"5": ("Vand, sukker, SULFIT", False)})
    assert "Coca-Cola" not in names(show(goods, "drikkevarer", "sodavand", profile=asked).products)


# The order, and hearts ----------------------------------------------------------------------


def test_offers_first_and_nothing_that_costs_nothing(goods):
    # "2 stk. 18,-" at nemlig is a price for buying more, not an offer.
    assert names(show(goods, "drikkevarer", "sodavand").products) == [
        "Coca-Cola Zero", "Coca-Cola", "Pepsi Max",
    ]  # fmt: skip


def heart(client, pid, name, good):
    return client.post("/profile/favourite-products", json={
        "good": good, "heart": True, "product": {"store": "nemlig", "id": pid, "name": name},
    })  # fmt: skip


def test_a_heart_puts_exactly_that_product_first(client):
    ask = "/menus/drikkevarer?store=nemlig&on=sodavand"
    ok(heart(client, "7", "Pepsi Max", "Pepsi Max 0,50 l"))
    ok(heart(client, "5", "Coca-Cola", "Coca-Cola 1,50 l"))
    twice = ok(heart(client, "5", "Coca-Cola", "Coca-Cola 1,50 l"))
    assert len(twice["favourite_products"]) == 2
    products = ok(client.get(ask))["products"]
    assert [bool(p["favourite"]) for p in products] == [True, True, False]
    client.delete(f"/profile/favourite-products/{products[0]['favourite']}")
    assert [bool(p["favourite"]) for p in ok(client.get(ask))["products"]] == [True, False, False]


def test_beer_with_gluten_cannot_be_a_favourite(client):
    assert heart(client, "1", "Mosaic IPA (dåse)", "Mosaic IPA").status_code == 422


def test_two_products_with_one_name_are_two_lines(client):
    def add(pid):
        return ok(client.post("/groceries", json={
            "name": "Cola 1,5 l", "apart": True,
            "product": {"store": "nemlig", "id": pid, "name": "Cola"},
        }))["items"]  # fmt: skip

    add("5"), add("6")
    assert [(i["name"], i["quantity"]) for i in add("6")] == [
        ("Cola 1,5 l", 1),
        ("Cola 1,5 l 2", 2),
    ]


# The staples of the recipes -----------------------------------------------------------------


def test_staples_are_the_names_from_the_recipes_and_their_own(goods):
    profile = Profile(pantry=["salt", "Trøffelolie"], never_buy=["kanel"])
    found = {
        s.name: s.product for s in show(goods, "dagligvarer", "basisvarer", profile=profile).staples
    }
    assert {"Salt", "Rapsolie", "Spidskommen", "Trøffelolie"} <= set(found)
    assert found["Rapsolie"].id == "20" and found["Salt"] is None
    assert "Kanel" not in found and "Karry (ren krydderiblanding)" not in found


# The API ------------------------------------------------------------------------------------


def test_only_known_menus_stores_and_fields(client):
    assert client.get("/menus/alt?store=nemlig").status_code == 422
    assert client.get("/menus/drikkevarer?store=rema1000").status_code == 422  # not one of theirs
    odd = ok(client.get("/menus/drikkevarer", params={"store": "nemlig", "on": "x,' OR 1=1"}))
    assert [p["name"] for p in odd["products"]] == ["Coca-Cola Zero"]  # as with none turned on
    shown = ok(client.get("/menus"))
    assert list(shown) == ["drikkevarer", "dagligvarer", "faerdigretter", "soedtogsalt", "boern"]
    assert [k["name"] for k in shown["drikkevarer"][0]["kinds"]][:3] == [
        "Glutenfri øl",
        "Pilsner",
        "IPA",
    ]


# Sødt og salt -------------------------------------------------------------------------------


def test_sweets_are_checked_for_gluten_like_the_rest(goods):
    goods.put_lists("nemlig", {
        "30": ("Sukker, HVEDESTIVELSE, gelatine", False), "31": ("HVEDEMEL, sukker", False),
        "32": ("Sukker, majsstivelse, lakrids", False),
    })  # fmt: skip
    slik = show(goods, "soedtogsalt", "guf-slik")
    assert names(slik.products) == ["Lakrids"] and slik.hidden == 1
    assert slik.products[0].gluten.status == "safe"
    assert show(goods, "soedtogsalt", "guf-kager").products == []


def test_sweets_that_nobody_has_read_are_not_called_fine(goods):
    assert [p.gluten.status for p in show(goods, "soedtogsalt", "guf-slik").products] == [
        "uncertain"
    ] * 2


def test_sweets_stand_in_one_menu_only(goods):
    assert names(show(goods, "soedtogsalt").products) == ["Vingummi"]
    assert "Vingummi" not in names(show(goods, "dagligvarer").products)


def test_a_hidden_menu_is_neither_shown_nor_suggested(client):
    asked = "/menus/soedtogsalt?store=nemlig"
    for name, pid in (("Vingummi", "30"), ("Kaffe", None), ("Lakrids", None)):
        body = {"name": name, "query": name}
        if pid:
            body["product"] = {"store": "nemlig", "id": pid, "name": name}
        ok(client.post("/groceries", json=body))
    ok(client.get(asked))
    before = ok(client.get("/profile"))
    assert before["hide_treats"] is False
    ok(client.patch("/profile", json={"before": before, "after": {**before, "hide_treats": True}}))
    assert client.get(asked).status_code == 404
    found = ok(client.get("/products?q=vingummi&store=nemlig"))["products"]
    assert names_of(found) == ["Vingummi"]  # they can still search
    assert len(ok(client.get("/groceries"))["items"]) == 3  # what is on the list stays there


def test_what_counts_as_sweets_among_offers_and_goods(goods):
    def offer(pid, name, **more):
        return OfferProduct(
            store="nemlig", id=pid, name=name, price=10, gluten=classify(name), **more
        )

    offers = [offer("30", "Uden navn"), offer("x", "Vaniljeis", aisle="frost"),
              offer("20", "Rapsolie"), offer("y", "Rosenkål", aisle="frost")]  # fmt: skip
    assert menus.treats(goods, offers) == {("nemlig", "30"), ("nemlig", "x")}
    assert menus.treats(None, offers) == {("nemlig", "x")}

    def good(name, pid=None):
        pins = {"nemlig": {"id": pid, "name": name}} if pid else {}
        return Regular(name=name, query=name, pins=pins)

    bought = [good("Chips"), good("Kaffe"), good("Min favorit", "30"), good("Slikolie", "20")]
    assert menus.treat_goods(goods, bought) == {bought[0].id, bought[2].id}


def found_in_menu(goods, menu, query, *on, profile=None):
    return menus.show(goods, profile or Profile(), menu, "nemlig", on, 0, query)


def test_a_menu_searches_only_its_own_goods(goods):
    assert names(found_in_menu(goods, "faerdigretter", "glutenfri").products) == [
        "Glutenfri lasagne"
    ]
    assert names(found_in_menu(goods, "drikkevarer", "glutenfri").products) == [
        "American Ale glutenfri IPA"
    ]
    # Also what is not on offer, and what has the word first.
    assert names(found_in_menu(goods, "drikkevarer", "cola").products)[:2] == [
        "Coca-Cola Zero",
        "Coca-Cola",
    ]
    assert found_in_menu(goods, "soedtogsalt", "cola").products == []
    assert found_in_menu(goods, "drikkevarer", "cola", "ol").products == []


def test_a_search_never_loosens_the_gluten_check(goods):
    lasagne = found_in_menu(goods, "faerdigretter", "lasagne")
    assert names(lasagne.products) == ["Glutenfri lasagne"] and lasagne.hidden == 1
    beer = found_in_menu(goods, "drikkevarer", "carlsberg")
    assert beer.products == [] and beer.with_gluten == [] and beer.hidden == 1
    beer = found_in_menu(goods, "drikkevarer", "carlsberg", "ol-pilsner")
    assert beer.products == [] and names(beer.with_gluten) == ["Carlsberg Pilsner"]


def test_a_search_in_the_daily_goods_has_the_staples_too(goods):
    assert [s.name for s in found_in_menu(goods, "dagligvarer", "rapsolie").staples] == ["Rapsolie"]
    assert found_in_menu(goods, "drikkevarer", "rapsolie").staples == []


def test_a_search_goes_through_the_app(client):
    found = ok(client.get("/menus/drikkevarer?store=nemlig&q=cola"))
    assert "Coca-Cola" in names_of(found["products"])
    assert client.get(f"/menus/drikkevarer?store=nemlig&q={'a' * 61}").status_code == 422


# Sorting ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "details", "category", "place", "expected"),
    [
        ("Guinness (dåse)", "0,44 l", DRINK, "Drikkevarer > Oel > Porter-og-stout", {"ol", "ol-stout"}),
        ("Tuborg Classic", "0.33 l", "Drikkevarer > Øl > Pilsnere", None, {"ol", "ol-pilsner"}),
        ("TUBORG NUL 0,0%", "33 CL", DRINK, None, {"ol", "ol-alkoholfri"}),
        ("COCA COLA ZERO", "1.5 LTR", DRINK, None, {"sodavand", "sodavand-cola", "sodavand-sukkerfri"}),
        ("THE ZIN 12%", "75 CL. PRIMITIVO", DRINK, None, {"vin"}),
        ("Kaffebønner", "400 g", DRINK, "Drikkevarer > Kaffe > Kaffeboenner", {"kaffe"}),
        ("LASAGNE", "400 GR.", "Frost", None, {"ret-middag"}),
        ("LASAGNEPLADER", "250 GR.", "Køl", None, {"palaeg"}),
        ("PEPPERONI PIZZA", "340 GR.", "Frost", None, {"ret-pizza"}),
        ("ÆRTER", "450 GR.", "Frost", None, {"frost"}),
        ("OPVASKETABS", "40 STK", "Husholdning", None, {"vask"}),
        ("KARKLUDE", "3 STK", "Husholdning", None, {"rengoring"}),
        ("TOILETPAPIR", "8 RL", "Husholdning", None, {"husholdning"}),
        ("HUNDEMAD M/OKSE", "1 KG", "Husholdning", None, {"dyr"}),
        ("Chips m. salt", "200 g", SNACKS, f"{SNACKS} > Chips-snacks-og-noedder > Chips", {"guf-chips"}),
        ("Cashewnødder", "200 g", SNACKS, f"{SNACKS} > Chips-snacks-og-noedder > Noedder", {"guf-noedder"}),
        ("Vaniljeis", "1 l", "Frost", "Frost > Is > Is-i-baeger-og-boette", {"guf-is"}),
        ("Isterninger", "2 kg", "Frost", "Frost > Is > Isterninger", {"frost"}),
        ("VANILJE FLØDEIS", "1 LTR", "Frost", None, {"guf-is"}),
        ("MÆLKECHOKOLADE", "100 GR", "Slik", None, {"guf-chokolade"}),
        ("LAKRIDS TWIST", "300 GR", "Slik", None, {"guf-slik"}),
        ("HAVREKIKS", "300 GR", "Kolonial", None, {"guf-kager"}),
        ("RISALAMANDE", "500 GR", "Mejeri", None, {"guf-dessert"}),
        ("BUDDINGPULVER", "100 GR", "Kolonial", None, {"kolonial"}),
        ("PRINCE RØD", "20 STK", "Kiosk", None, set()),
        ("Vodka", "70 cl", "Drikkevarer > Spiritus & likør > Vodka", None, set()),
    ],
)  # fmt: skip
def test_where_a_product_stands(name, details, category, place, expected):
    assert set(fields.fields_of(name, details, category, place)) == expected


def test_nemligs_own_shelves_are_kept():
    p = from_nemlig(
        {"id": 1, "title": "Royal Stout", "price": 1000,
         "tracking": {"item_category2": "Oel", "item_category3": "Porter-og-stout"}}, DRINK,
    )  # fmt: skip
    assert (p.category, p.place) == (DRINK, "Drikkevarer > Oel > Porter-og-stout")


def test_a_catalogue_from_before_is_sorted_when_it_opens(tmp_path, goods):
    with sqlite3.connect(goods.path) as db:
        db.execute("ALTER TABLE products DROP COLUMN fields")
        db.execute("ALTER TABLE products DROP COLUMN place")
        db.execute("PRAGMA user_version=0")
    again = Catalogue(goods.path)
    assert again.without_places()
    assert names(show(again, "drikkevarer", "sodavand").products)[0] == "Coca-Cola Zero"
    again.replace("nemlig", GOODS)
    assert not again.without_places()
    assert names(show(again, "drikkevarer", "ol-ipa").with_gluten) == ["Mosaic IPA (dåse)"]


def test_disliked_food_is_not_shown_until_they_search_for_it(goods):
    profile = Profile(members=[Member(name="A", dislikes=["cola"])])
    seen = menus.show(goods, profile, fields.DRINKS, "nemlig", ["cola"])
    searched = menus.show(goods, profile, fields.DRINKS, "nemlig", [], 0, "cola")
    assert not [p for p in seen.products if "Cola" in p.name]
    assert [p for p in searched.products if "Cola" in p.name]


# Baby og barn -------------------------------------------------------------------------------

BABY = "Baby, børn og legetøj"
CHILD_GOODS = [
    product("40", "Libero bleer str. 4", size="36 stk.", category=BABY,
            place=f"{BABY} > Bleer-og-tilbehoer > Aabne-bleer", before_price="60.00", offer_text="Tilbud"),
    product("41", "Grød m. hvede", size="200 g", category=BABY,
            place=f"{BABY} > Baby-og-boernemad > Babygroed-og-vaelling-pulver"),
    product("42", "Majsvælling", size="200 g", category=BABY,
            place=f"{BABY} > Baby-og-boernemad > Babygroed-og-vaelling-pulver"),
    product("43", "Yoghurt m. jordbær", size="1 kg", category="Mejeri og æg",
            place="Mejeri og æg > Yoghurt-og-syrnet > Drikke-og-boerneyoghurt"),
    product("44", "Jumbotusser", size="20 stk.", category=BABY,
            place=f"{BABY} > Legetoej-og-kreativitet > Kreativitet"),
]  # fmt: skip


def home(*ages):
    return Profile(members=[Member(name=f"{i}", age_group=a, celiac=i == 0)
                            for i, a in enumerate(("voksen", *ages))])  # fmt: skip


@pytest.mark.parametrize(
    "ages,expected",
    [
        ((), []),
        (("teenager",), []),
        (("baby",), ["Libero bleer str. 4", "Majsvælling"]),
        (("barn",), ["Yoghurt m. jordbær"]),
        (("baby", "barn"), ["Libero bleer str. 4", "Majsvælling", "Yoghurt m. jordbær"]),
    ],
)
def test_baby_and_child_goods_follow_the_ages(tmp_path, ages, expected):
    goods = Catalogue(tmp_path / "c.sqlite")
    goods.replace("nemlig", CHILD_GOODS)
    goods.put_lists("nemlig", {
        "41": ("HVEDEMEL, mælkepulver", False), "42": ("Majsmel, vitaminer", False),
        "43": ("Mælk, jordbær", False),
    })  # fmt: skip
    every = [f.key for f in fields.MENUS[fields.CHILD]]
    found = show(goods, fields.CHILD, *every, profile=home(*ages))
    assert sorted(names(found.products)) == sorted(expected)
    assert found.hidden == (1 if "baby" in ages else 0)  # the porridge with wheat
