import pytest

from madplan.gluten import NOT_FOOD, GlutenStatus, classify, classify_product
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


def test_a_trace_changes_nothing_for_flour_and_bread_either():
    for name in ("Majsmel", "Rismel", "Kartoffelmel", "Majstortillas", "Boghvedeflager", "Rugbrød"):
        with_trace = classify(name, None, "kan indeholde spor af hvede")
        assert with_trace.status == classify(name).status, name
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


# A name made of plain food words is not always the plain food --------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Æbleskiver", "Æbleskiver øko.", "ÆBLESKIVER", "Æbleskive", "Æbleskiver vegansk",
        "Honninghjerter", "Pebernødder", "Vaniljekranse", "Klejner", "Æblekage", "Bananbrød",
        "Gulerodskage", "Risboller", "Frugttærte", "Risfrikadeller", "Løgbrød", "Kokoskage",
    ],
)  # fmt: skip
def test_cakes_and_bread_named_after_plain_food_are_never_safe(name):
    assert classify(name).status != GlutenStatus.SAFE
    assert classify(f"{name} glutenfri").status == GlutenStatus.SAFE


def test_aebleskiver_hold_gluten_whatever_the_store_says_about_the_shelf():
    for shelf in (None, "Frost", "Frost > Brød & kager > Æbleskiver & pandekager > Æbleskiver"):
        product = {"id": "1", "name": "Æbleskiver", "category": shelf, "size": "560 g / frost"}
        assert classify_product(product).status == GlutenStatus.CONTAINS
        free = {**product, "labels": ["Glutenfri"]}
        assert classify_product(free).status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name",
    [
        "Kartoffelsalat", "Agurkesalat", "Rødbedesalat", "Bønnesalat", "Kartoffelkroketter",
        "Løgringe", "Majsnuggets", "Kernestykker", "Mandelstykker", "Honningstykker",
        "Hvide stykker", "Filet stykker", "Ærtefilet", "Kyllingebøffer", "Kalkunbøf",
        "Kødbøffer", "Minibøffer", "Mandelskiver", "Kerneskive", "Smørstykker",
    ],
)  # fmt: skip
def test_made_goods_named_after_plain_food_ask_for_the_label(name):
    assert classify(name).status == GlutenStatus.UNCERTAIN


@pytest.mark.parametrize(
    ("name", "shelf"),
    [
        ("GULE ÆRTER", "Køl > Færdigretter"), ("BLÅBÆR", "Mejeri > Yoghurt m.v."),
        ("PÆRE & BANAN 0,4%", "Mejeri > Yoghurt m.v."), ("Hindbær", "Slik > Bolsjer"),
        ("Kyllingebryst i skiver", "Mejeri & køl > Pålæg > Kødpålæg > Kyllingepålæg"),
        ("ROASTBEEF", "Køl > Pålæg"), ("Kartofler", "Kolonial > Chips"),
        ("Æbler", "Frost > Brød & kager > Kager"), ("Jordbær", "Frost > Is"),
    ],
)  # fmt: skip
def test_on_a_shelf_for_made_goods_the_name_is_only_the_taste(name, shelf):
    product = {"id": "1", "name": name, "category": shelf}
    assert classify_product(product).status == GlutenStatus.UNCERTAIN


