"""Fresh food and spices are not ready food named after them. Real products from REMA 1000."""

import pytest

from madplan import basket
from madplan.desserts import DESSERTS_DATA
from madplan.gluten import classify_product
from madplan.matching import right_aisle, same_food, search_query
from madplan.profile import Profile
from tests.test_basket import cand, line, raw_quote

GREENS = "Frugt & grønt > Krydderurter & smagsforstærkere"
SHELF = "Kolonial > Saucer & nem mad"


def fits(wanted, name, category):
    return same_food(wanted, name) and right_aisle(wanted, name, category)


@pytest.mark.parametrize(
    ("wanted", "name", "category"),
    [
        ("chili", "CHILI CON CARNE MIX", SHELF),
        ("chili", "CHILI CON CARNE", "Frost > Grøntsager, frugt & bær"),
        ("chili", "CHILI FLAGER", "Kolonial > Krydderier"),
        ("chili", "SWEET CHILI", "Kolonial > Dressing"),
        ("tomater", "TOMAT PASTA", "Kolonial > Konserves & survarer"),
        ("tomater", "TOMAT KETCHUP", "Kolonial > Ketchup, remoulade, mayonnaise m.v."),
        ("dild", "DILD DIP", "Kolonial > Chips & snacks"),
        ("hvidløg", "HVIDLØG KRYDDEROLIE", "Kolonial > Konserves & survarer"),
        ("hvidløg", "HVIDLØGS SPEGEPØLSE", "Køl > Pålæg"),
        ("blåbær", "BLÅBÆR", "Mejeri > Yoghurt m.v."),
        ("jordbær", "JORDBÆR", "Drikkevarer > Saft m.v."),
        ("æbler", "ÆBLE, LIME, MYNTE", "Nemt & hurtigt > Shots, juice & smoothies"),
        ("gulerødder", "ÆRTER & GULERØDDER", "Frost > Grøntsager, frugt & bær"),
        ("majs", "POPCORN MAJS", "Kolonial > Chips & snacks"),
        ("champignon", "SKY M/CHAMPIGNON", "Køl > Pålæg"),
        ("karry", "KARRY SILD", "Køl > Fisk, sild & skaldyr"),
        ("rejer", "REJE SALAT", "Køl > Pålægssalater"),
        ("kyllingebryst", "KYLLINGEBRYST", "Køl > Pålæg"),
        ("smør", "LAKSEFILETER M/SMØR", "Kød, fisk & fjerkræ > Fisk & Skaldyr"),
        ("æg", "LASAGNEPLADER UDEN ÆG", "Kolonial > Ris & pasta, mv"),
    ],
)
def test_ready_food_is_not_the_ingredient(wanted, name, category):
    assert not fits(wanted, name, category)


@pytest.mark.parametrize(
    ("wanted", "name", "category"),
    [
        ("chili", "ØKO. CHILI MIX", GREENS),
        ("chili", "Chili rød", "Grønt"),
        ("chili", "Chili rød", None),
        ("timian", "TIMIAN", "Kolonial > Krydderier"),
        ("hindbær", "HINDBÆR", "Frost > Grøntsager, frugt & bær"),
        ("majs", "MAJS", "Kolonial > Konserves & survarer"),
        ("hakkede tomater", "Hakkede tomater", "Kolonial"),
        ("rejer", "REJER I LAGE", "Køl > Fisk, sild & skaldyr"),
        ("karry", "MADRAS KARRY", "Kolonial > Krydderier"),
        ("kyllingebryst", "KYLLINGEBRYSTFILET", "Kød, fisk & fjerkræ > Kylling"),
        ("laksefilet", "Laksefilet", "Frost"),
        ("rødkål", "RØDKÅL U/SUKKER", "Kolonial > Konserves & survarer"),
    ],
)
def test_the_food_itself_still_fits(wanted, name, category):
    assert fits(wanted, name, category)


