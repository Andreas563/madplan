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
    # Real nemlig offers (December 2026) that an earlier version called safe
    "Grissini m. sesam",
    "Mini ciappa m. rosmarin",
    "Croutoner m. havsalt",
    "Cheesecake m. æble",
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
    "Hakket grise- og oksekød øko.",
    "Oksemørbrad",
    "Frilandsæg str. S/M/L",
    "Avocado formodnet",
    "Clementiner",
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
    "Pad thai m. kylling",
    "Butter Chicken m. jasmin ris",
    "Cremet Tom Yum kylling",
    "Flødeost m. hvidløg og urter",
    "Laksepaté m. dild",
    "Risalamande",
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


def test_size_text_counts_too():
    """nemlig writes "glutenfri" and "m. nudler" in the size text, not in the name."""
    assert classify("Baguette m. chiafrø").status == GlutenStatus.CONTAINS
    assert classify("Baguette m. chiafrø", None, "240 g / glutenfri / frost").status == "safe"
    assert classify("Kylling", None, "320 g / m. nudler / frost").status == "contains"
    assert classify("Kyllingebrystfilet", None, "1,50 kg / tilsat vand / Rose").status == "safe"


def test_one_known_word_does_not_make_an_unknown_product_safe():
    assert classify("Zorblax kylling").status == GlutenStatus.UNCERTAIN