@pytest.mark.parametrize(
    ("name", "shelf"),
    [
        ("GULE ÆRTER", "Kolonial > Ris & pasta, mv"), ("Blåbær", "Frost > Grøntsager, frugt & bær"),
        ("Yoghurt naturel 3,5%", "Mejeri > Yoghurt m.v."), ("Icebergsalat", "Frugt & grønt > Salat"),
        ("Rosiner øko", "Slik & snacks > Tørret frugt, frugtsnacks & bars > Tørret frugt"),
        ("Ekstra jomfruolivenolie", "Kolonial > Olie, eddike, dressing & sauce > Olie"),
        ("Halloumi", "Mejeri & køl > Ost"), ("Nakkefilet", "Kød & fisk > Grisekød"),
        ("Passata", "Kolonial > Tomatprodukter"), ("Laksestykker", "Kød & fisk > Laks"),
        ("Oksebøffer", "Kød & fisk > Oksekød"), ("Ostetern", "Mejeri & køl > Ost"),
        ("Cashewnødder", "Kolonial > Chips & nødder"), ("Hjertesalat", "Grønt"),
        ("Honning", "Kolonial > Marmelade & chokolade pålæg m.v."),
    ],
)  # fmt: skip
def test_the_plain_food_itself_is_still_safe(name, shelf):
    assert classify_product({"id": "1", "name": name, "category": shelf}).status == "safe"


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("Figner i karamel", "Frugt & grønt > Frugt"),
        ("Pærer i sirup", "Frugt & grønt > Frugt"),
        ("Brændte figner i karamel", "Kolonial > Konserveret frugt & grønt"),
        ("Kartoffelbåde", "Frugt & grønt > Kartofler & løg"),
        ("Kartofler hasselback", "Frugt & grønt > Kartofler & løg"),
        ("Røstede løg", "Frugt & grønt > Kartofler & løg"),
        ("Løgringe", "Frugt & grønt > Kartofler & løg"),
        ("Rabarberkompot", "Frugt & grønt > Frugt"),
        ("Stuvet spinat", "Frugt & grønt > Grøntsager"),
        ("Grønlangkål", "Frugt & grønt > Grøntsager"),
        ("Tomat ketchup", "Frugt & grønt > Agurk, tomat & peberfrugt"),
        ("JORDBÆR/RABARBER", "Mejeri > Yoghurt m.v."),
        ("RABARBER", "Mejeri > Yoghurt m.v."),
        ("RABARBER", "Slik > Bolsjer"),
        ("MYNTE", "Kolonial > Chokolade"),
    ],
)
def test_fruit_and_vegetables_in_something_made_need_the_label(name, category):
    assert classify_product({"name": name, "category": category}).status is not GlutenStatus.SAFE


@pytest.mark.parametrize("name", ["Overnight oats, blåbær", "Oats-smoothie", "Oat drink"])
def test_oats_in_english_are_caught_wherever_they_stand(name):
    assert classify_product({"name": name}).status is GlutenStatus.CONTAINS


@pytest.mark.parametrize(
    "name",
    [
        "Radler",
        "Panaché",
        "Shandy",
        "Barley water",
        "Estrella Daura",
        "Guld Damm",
        "Gløgg",
        "Sake",
        "Ginger beer",
        "Root beer",
        "Iste fersken",
        "Ice tea lemon",
    ],
)
@pytest.mark.parametrize(
    "shelf", ["Drikkevarer > Sodavand, vand, smoothies m.v.", "Drikkevarer > Juice & smoothies"]
)
def test_a_drink_is_not_soda_or_juice_because_of_its_shelf(name, shelf):
    found = classify_product({"name": name, "size": "33 cl", "category": shelf})
    assert found.status is not GlutenStatus.SAFE


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("Rabarber", "Frugt & grønt > Grøntsager"),
        ("Mynte", "Frugt & grønt > Krydderurter > Mynte"),
        ("Bananer 4 pak øko", "Frugt & grønt > Frugt > Bananer"),
        ("SKALOTTELØG", "Frugt & grønt > Kartofler & løg"),
        ("HONNING MELON", "Frugt & grønt > Melon, bær, vindruer & eksotisk frugt"),
    ],
)
def test_plain_fresh_fruit_and_vegetables_stay_safe(name, category):
    assert classify_product({"name": name, "category": category}).status is GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name",
    [
        "Rabarberyoghurt", "Rabarber yoghurt", "Myntesmør", "Rosenmandel", "Kartoffelpuré",
        "Ærtepuré", "Hvide bønner i tomat", "Kartoffel salat", "Agurke salat", "Squash salat",
        "Kerne stykker", "Mandel stykker", "Æble skiver", "Kylling bøffer", "Avocadosalat",
        "Squash fritters", "Grillet squash", "Cola popkorn", "Cola flasker", "Cola sirup",
        "Sprite gummies", "Pepsi snack", "Champagne trøfler", "Champagne sennep", "Rosé kalv",
        "Rødvin salami", "Rødvin snegle", "Hvidvin fond", "Rose harissa", "Hard lemonade",
        "Brus pulver",
    ],
)  # fmt: skip
def test_more_tricky_names_ask_for_the_label(name):
    assert classify(name).status is not GlutenStatus.SAFE


