"""The ingredient list decides about gluten, and never what a product is said to go with."""

import pytest

from madplan.declarations import from_nemlig
from madplan.gluten import classify_product
from madplan.ingredients import adds_up


def status(name, declaration=None, **more):
    product = {"name": name, "size": "", "category": "", **more}
    if declaration is not None:
        product["declaration"] = declaration
    return classify_product(product).status


TOMATO = "Tomat (76%), rapsolie, vand, sukker, eddike, salt, basilikum."


@pytest.mark.parametrize("name", [
    "Pizzasauce", "Pastasauce m. basilikum", "Chilisauce til forårsruller", "Pizzakrydderi",
    "Pizza og pita dressing", "Pizza- og pitadressing",
])  # fmt: skip
def test_a_sauce_for_pasta_is_judged_by_its_list(name):
    assert status(name, TOMATO) == "safe"
    assert status(name) == "contains"  # without a list nothing is cleared
    assert status(name, "Tomat (76%), vand, HVEDEMEL, salt.") == "contains"
    assert status(name, "Tomat (76%), vand, ...") == "contains"  # cut off


@pytest.mark.parametrize("name", ["Pizza Margherita", "Cheesecake", "Saltkiks", "Cornflakes"])
def test_food_that_is_made_of_wheat_is_only_asked_about(name):
    assert status(name, TOMATO) == "uncertain"


def test_beer_is_never_cleared_by_a_list():
    assert status("Pilsner", "Vand, humle, gær, sukker 2%.", category="Drikkevarer > Øl") == "contains"  # fmt: skip


def test_words_that_only_look_like_gluten():
    assert status("Skagen rejer i lage", "REJER 47%, vand, salt, citronsyre.") == "safe"
    assert status("Pitahaya", category="Frugt og grønt") != "contains"


def nemlig(description, declaration=None):
    return from_nemlig({"product": {
        "detailDeclaration": [{"content": declaration}], "detailGeneral": "",
        "detailDescription": description,
    }}).text  # fmt: skip


SHARES = "Broccoli 30 %, Spidskål 20 %, Rødkål 20 %, Gulerod 15 % Gul gulerod 15 %."


def test_wok_mix_with_its_vegetables_in_the_description():
    text = nemlig(f"Wokmix 300 g.  \n  \n{SHARES}  \n  \nSkyllet og klar til brug.")
    assert text == SHARES
    assert status("Wokmix", text, category="Frugt og grønt") == "safe"


@pytest.mark.parametrize("text", [
    "Velegnet som tilbehør til forårsruller og kalkunbryst.",
    "Broccoli 30 %, Spidskål 20 %.",  # something is left out
    "Broccoli 50 %, sojasauce 30 %, gulerod 20 %.",  # not only plain food
])  # fmt: skip
def test_the_rest_of_a_description_is_not_a_list(text):
    assert nemlig(text) == ""


def test_the_description_never_replaces_a_list():
    assert nemlig(SHARES, "Broccoli, HVEDE") == "Broccoli, HVEDE"


def test_shares_in_brackets_do_not_count():
    assert adds_up("60 % ris (90 % ris, 10 % vand), 40 % porre,")
    assert not adds_up("60 % ris (40 % vand)")
    assert status("Wokblanding", "50 % porre, 40 % hvidkål, 10 % edamamebønner (SOJA),") == "safe"
    assert status("Wokblanding", "50 % porre, 40 % hvidkål, edamamebønner (SOJA),") == "uncertain"


@pytest.mark.parametrize("name, declaration", [
    ("Flødeboller", "Sukker, glukosesirup, kakaosmør, æggehvide, vafler, salt."),
    ("Flødeboller", "Sukker, glukosesirup, kakaosmør, æggehvide, kakaomasse, vanilje, bund."),
    ("Islagkage", "Fløde, sukker, mælk, jordbær, chokolade, biscuit."),
    ("Islagkage", "Fløde, sukker, mælk, jordbær, chokolade, sprøde stykker."),
    ("Chokoladebar", "Sukker, kakaosmør, mælkepulver, kakaomasse, isvafler, salt."),
    ("Is med chokolade", "Fløde, sukker, mælk, kakao, cookies, salt."),
])  # fmt: skip
def test_a_baked_part_without_a_grain_is_never_called_safe(name, declaration):
    assert status(name, declaration) != "safe"


def test_chips_of_corn_are_fine_when_the_text_calls_them_crisp():
    text = "Sprøde saltede majschips. Majsmel (78%), solsikkeolie, salt."
    assert status("Tortilla chips m. salt", text) == "safe"
