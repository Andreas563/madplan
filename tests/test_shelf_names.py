"""Names the stores use for food on our list, found in their whole range (December 2026)."""

from datetime import date, timedelta

import pytest

from madplan.basket import compare, short_dated, usable_products
from madplan.gluten import classify
from madplan.matching import asks_for_fat, right_aisle, same_fat, same_food, same_grocery
from madplan.profile import Profile
from madplan.shopping import ShoppingItem, ShoppingList


@pytest.mark.parametrize(
    ("wanted", "product"),
    [
        ("parmesan", "Parmigiano Reggiano 32+"),
        ("parmesan", "GRANA PADANO"),
        ("hakket oksekød 8-12%", "HK. OKSEKØD 8-12%"),
        ("hjertesalat", "Mini romainesalat"),
        ("hjertesalat", "Romaine salat"),
        ("oksekød i tern", "Gullasch"),
        ("brune ris", "BRUNE FULDKORNSRIS"),
        ("babyspinat", "ØKO. SPINAT"),
        ("knoldselleri", "DANSKE SELLERI"),
        ("balsamico", "Balsamicoeddike"),
        ("linser", "GRØNNE LINSER"),
        ("honning", "AKACIE HONNING"),
    ],
)
def test_the_stores_other_names(wanted, product):
    assert same_food(wanted, product)


@pytest.mark.parametrize(
    ("wanted", "product"),
    [
        ("parmesan", "Pesto m. grana padano"),
        ("hakket oksekød 8-12%", "HK. GRISEKØD 8-12%"),
        ("oksekød", "HK. OKSEKØD 8-12%"),
        ("oksekød i tern", "Gullasch af gris"),
        ("oksekød i tern", "Gullaschsuppe"),
        ("babyspinat", "Lasagne m. spinat"),
        ("knoldselleri", "Bladselleri"),
        ("balsamico", "Balsamicoeddike creme"),
        ("linser", "PARISER LINSER"),
        ("honning", "HONNING MELON"),
        ("honning", "Honning m. chilismag"),
        ("hakket oksekød 8-12%", "HK. OKSEKØD, 35% GRØNT"),
    ],
)
def test_and_what_only_sounds_like_it(wanted, product):
    assert not same_food(wanted, product)


def test_goods_that_only_share_the_word():
    assert same_grocery("linser", "GRØNNE LINSER") and not same_grocery("linser", "PARISER LINSER")
    assert not same_grocery("honning", "HONNING MELON")
    assert same_grocery("honning melon", "HONNING MELON")
    assert not same_grocery("æbler", "ÆBLE, LIME, MYNTE", "250 ml")
    assert same_grocery("æbler", "Æbler Golden Delicious", "4 stk. / ca. 500 g")
    assert not right_aisle("babyspinat", "Spinat", "Frost > Grøntsager")
    assert right_aisle("babyspinat", "SPINAT", "Frugt & grønt")


def test_the_fat_in_the_name():
    assert same_fat("hakket oksekød 8-12%", "HK. OKSEKØD 8-12%")
    assert not same_fat("hakket oksekød 8-12%", "HK. OKSEKØD 15-18%")
    assert not same_fat("hakket oksekød 8-12%", "Hakket oksekød")
    assert asks_for_fat("hakket svinekød 8-12%")
    assert not asks_for_fat("hakket oksekød") and not asks_for_fat("madlavningsfløde 9%")


def minced(*goods, store="rema1000"):
    """The order in which we choose among minced beef: (fat, price, more about it)."""
    found = usable_products(
        "hakket oksekød 8-12%",
        [
            {"id": fat, "name": f"HK. OKSEKØD {fat}", "price": price, "size": "400 g",
             "category": "Kød, fisk & fjerkræ", **more}
            for fat, price, more in goods
        ],
        Profile(), store,
    )  # fmt: skip
    return [p["id"] for p in found]


OFFER = {"offer_text": "Tilbud", "before_price": 50}


def test_without_an_offer_the_recipe_decides_the_fat():
    assert minced(("15-18%", 37.95, {}), ("8-12%", 39.95, {})) == ["8-12%", "15-18%"]
    assert minced(("4-7%", 37.95, {}), ("8-12%", 39.95, {})) == ["8-12%", "4-7%"]
    assert minced(("15-18%", 37.95, {})) == ["15-18%"]


def test_minced_meat_on_offer_goes_first_whatever_its_fat():
    assert minced(("8-12%", 39.95, {}), ("15-18%", 35, OFFER))[0] == "15-18%"
    assert minced(("8-12%", 39.95, {}), ("4-7%", 39, OFFER))[0] == "4-7%"
    # But never to pay more than for what the recipe asks for.
    assert minced(("8-12%", 39.95, {}), ("4-7%", 42, OFFER))[0] == "8-12%"
    # The cheapest of two offers.
    assert minced(("8-12%", 39, OFFER), ("15-18%", 35, OFFER))[0] == "15-18%"