@pytest.mark.parametrize("name", ["Pilsner sodavand", "Ølbrus", "Julebryg brus", "Hard lemonade"])
def test_beer_or_malt_in_a_soda_is_not_soda(name):
    product = {"name": name, "size": "33 cl", "category": "Drikkevarer > Sodavand"}
    assert classify_product(product).status is not GlutenStatus.SAFE


@pytest.mark.parametrize(
    ("name", "brand", "shelf"),
    [
        ("BLODAPPELSIN", "EGO", "Drikkevarer > Sodavand, vand, smoothies m.v."),
        ("HINDBÆR NUL SUKKER", "HARBOE", "Drikkevarer > Sodavand, vand, smoothies m.v."),
        ("TONICWATER", "FEVERTREE", "Drikkevarer > Sodavand, vand, smoothies m.v."),
        ("BLUE KELD", "HINDBÆR & JORDBÆR", "Drikkevarer > Sodavand, vand, smoothies m.v."),
        ("HYLDEBLOMST", "REMA 1000", "Drikkevarer > Saft m.v."),
        ("PINK GRAPEFRUGT", "REMA 1000", "Drikkevarer > Juice m.v."),
        ("ØKO. ICEBERG", "SPANIEN KL. 1", "Frugt & grønt > Salater, fint grønt & avocado"),
    ],
)
def test_soda_and_juice_named_only_by_their_taste_need_no_check(name, brand, shelf):
    product = {"name": name, "brand": brand, "size": "50 CL.", "category": shelf}
    assert classify_product(product).status is GlutenStatus.SAFE


@pytest.mark.parametrize("name", ["Rosenkål", "Kinakål", "Pak choi", "Granatæble", "Tomatpuré",
                                  "Rucola salat", "Iceberg salat", "Coca-Cola zero", "Hvidvin"])  # fmt: skip
def test_plain_names_stay_safe(name):
    assert classify(name).status is GlutenStatus.SAFE


# Real products from REMA 1000 (December 2026) that the name alone called gluten-free, although
# their ingredient lists name wheat, and names of the same kind.
WHEAT_CREAM = "**FLØDE** 8% fedt, **HVEDEMEL** (indeholder **gluten**)."


@pytest.mark.parametrize(
    "name",
    ["MADLAVNINGSFLØDE 8%", "Madlavningsfløde 15%", "Fløde til madlavning", "madlavningsfløde 9%"],
)
def test_cooking_cream_must_prove_it(name):
    assert classify(name).status == GlutenStatus.UNCERTAIN
    product = {"id": "1", "name": name, "size": "250 ML.", "category": "Mejeri"}
    assert classify_product(product).status == GlutenStatus.UNCERTAIN
    assert classify_product(product | {"declaration": WHEAT_CREAM}).status == GlutenStatus.CONTAINS
    clean = "Fløde, skummetmælk, modificeret majsstivelse, stabilisator (E 407)"
    assert classify_product(product | {"declaration": clean}).status == GlutenStatus.SAFE
    assert classify("Piskefløde 38%").status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "product",
    [
        {"name": "RØDSPÆTTEFILETER", "size": "300 GR. / REMA 1000, DANSKE", "category": "Frost"},
        {"name": "Torskefilet", "size": "400 g / frost", "category": "Fisk"},
        {"name": "Kyllingestrimler", "size": "300 g", "category": "Frost"},
        {"name": "Rødspættefileter", "size": "300 g"},
    ],
)
def test_it_can_be_breaded_while_the_list_is_not_read(product):
    assert classify_product(product).status == GlutenStatus.UNCERTAIN
    breaded = "64 % rødspættefilet, 36 % panering (rasp (hvedemel, salt, gær), vand, rapsolie)"
    assert classify_product(product | {"declaration": breaded}).status == GlutenStatus.CONTAINS
    told = {"declaration": "Fileter (Pleuronectes platessa) med hvidt skind og uden ben."}
    assert classify_product(product | told).status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name",
    ["Mandelhjerter", "Abrikoshjerter", "Søde hjerter", "Salatkerner", "Risotto", "Bær og kerner",
     "Ostecreme"],
)  # fmt: skip
def test_plain_words_that_name_something_made(name):
    assert classify(name).status == GlutenStatus.UNCERTAIN


