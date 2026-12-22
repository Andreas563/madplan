import pytest

from madplan.gluten import GlutenStatus, classify, classify_product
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
        if recipe.world:  # some there are only to look at: see test_world.py
            continue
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


# Trace warnings ("kan indeholde spor af ...") -------------------------------------------------


def test_trace_warning_alone_is_fine_for_a_plain_food():
    v = classify("Gulerødder", None, "1 kg / kan indeholde spor af gluten, byg, rug, hvede, etc.")
    assert v.status == GlutenStatus.SAFE
    assert v.trace


def test_shared_factory_warning_counts_as_a_trace():
    v = classify("Kartofler", None, "Produceret på en fabrik, der også håndterer hvede")
    assert v.status == GlutenStatus.SAFE
    assert v.trace


def test_real_gluten_still_wins_over_a_trace_warning():
    v = classify("Chips", None, "Kan indeholde spor af gluten, indeholder hvedemel")
    assert v.status == GlutenStatus.CONTAINS
    assert classify("Pasta", None, "kan indeholde spor af æg").status == GlutenStatus.CONTAINS
    assert classify("Havregryn", None, "kan indeholde spor af hvede").status == (
        GlutenStatus.CONTAINS
    )


def test_trace_warning_does_not_make_an_unknown_product_safe():
    # No ingredient list: a processed product still needs its label checked.
    v = classify("Kyllingepølser", None, "kan indeholde spor af gluten")
    assert v.status == GlutenStatus.UNCERTAIN
    assert v.trace
    assert classify("Kyllingepølser").status == GlutenStatus.UNCERTAIN
    assert classify("Grissini", None, "kan indeholde spor af nødder").status != GlutenStatus.SAFE


def test_flour_bread_and_oats_with_a_trace_must_say_gluten_free():
    for name in ("Majsmel", "Rismel", "Kartoffelmel", "Majstortillas", "Boghvedeflager"):
        v = classify(name, None, "kan indeholde spor af hvede")
        assert v.status == GlutenStatus.UNCERTAIN, name
        assert "mærket glutenfri" in v.reason
    assert classify("Majsmel glutenfri", None, "kan indeholde spor af hvede").status == (
        GlutenStatus.SAFE
    )


def test_a_trace_of_nuts_is_not_a_gluten_trace():
    v = classify("Hytteost", None, "Kan indeholde spor af nødder")
    assert v.status == GlutenStatus.SAFE
    assert not v.trace


@pytest.mark.parametrize(
    "name",
    [
        "Hvidløgssmør",
        "Smør (hvidløg)",
        "Persillesmør",
        "Kryddersmør",
        "Saltet smør chili",
        "Flødeost purløg",
        "Flødeost ananas",
        "Skyr jordbær",
        "Feta tern chili",
        "Kyllingebryst citron",
        "Kyllingefilet hvidløg timian",
        "Laks dild",
        "Rejer hvidløg",
        "Sild løg",
        "Marineret kylling",
        "Olivenolie citron",
        "Chiliolie",
        "Hvidløgsolie",
        "Hvidløgssalt",
        "Rosmarinsalt",
        "Kartofler rosmarin",
        "Hakkede tomater basilikum",
        "Mandler honning salt",
    ],
)
def test_plain_food_with_something_added_needs_a_label_check(name):
    assert classify(name).status == GlutenStatus.UNCERTAIN
    assert classify(f"{name} glutenfri").status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name",
    [
        "Smør", "Smør (let saltet) øko.", "Flødeost naturel", "Olivenolie", "Kokosmælk",
        "Vindruekerneolie", "Æbleeddike", "Hvidløg", "Citron", "Persille", "Sukkerærter",
        "Mandariner", "Hakket grisekød", "Kyllingebryst", "Græskarkerner", "Hakkede tomater",
    ],
)  # fmt: skip
def test_one_plain_food_is_still_safe(name):
    assert classify(name).status == GlutenStatus.SAFE


def test_flavour_in_the_size_or_brand_text_counts():
    def status(**product):
        return classify_product(product).status

    assert status(name="Flødeost", size="200 g / purløg / Buko") == GlutenStatus.UNCERTAIN
    assert status(name="SMØR", brand="LURPAK HVIDLØG") == GlutenStatus.UNCERTAIN
    assert status(name="Smør", size="200 g / Lurpak", brand="Lurpak") == GlutenStatus.SAFE
    assert status(name="Persille", size="1 bundt / Danmark") == GlutenStatus.SAFE
    assert status(name="Flødeost purløg", size="200 g / glutenfri") == GlutenStatus.SAFE
