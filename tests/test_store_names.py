"""The stores' real names for what the world recipes use (searched 22 December 2026)."""

import asyncio

import pytest

from madplan import basket
from madplan.gluten import GlutenStatus, classify, classify_product
from madplan.matching import is_drink, is_variant, right_aisle, same_food
from madplan.profile import Profile
from madplan.recipes import WORLD


@pytest.mark.parametrize(
    ("wanted", "product"),
    [
        ("asparges", "Asparges kartofler"),
        ("balsamico", "Balsamico glaze"),
        ("dadler", "DADLER I BACON"),
        ("dadler", "Dadler u. sten m. saltlakrids"),
        ("granatæble", "Granatæble lakridspastiller sukkerfri"),
        ("græsk yoghurt", "Græsk yoghurt m. jordbær 0% fedt"),
        ("yoghurt naturel", "KIRSEBÆR YOGHURT 1,3%"),
        ("grønne oliven", "Grønne oliven m. rød peber"),
        ("kalkunbryst", "Stegt kalkunbryst"),
        ("grønne oliven", "Grønne oliven i hvidløgsmarinade øko"),
        ("ketchup", "Hotdog ketchup"),
        ("ketchup", "Krydret ketchup m. karry"),
        ("kimchi", "Kimchi sauce"),
        ("nori", "Staedtler Noris blyanter med viskelæder"),
        ("rødspættefilet", "Rødspættefilet (panerede)"),
        ("salvie", "SALVI"),
        ("spareribs", "Spareribs m. barbecuemarinade"),
        ("sriracha", "SRIRACHA MAYO"),
        ("tahin", "Tahin m. hvidløg øko"),
        ("glutenfri wasabi", "Mayonnaise wasabi"),
        ("glutenfri mayonnaise", "Mayonnaise wasabi"),
        ("glutenfri pasta", "Rød karrypasta"),
        ("ærter", "Gule ærter"),
    ],
)
def test_wrong_products(wanted, product):
    assert not same_food(wanted, product)


@pytest.mark.parametrize(
    ("wanted", "product"),
    [
        ("asparges", "Grønne asparges i bundt"),
        ("ansjoser", "Ansjosfilet i olie"),
        ("ansjoser", "ANSJOSFILETER"),
        ("balsamico", "ACETO BALSAMICO"),
        ("dadler", "Dadler u. sten"),
        ("granatæble", "GRANATÆBLER"),
        ("salvie", "Salvie, Afskåret"),
        ("jordnødder", "Peanuts"),
        ("jordnøddesmør", "Crunchy peanutbutter øko"),
        ("surkål", "Sauerkraut øko."),
        ("nori", "Tang t. sushi"),
        ("ketchup", "Tomatketchup"),
        ("gule flækærter", "GULE ÆRTER"),
        ("gule flækærter", "Flækærter"),
        ("parmaskinke", "Saltet og tørret italiensk parmaskinke i skiver"),
        ("paneer", "Heat & Eat Paneer madlavningsost 19% fedt"),
        ("polenta", "Majsgryn øko."),
        ("stegeflæsk", "Flæsk i skiver"),
        ("syltede agurker", "Cornichoner"),
        ("glutenfri rasp", "Majsrasp øko."),
        ("glutenfri kiks", "Digestive"),
        ("glutenfri miso", "Misopasta"),
        ("oksebøffer", "HØJREBSBØFFER"),
    ],
)
def test_other_names(wanted, product):
    assert same_food(wanted, product)


def test_what_only_the_brand_or_aisle_tells():
    soy = {"name": "Græsk-inspireret yoghurt naturel", "brand": "Alpro", "category": "Mejeri"}
    aisle = {"name": "Yoghurt naturel", "category": "Mejeri > Plantebaserede alternativer"}
    almonds = {"name": "GRØNNE OLIVEN", "brand": "Alexos Med Mandler"}
    assert is_variant("græsk yoghurt", soy) and is_variant("græsk yoghurt", aisle)
    assert is_variant("grønne oliven", almonds)
    assert not is_variant("græsk yoghurt", {"name": "Græsk yoghurt 10%", "brand": "Antos"})
    assert not is_variant("grønne oliven", {"name": "Grønne oliven u. sten", "brand": "Barral"})
    assert not is_variant("tofu", {"name": "Tofu", "category": "Plantebaserede produkter"})
    assert not is_variant("kokosmælk", {"name": "Kokosmælk", "category": "Plantebaseret"})
    line = {"item": "grønne oliven 100 g", "candidates": [
        {"id": "1", "price": "10", "line_total": "10", "quantity": 1, **almonds}]}  # fmt: skip
    quote = basket.analyse({"stores": {"rema1000": {"lines": [line]}}}, Profile())
    assert quote.stores[0].lines[0].status == "mangler"