def test_beans_in_sauce_are_told_by_the_size_text():
    assert (
        classify("HVIDE BØNNER", "Kolonial", "420 GR. / I TOMAT").status == GlutenStatus.UNCERTAIN
    )
    assert classify("HVIDE BØNNER", "Kolonial", "400 GR. / REMA 1000").status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "product",  # nemlig and BilkaToGo, December 2026: soy sauce, barley malt and wheat starch
    [
        {"name": "Tofu", "size": "225 g", "category": "Mad fra hele verden > Asiatisk mad > Tofu"},
        {"name": "Roastbeef", "size": "70 g / Hammel", "category": "Køl"},
        {"name": "Roastbeef i skiver", "size": "70 g"},
        {"name": "Strimler jordbær", "size": "80 g"},
        {"name": "Kokostern", "size": "250 g"},
    ],
)
def test_more_real_products_that_need_their_list(product):
    assert classify_product(product).status == GlutenStatus.UNCERTAIN


@pytest.mark.parametrize(
    ("pid", "name"),
    [("123539", "Lys jævner"), ("410148", "PÅLÆGSMIX"), ("42102", "KART.DIPPERS M/PEBER")],
)
def test_products_another_source_disagrees_on_are_asked_about(pid, name):
    product = {"id": pid, "name": name, "declaration": "Kartoffelstivelse, maltodextrin, LAKTOSE."}
    assert classify_product(product).status == GlutenStatus.UNCERTAIN
    # the same number on another product is not asked about for that reason
    other = classify_product({**product, "name": "Kartoffelmel"})
    assert "anden kilde" not in other.reason


@pytest.mark.parametrize(
    "name,category",
    [
        ("Pampers str. 4", "Baby & børn > Bleer"),
        ("Bleer str 5", None),
        ("Babyshampoo", "Personlig pleje"),
        ("Tandpasta til børn", None),
        ("Toiletpapir 8 rl.", "Husholdning"),
        ("D-vitamin 90 stk", "Personlig pleje > Helse"),
        ("Multivitamin tyggetabletter", None),
        ("Kattegrus", "Kæledyr"),
        ("Libero svømmebleer", "Baby, børn og legetøj > Bleer"),
        ("Kaffefiltre 100 stk", None),
        ("Vingummi vitaminer børn", "Pleje"),
        ("Caramel mascara", "Personlig pleje > Makeup"),
        ("Håndsprit gel", "Pleje"),
        ("Sutter 6-18 mdr. (blå)", "Baby, børn og legetøj"),
        ("UNO kortspil", "Baby, børn og legetøj"),
        ("PRINCE RØD 100S", "Kiosk"),
        ("Billed-Bladet", "Kiosk"),
    ],
)
def test_what_is_not_food_is_never_asked_about(name, category):
    product = {"id": "1", "name": name, "category": category}
    assert classify_product(product).status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name,category",
    [
        ("Vitamindrik citrus", "Drikkevarer"),
        ("Proteinbar", "Helse"),
        ("Vælling 8 mdr", "Baby"),
        ("Müsli med vitaminer", "Morgenmad"),
        ("Balsam eddike sauce", None),
        ("Kikærtemel", "Personlig pleje > Kosttilskud"),
        ("Gojibær", "Personlig pleje > Kosttilskud"),
        ("Karamelbar", "Pleje"),
        ("Proteinvafler", "Personlig pleje > Kosttilskud"),
        ("Hybenpulver m. C-vitamin", "Personlig pleje > Kosttilskud"),
        ("NAN Pro 1", "Baby, børn og legetøj"),
        ("Smoothie m. sveske øko.", "Baby, børn og legetøj"),
        ("Tyggegummi Classic", "Kiosk"),
        ("LIKØR 16%", "Kiosk"),
        ("Sutter med cola", "Slik"),
    ],
)
def test_food_is_still_judged(name, category):
    product = {"id": "1", "name": name, "category": category}
    assert classify_product(product).reason != NOT_FOOD


