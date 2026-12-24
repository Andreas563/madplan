"""Names the stores use for food on our list, found in their whole range (December 2026)."""

import pytest

from madplan.matching import right_aisle, same_food, same_grocery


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