def test_a_recipe_gets_fresh_chili_and_not_a_spice_mix():
    mix = cand("1", "CHILI CON CARNE MIX", "7.01", category=SHELF)
    mix["declaration"] = "majsstivelse, salt, sukker, chili 10%, løgpulver"
    fresh = cand("2", "ØKO. CHILI MIX", "14.00", category=GREENS)
    ln = basket.analyse(raw_quote([line("chili 1 stk", mix, fresh)]), Profile()).stores[0].lines[0]
    assert ln.status == "ok" and ln.product.id == "2"
    alone = basket.analyse(raw_quote([line("chili 1 stk", mix)]), Profile()).stores[0].lines[0]
    assert alone.status == "mangler"


def test_a_mix_is_only_plain_in_the_vegetable_aisle():
    assert classify_product({"name": "Chili mix", "category": GREENS}).status == "safe"
    assert classify_product({"name": "Chili mix", "category": SHELF}).status == "uncertain"


FRUIT = "Frugt & grønt > Melon, bær, vindruer & eksotisk frugt"
FROZEN = "Frost > Grøntsager, frugt & bær"


@pytest.mark.parametrize(
    ("wanted", "query", "name", "category"),
    [
        ("vindruer", "druer", "GRØNNE STENFRI DRUER", FRUIT),
        ("grønne bønner", "haricots verts", "HARICOTS VERTS", FROZEN),
        ("frosne kirsebær", "kirsebær", "Kirsebær", FROZEN),
        ("glutenfri bouillon", "bouillon", "OKSEBOUILLON", SHELF),
        ("glutenfri bouillon", "bouillon", "Hønsebouillonterninger", SHELF),
    ],
)
def test_what_the_stores_call_it(wanted, query, name, category):
    assert search_query(wanted) == query and fits(wanted, name, category)


@pytest.mark.parametrize(
    ("wanted", "name"),
    [
        ("vindruer", "Druesukker"),
        ("vindruer", "VINDRUEKERNEOLIE"),
        ("grønne bønner", "SORTE BØNNER"),
        ("frosne kirsebær", "KIRSEBÆRSAUCE"),
        ("glutenfri bouillon", "Suppe med bouillon"),
    ],
)
def test_and_what_it_is_not(wanted, name):
    assert not fits(wanted, name, "Kolonial")


def test_another_name_does_not_loosen_the_gluten_check():
    def status(name, declaration=None):
        return classify_product({"name": name, "declaration": declaration}).status

    assert status("Oksebouillon") == "uncertain"
    assert status("Oksebouillon", "salt, vand, gærekstrakt (byg)") == "contains"
    assert status("Haricots verts") == status("Grønne stenfri druer") == "safe"
    assert status("Haricots verts m. bacon") == status("Haricots verts smør") == "uncertain"
    assert status("Druesukker") == "uncertain"


def test_the_cherry_sauce_for_risalamande_needs_a_clean_ingredient_list():
    recipe = next(d for d in DESSERTS_DATA if d["id"] == "dessert-risalamande")
    assert ("kirsebærsauce", 500, "g", "smag") in recipe["ingredients"]

    def chosen(name, declaration=None):
        sauce = cand("1", name, "11.95", size="500 GR.", category="Kolonial > Saucer & nem mad")
        sauce["declaration"] = declaration
        raw = raw_quote([line("kirsebærsauce 500 g", sauce)])
        return basket.analyse(raw, Profile()).stores[0].lines[0].status

    clean = "38% kirsebær, vand, sukker, modificeret majsstivelse, surhedsregulerende middel: citronsyre"
    assert chosen("KIRSEBÆRSAUCE", clean) == chosen("Kirsebærsovs", clean) == "ok"
    assert chosen("KIRSEBÆRSAUCE") == "tjek"
    assert chosen("KIRSEBÆRSAUCE", "kirsebær, vand, sukker, hvedestivelse") == "ikke_glutenfri"
    assert chosen("Risalamande m. kirsebærsauce", clean) == "mangler"