def test_gluten_stated_for_a_vitamin_is_still_told():
    product = {"id": "1", "name": "Vitaminer med hvedekim", "category": "Helse"}
    assert classify_product(product).status == GlutenStatus.CONTAINS


def test_a_supplement_with_brewers_yeast_is_still_asked_about():
    product = {"id": "1", "name": "B-vitamin", "category": "Helse", "declaration": "Ølgær."}
    assert classify_product(product).status != GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name,text",
    [
        ("Rugbrød glutenfri", "Vand, glutenfri hvedestivelse, glutenfri malt (BYG), salt."),
        ("Fiberbrødmix glutenfri", "HVEDESTIVELSE (glutenfri, maks. 2 mg GLUTEN/100 g), fibre."),
        ("Hotdogbrød glutenfri", "Vand, rismel, boghvedemel/bokvetemel/bovetemjöl, salt."),
        ("Kiks glutenfri", "Majsmel, sukker, olie. VETEFRI. Hvedefri."),
        ("Müslibar glutenfri", "Havre, bygmaltekstrakt, sukker."),
    ],
)
def test_a_product_named_gluten_free_is_not_asked_about(name, text):
    product = {"id": "1", "name": name, "declaration": text}
    assert classify_product(product).status == GlutenStatus.SAFE


@pytest.mark.parametrize(
    "name,text",
    [
        ("Brød glutenfri", "Hvedemel, vand, gær, salt."),
        ("Brød glutenfri", "Vand, fuldkornsrugmel, salt."),
        ("Brød ikke glutenfri", "Hvedemel, vand, gær, salt."),
        ("Brød glutenfri", "Vand, HVEDE, salt."),
        ("Brød glutenfri", "Mel (HVEDE), vand, salt."),
        ("Brød glutenfri", "Mel af HVEDE, vand, salt."),
        ("Brød glutenfri", "Vand, rugsurdej, salt."),
        ("Brød glutenfri", "Vand, rasp (HVEDE), salt."),
        ("Brød glutenfri", "Vand, HVEDEklid, salt."),
        ("Brød glutenfri", "Bulgur, vand, salt."),
        ("Brød glutenfri", "Couscous, vand, salt."),
        ("Brød glutenfri", "Vetemel, vand, salt."),
        ("Øl glutenfri", "Vand, BYG, humle."),
        ("Brød glutenfri", "Vand, stivelse (hvedemel), salt."),
        ("Brød glutenfri", "Vand, dextrose (HVEDEMEL), salt."),
        ("Brød glutenfri", "Vand, malt (rugmel), salt."),
        ("Brød glutenfri", "Vand, glutenfri havregryn (HVEDE), salt."),
        ("Brød glutenfri", "Vand, blanding (glutenfri majs, HVEDE), salt."),
        ("Brød glutenfri", "Vand, glutenfri og HVEDE, salt."),
    ],
)
def test_plain_flour_is_still_told(name, text):
    product = {"id": "1", "name": name, "declaration": text}
    assert classify_product(product).status != GlutenStatus.SAFE


@pytest.mark.parametrize("text", ["HVEDEMEL (glutenfri majs)", "fuldkornsrugmel (glutenfri)"])
def test_a_grain_before_a_gluten_free_bracket_is_told(text):
    product = {"id": "1", "name": "Brød glutenfri", "declaration": f"Vand, {text}, salt."}
    assert classify_product(product).status != GlutenStatus.SAFE
