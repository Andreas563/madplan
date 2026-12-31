"""What they like, do not like and never buy is found in every form of the word, and only there."""

import time
from datetime import date

import pytest

from madplan import allergens, planner
from madplan.foodwords import names
from madplan.gluten import classify
from madplan.matching import same_food
from madplan.profile import MAX_WORDS, Member, PlanRules, Profile
from madplan.recipes import DINNERS, Ingredient, all_recipes

from .test_api import client  # noqa: F401

SAME = [
    "jordskok:jordskokker",
    "jordskokker:jordskok",
    "jordskok:jordskokkerne",
    "jordskokker:jordskokkesuppe",
    "jordskok:jordskokkesuppe",
    "løg:løgene",
    "løgene:løg",
    "løg:rødløg",
    "løg:løgsuppe",
    "tomat:tomater",
    "tomater:tomat",
    "tomaterne:tomat",
    "tomat:cherrytomater",
    "tomater:tomatpuré",
    "tomater:tomatsuppe",
    "and:ænder",
    "ænder:and",
    "and:andebryst",
    "ænder:andebryst",
    "and:vildænder",
    "gulerod:gulerødder",
    "gulerødder:gulerod",
    "gulerødderne:gulerod",
    "gulerod:gulerodssuppe",
    "kartoffel:kartofler",
    "kartofler:kartoffel",
    "kartofler:kartoffelmos",
    "kartoffel:bagekartofler",
    "kartofler:kartoffelsalat",
    "mandel:mandler",
    "mandler:mandelmel",
    "nød:nødder",
    "nødder:valnød",
    "nød:cashewnødder",
    "nødder:peberrodnødder",
    "is:isen",
    "is:flødeis",
    "is:vaniljeis",
    "æg:æggene",
    "æg:æggeblomme",
    "æg:spejlæg",
    "æggene:æg",
    "ost:oste",
    "ost:flødeost",
    "ost:ostesauce",
    "ost:ostekage",
    "svampe:svamp",
    "svamp:champignoner",
    "champignon:champignoner",
    "kylling:kyllinger",
    "kyllinger:kyllingebryst",
    "laks:laksen",
    "laks:laksefilet",
    "laks:laksefrikadeller",
    "laks:laksesalat",
    "fisk:fiskefilet",
    "fisk:fiskefrikadeller",
    "fisk:fiskene",
    "suppe:supper",
    "supper:fiskesuppe",
    "supper:suppe",
    "rejer:reje",
    "reje:rejerne",
    "bønne:bønner",
    "bønner:kidneybønner",
    "peber:peberet",
    "linse:linser",
    "ærter:ært",
    "ærter:sukkerærter",
    "æble:æbler",
    "æbler:æble",
    "æbler:æblekage",
    "blomme:blommer",
    "pære:pærer",
    "artiskok:artiskokker",
    "kål:kålen",
    "kål:hvidkål",
    "kål:kålsalat",
    "rosenkål:rosenkålen",
    "ris:risen",
    "ris:basmatiris",
    "ris:risret",
    "svin:svinekød",
    "svinekød:svinekødet",
    "gris:grise",
    "lam:lammekød",
    "lam:lammet",
    "okse:oksekød",
    "rødbede:rødbeder",
    "rødbeder:rødbedesalat",
    "porre:porrer",
    "porrer:porretærte",
    "taco:tacos",
    "tacos:taco",
    "burger:burgere",
    "burgere:burger",
    "mexicansk:mexicanske",
    "mexicanske:mexicansk",
    "selleri:knoldselleri",
    "selleri:selleriet",
    "squash:courgette",
    "avocado:avokadoer",
    "mynte:mynten",
    "koriander:korianderen",
    "koriander:korianderfrø",
    "oliven:oliventapenade",
    "frikadelle:frikadeller",
    "frikadeller:laksefrikadeller",
    "pølse:pølser",
    "pølser:pølsehorn",
    "nudler:nudel",
    "nudler:risnudler",
    "gås:gæs",
    "chili:chilien",
    "lever:leverpostej",
    "lever:kyllingelever",
    "lever:leveren",
    "musling:muslinger",
    "rosin:rosiner",
    "kapers:kapersen",
    "dadel:dadler",
    "fennikel:fennikler",
    "asparges:aspargesen",
    "vindrue:vindruer",
    "jordbær:jordbærrene",
    "bær:hindbær",
    "gryderet:gryderetter",
    "ret:retten",
    "pandekage:pandekager",
    "torsk:torsken",
    "torsk:torskefilet",
    "majs:majsen",
    "majs:majskolber",
    "krydderi:krydderier",
]
OTHER = [
    "is:ris",
    "is:basmatiris",
    "is:fisk",
    "is:israelsk",
    "æg:pålæg",
    "æg:læg",
    "ost:kost",
    "ost:frost",
    "ost:toast",
    "ost:østers",
    "løg:hvidløg",
    "løg:purløg",
    "mælk:kokosmælk",
    "and:koriander",
    "and:vand",
    "and:kildevand",
    "and:mandler",
    "and:danskvand",
    "ænder:koriander",
    "ris:gris",
    "ris:lakris",
    "ris:risotto",
    "ris:ristet",
    "peber:peberfrugt",
    "peber:pebermynte",
    "peber:peberrod",
    "oliven:olivenolie",
    "ærter:kikærter",
    "ærter:hjerter",
    "nødder:muskatnød",
    "smør:jordnøddesmør",
    "vin:svin",
    "vin:svinekød",
    "æble:granatæble",
    "kød:kødfri",
    "mælk:mælkefri",
    "gluten:glutenfri",
    "lever:levende",
    "laks:lak",
    "lam:lampe",
    "lam:flamberet",
    "mel:karamel",
    "mel:melon",
    "kål:skål",
    "te:tern",
    "te:retter",
    "te:tærte",
    "sukker:sukkerærter",
    "citron:citrongræs",
    "kartofler:kartoffelmel",
    "rom:aroma",
    "rom:romaine",
    "tun:tunge",
    "tun:tunesisk",
    "øl:pølse",
    "ål:kål",
    "ål:skål",
    "ben:benløs",
    "pære:peber",
    "laks:lakrids",
    "and:andalusisk",
    "vindruer:vindruekerneolie",
    "hvidvin:hvidvinseddike",
    "kokos:koks",
    "bær:peber",
    "mos:most",
    "sild:silke",
    "ged:gedigen",
    "hvede:boghvede",
    "hvede:boghvedemel",
    "rug:frugt",
    "kik:kikærter",
]


