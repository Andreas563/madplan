import pytest

from madplan.gluten import GlutenStatus, classify
from madplan.recipes import all_recipes

CONTAINS = [
    "Hvedemel 1 kg",
    "Rugbrød fuldkorn",
    "Spaghetti 500 g",
    "Havregryn",
    "Sojasauce",
    "Tortilla wraps",
    "Rasp",
    "Pilsner øl",
    "Bulgur",
    "Couscous",
    "Speltmel",
    "Perlebyg",
    "Paneret fiskefilet",
    "Kiks",
    "Lasagneplader",
    "Pizza margherita",
]
SAFE = [
    "Glutenfri pasta 500 g",
    "Glutenfrit rugbrød",
    "Kartofler 2 kg",
    "Laksefilet 4 stk",
    "Hakket oksekød 8-12%",
    "Broccoli",
    "Letmælk 1 l",
    "Æg 10 stk",
    "Basmati ris 1 kg",
    "Tamari glutenfri",
    "Røde linser",
]
# Boghvede and majsmel are gluten-free grains, but often milled next to wheat: buy them
# labelled "glutenfri", so unlabelled packs need a label check.
UNCERTAIN = [
    "Boghvede",
    "Majsmel",
    "Leverpostej",
    "Medisterpølse",
    "Karrysauce",
    "Bouillonterninger",
    "Rullepølse",
]


@pytest.mark.parametrize("name", CONTAINS)
def test_contains(name):
    assert classify(name).status == GlutenStatus.CONTAINS


@pytest.mark.parametrize("name", SAFE)
def test_safe(name):
    assert classify(name).status == GlutenStatus.SAFE


@pytest.mark.parametrize("name", UNCERTAIN)
def test_uncertain(name):
    assert classify(name).status == GlutenStatus.UNCERTAIN


def test_oats_only_when_labelled_gluten_free():
    assert classify("Havregryn").status == GlutenStatus.CONTAINS
    assert classify("Glutenfri havregryn").status == GlutenStatus.SAFE


def test_no_library_ingredient_contains_gluten():
    for recipe in all_recipes():
        for ing in recipe.ingredients:
            verdict = classify(ing.shop_name)
            assert verdict.status != GlutenStatus.CONTAINS, (recipe.id, ing.shop_name)