def test_what_is_no_offer_for_one_pack():
    two = {"offer_text": "2 for 60"}
    assert minced(("8-12%", 39.95, {}), ("15-18%", 37.95, two))[0] == "8-12%"
    more = {"offer_text": "Køb flere"}
    assert minced(("8-12%", 39.95, {}), ("15-18%", 37.95, more), store="nemlig")[0] == "8-12%"
    giant = {"offer_text": "Tilbud", "before_price": 160, "size": "2 kg"}
    assert minced(("8-12%", 39.95, {}), ("15-18%", 120, giant))[0] == "8-12%"


def test_an_offer_never_goes_before_gluten_or_the_kind_of_meat():
    wheat = {**OFFER, "declaration": "Oksekød, HVEDEMEL, salt"}
    assert minced(("8-12%", 39.95, {}), ("15-18%", 30, wheat)) == ["8-12%"]
    assert minced(
        ("8-12%", 39.95, {}), ("15-18%", 30, {**OFFER, "name": "HK. GRISEKØD 15-18%"})
    ) == ["8-12%"]


@pytest.mark.parametrize(
    "product",
    ["HK. GRISEKØD 8-12%", "Hakket gris 8-12%", "Hakket kalv & flæsk 8-12%", "HK. KALVEKØD 8-12%",
     "Hakket grise- og kalvekød", "Hakket kalv og gris", "Hakket svinekød"],
)  # fmt: skip
def test_minced_pork_may_be_veal(product):
    assert same_food("hakket svinekød 8-12%", product)
    assert same_food("hakket grisekød", product)


@pytest.mark.parametrize(
    ("wanted", "product"),
    [
        ("hakket svinekød 8-12%", "Hakket grise- og oksekød"),
        ("hakket svinekød 8-12%", "Hakket kalv i sauce"),
        ("hakket svinekød 8-12%", "Hakket kalvelever"),
        ("hakket svinekød 8-12%", "Hakket grisespæk"),
        ("hakket svinekød 8-12%", "Hakkebøf af kalv"),
        ("hakket svinekød 8-12%", "Kalveschnitzel"),
        ("hakket oksekød 8-12%", "Hakket kalv & flæsk"),
        ("hakket oksekød 8-12%", "Hakket kalvekød"),
        ("hakket kalvekød", "Hakket kalvekød og flæsk"),
        ("hakket kalvekød", "Hakket grisekød"),
        ("svinemørbrad", "Kalvemørbrad"),
    ],
)
def test_but_not_the_other_way_round_nor_another_cut(wanted, product):
    assert not same_food(wanted, product)


@pytest.mark.parametrize("word", ["kalv", "kalvekød"])
def test_veal_is_not_chosen_when_they_never_buy_it(word):
    goods = [{"id": "1", "name": "Hakket kalv & flæsk 8-12%", "price": 30, "size": "400 g"}]
    for never, found in ([], 1), ([word], 0):
        profile = Profile(never_buy=never)
        assert len(usable_products("hakket svinekød 8-12%", goods, profile, "rema1000")) == found


async def test_an_offer_the_store_did_not_show_at_first_is_found():
    beef = {"size": "400 g", "category": "Kød, fisk & fjerkræ", "available": True}
    usual = {**beef, "id": "1", "name": "Hakket oksekød 8-12%", "price": 39.95}
    offer = {**beef, **OFFER, "id": "2", "name": "Hakket oksekød 15-18%", "price": 30}

    class Store:
        async def call(self, tool, arguments):
            if tool == "search_products":
                return {"rema1000": [usual, offer]}
            line = {"item": arguments["items"][0], "candidates": [usual]}
            return {"stores": {"rema1000": {"lines": [line]}}}

    name = "hakket oksekød 8-12%"
    item = ShoppingItem(
        name=name, amount=400, unit="g", line=f"{name} 400 g", used_in=[], gluten=classify(name)
    )
    shopping = ShoppingList(plan_id="p", items=[item])
    found = await compare(Store(), shopping, Profile(stores=["rema1000"]))
    assert found.stores[0].lines[0].product.id == "2"


@pytest.mark.parametrize(
    ("size", "today", "short"),
    [
        ("500 g / Bedst før 26-12", date(2026, 12, 24), True),
        ("500 g / Bedst før 02-01", date(2026, 12, 30), True),
        ("500 g / Bedst før 30-12", date(2027, 1, 2), True),
        ("500 g / Bedst før 15-02", date(2026, 12, 24), False),
        ("500 g / Bedst før 20-07", date(2026, 12, 24), False),
        ("500 g / Bedst før 31-02", date(2026, 12, 24), True),
        ("500 g", date(2026, 12, 24), False),
    ],
)
def test_food_near_its_date(size, today, short):
    assert short_dated({"name": "Hakket oksekød", "size": size}, today) is short


def test_food_near_its_date_is_only_chosen_when_there_is_no_other():
    soon = date.today() + timedelta(days=2)
    old = {**OFFER, "size": f"400 g / Bedst før {soon:%d-%m}"}
    assert minced(("8-12%", 39.95, {}), ("15-18%", 20, old))[0] == "8-12%"
    assert minced(("15-18%", 20, old)) == ["15-18%"]
