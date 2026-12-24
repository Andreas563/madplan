"""Names the stores use for food on our list, found in their whole range (December 2026)."""

import pytest

from madplan.basket import usable_products
from madplan.matching import right_aisle, same_food, same_grocery, too_fat
from madplan.profile import Profile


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


@pytest.mark.parametrize(
    ("wanted", "product", "fatter"),
    [
        ("hakket oksekød 8-12%", "HK. OKSEKØD 15-18%", True),
        ("hakket oksekød 8-12%", "HK. OKSEKØD 8-12%", False),
        ("hakket oksekød 8-12%", "Hakket oksekød 4-7 %", False),
        ("hakket oksekød 8-12%", "Hakket oksekød", False),
        ("hakket oksekød", "HK. OKSEKØD 15-18%", False),
    ],
)
def test_minced_meat_with_more_fat_than_asked_for(wanted, product, fatter):
    assert too_fat(wanted, product) is fatter


def test_the_right_fat_goes_before_a_lower_price():
    goods = [
        {"id": n, "name": f"HK. OKSEKØD {fat}", "price": price, "size": "400 g",
         "category": "Kød, fisk & fjerkræ"}
        for n, fat, price in [("1", "15-18%", 37.95), ("2", "8-12%", 39.95)]
    ]  # fmt: skip
    found = usable_products("hakket oksekød 8-12%", goods, Profile(), "rema1000")
    assert [p["id"] for p in found] == ["2", "1"]