@pytest.mark.parametrize("pair", SAME)
def test_the_same_food_in_another_form(pair):
    assert names(*pair.split(":"))


@pytest.mark.parametrize("pair", OTHER)
def test_a_word_that_only_looks_alike(pair):
    assert not names(*pair.split(":"))


@pytest.mark.parametrize(
    ("word", "text", "same"),
    [
        ("grønne bønner", "bønner, grønne", True), ("grønne bønner", "sorte bønner", False),
        ("cremefraiche", "creme fraiche 18 %", True), ("creme fraiche", "cremefraiche", True),
        ("røget laks", "Ovnbagt laks med kartofler og røget paprika", False),
        ("rød peberfrugt", "røde peberfrugter", True), ("blåbær", "bla\u030abær", True),
        ("", "ris", False), ("...", "ris", False), (".*", "ris", False), ("(ris|", "ris", True),
    ],
)  # fmt: skip
def test_more_than_one_word(word, text, same):
    assert names(word, text, near=True) == same


def with_ingredient(name):
    dish = DINNERS[0]
    more = Ingredient(name=name, amount=300, unit="g", group="grønt")
    return dish.model_copy(update={"id": "egen-x", "ingredients": [*dish.ingredients, more]})


@pytest.mark.parametrize(
    ("written", "used"), [("jordskok", "jordskokker"), ("jordskokker", "jordskok")]
)
def test_the_dish_does_not_come_when_they_do_not_like_it(written, used):
    dish = with_ingredient(used)
    rules = PlanRules(max_cook_minutes=None)
    person = Member(name="a", dislikes=[written])
    assert dish in planner.dinner_pool(Profile(rules=rules), [dish])
    assert dish not in planner.dinner_pool(Profile(rules=rules, dislikes=[written]), [dish])
    assert dish not in planner.dinner_pool(Profile(rules=rules, members=[person]), [dish])


def test_what_they_like_is_chosen_whatever_the_ending():
    def fits(word):
        profile = Profile(likes=[word], rules=PlanRules(offers_only=False, max_cook_minutes=None))
        plan = planner.make_plan(profile, week_start=date(2027, 1, 4), seed=1)
        return [d.recipe_id for d in plan.dinners]

    assert fits("kartoffel") == fits("kartofler")


def test_a_wish_in_another_form_is_used():
    for wish in ("gulerod", "supper på fredag"):
        profile = Profile(wishes=[wish], rules=PlanRules(offers_only=False))
        plan = planner.make_plan(profile, week_start=date(2027, 1, 4), seed=1)
        assert not [w for w in plan.warnings if wish in w]


def test_long_and_strange_text_is_quick_and_never_stops_a_household_from_opening():
    old = Profile(likes=["a" * 100_000], dislikes=["(a+)+$" * 50] * 5000)
    assert len(old.likes[0]) == 80 and len(old.dislikes) == MAX_WORDS
    words = [f"{'er' * 30}{n}(a+)+$ kartoffel" for n in range(20)]
    start = time.perf_counter()
    assert not [r for r in all_recipes() for w in words if planner.about(r, w)]
    assert time.perf_counter() - start < 5


def test_the_app_shows_what_the_words_find(client):  # noqa: F811
    profile = client.get("/profile").json()
    members = [{**profile["members"][0], "dislikes": ["Rejer"]}, *profile["members"][1:]]
    after = {**profile, "likes": ["tomat"], "dislikes": ["xyzzy"], "members": members}
    client.patch("/profile", json={"before": profile, "after": after})
    found = client.get("/profile/taste").json()
    assert found["likes"][0]["dishes"] > 50 and len(found["likes"][0]["examples"]) == 2
    counts = {w["word"]: w["dishes"] for w in found["dislikes"]}
    assert counts["xyzzy"] == 0 and counts["rejer"] == len(found["hidden"]) > 0


@pytest.mark.parametrize(
    ("asked", "sold"),
    [("kartoffel", "Kartofler"), ("gulerod", "Gulerødder"), ("mandel", "Mandler")],
)
def test_the_store_product_is_found_too(asked, sold):
    assert same_food(asked, sold) and same_food(sold, asked)


def test_gluten_and_allergens_are_found_in_more_forms():
    """Only ever stricter: taste never decides about these."""
    for name in ("nudel", "mannagryn", "rundstykker", "melet", "øllet"):
        assert classify(name).status == "contains"
    assert classify("risnudel").status == "uncertain"
    for name, allergen in [
        ("spejlæg", "æg"),
        ("mandlen", "nødder"),
        ("tunen", "fisk"),
        ("vinen", "sulfitter"),
    ]:
        assert allergen in allergens.named(name)
    assert not allergens.named("pålæg") and not allergens.named("svinen") - {
        "pescetar",
        "vegetar",
        "vegansk",
    }