def test_the_soup_is_not_the_peas():
    assert not right_aisle("gule flækærter", "GULE ÆRTER", "Køl > Færdigretter")
    assert right_aisle("gule flækærter", "GULE ÆRTER", "Kolonial > Ris & pasta, mv")
    assert not right_aisle("kalkunbryst", "KALKUNBRYST", "Køl > Pålæg")


def test_wine_and_beer_for_the_pot():
    red = {"name": "Barolo", "size": "75 cl", "category": "Drikkevarer > Vin > Rødvin"}
    nemlig = {"name": "Santa Rita", "size": "Chile / 0,75 l / rødvin", "category": "VIN"}
    assert is_drink("rødvin", red) and is_drink("rødvin", nemlig)
    assert not is_drink("hvidvin", red)
    assert not is_drink("hvidvin", {**red, "category": "Alkoholfri øl/vin"})
    beer = {"name": "San Miguel Pilsner glutenfri", "size": "0.33 l", "category": "Øl > Pilsner"}
    assert is_drink("glutenfri øl", beer)
    assert not is_drink("glutenfri øl", {**beer, "name": "Carlsberg Pilsner"})
    assert not is_drink("glutenfri øl", {"name": "Pebernødder", "size": "165 g / glutenfri"})


@pytest.mark.parametrize("name", ["Rød karrypasta", "Misopasta", "Wasabipasta", "Majsrasp øko."])
def test_spice_pastes_are_judged_by_their_ingredients(name):
    assert classify(name).status == GlutenStatus.UNCERTAIN  # never fine by its name
    wheat = classify_product({"name": name, "declaration": "Chili, vand, hvedemel, salt"})
    assert wheat.status == GlutenStatus.CONTAINS


def test_a_clean_curry_paste_is_fine_and_corn_crumbs_need_the_mark():
    clean = "Rød chili, hvidløg, citrongræs, salt, vand, galangarod"
    paste = classify_product({"name": "Rød karrypasta", "declaration": clean})
    assert paste.status == GlutenStatus.SAFE
    crumbs = classify_product({"name": "Majsrasp øko.", "declaration": "Majs, vand, salt"})
    assert crumbs.status == GlutenStatus.UNCERTAIN


@pytest.mark.parametrize(
    "name",
    ["Karry pasta", "Pasta karry", "Chili pasta", "Chilipasta", "Pasta", "Karrypasta m. nudler",
     "Majspasta", "Rasp", "Digestive", "Hvederasp", "Gochujang chili pasta"],
)  # fmt: skip
def test_real_pasta_and_crumbs_are_as_strict_as_before(name):
    assert classify(name).status == GlutenStatus.CONTAINS


def test_searches_without_the_word_only_when_it_is_no_bread_or_pasta():
    assert basket.usual_queries("glutenfri rød karrypasta") == [
        "glutenfri rød karrypasta",
        "rød karrypasta",
    ]
    for name in ("glutenfri pasta", "glutenfri rasp", "glutenfri øl", "glutenfrit brød"):
        assert len(basket.usual_queries(name)) == 1


def test_the_plain_search_finds_the_paste(monkeypatch):
    asked = []

    async def search(gw, query, stores, limit):
        asked.append(query)
        hit = {"id": "1", "name": "Rød karrypasta", "price": "10", "category": "Kolonial"}
        return {"rema1000": [] if query.startswith("glutenfri") else [hit]}

    monkeypatch.setattr(basket.st, "search_products", search)
    raw = {"stores": {"rema1000": {"lines": [], "missing": ["glutenfri rød karrypasta 60 g"]}}}
    asyncio.run(basket._search_again(None, raw, Profile()))
    line = basket.analyse(raw, Profile()).stores[0].lines[0]
    assert asked == ["glutenfri rød karrypasta", "rød karrypasta"]
    assert line.status == "tjek" and line.product.name == "Rød karrypasta"


def test_no_recipe_asks_for_what_no_store_has():
    gone = ("klipfisk", "madbanan", "raclette", "kalveskank", "glutenfri butterdej", "mirin",
            "glutenfri østerssauce", "glutenfri hoisinsauce", "glutenfri gnocchi")  # fmt: skip
    asked = {i.shop_name for r in WORLD for i in r.ingredients}
    assert not [a for a in asked if a.startswith(gone)]
