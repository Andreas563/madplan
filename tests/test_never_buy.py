""" "Undgå": the ingredient is never bought, but the dish stays. It never softens an allergy."""

from datetime import date

import pytest

from madplan import allergens, basket, everyday, groceries, omit, planner, shopping
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import DINNERS, WORLD, find, is_gluten_free

from .test_api import client  # noqa: F401
from .test_avoids import pick

START = date(2027, 1, 4)
WITH = next(
    r for r in WORLD
    if is_gluten_free(r) and r.kind == "aftensmad" and omit.left_out(r, ["koriander"]) and not omit.spoils(r, ["koriander"])
)  # fmt: skip


def home(*words, **more):
    return Profile(never_buy=list(words), rules=PlanRules(max_cook_minutes=None), **more)


@pytest.mark.parametrize(
    ("word", "text", "same"),
    [
        ("koriander", "Frisk koriander i potte", True), ("Koriander", "stødt koriander", True),
        ("koriander", "Korianderfrø", True), ("løg", "rødløg", True), ("løg", "hvidløg", False),
        ("peber", "peberfrugt", False), ("ærter", "kikærter", False), ("selleri", "knoldselleri", True),
        ("mælk", "kokosmælk", False), ("ris", "sushiris", True), ("svampe", "champignon", True),
        ("grønne bønner", "sorte bønner", False), ("chili", "chilipulver", True), ("", "ris", False),
    ],
)  # fmt: skip
def test_the_right_food_is_meant(word, text, same):
    assert (omit.found_in(text, [word]) is not None) == same


def test_the_dish_stays_and_the_ingredient_is_not_bought():
    plain = planner.make_plan(home(), week_start=START, seed=1)
    plan = planner.swap_dinner(plain, 0, home("koriander"), recipe_id=WITH.id)
    assert any("koriander" in i.name for i in shopping.build(plan, home()).items)
    built = shopping.build(plan, home("koriander"))
    assert not any("koriander" in i.name for i in built.items)
    assert WITH.name in built.left_out[0].dishes
    assert WITH.id in {
        r.id for r in planner.dinner_pool(home("koriander", favourite_recipes=[WITH.id]))
    }


@pytest.mark.parametrize(
    ("word", "dish"), [("laks", "ovnbagt laks"), ("kartofler", "bløde løg"), ("ris", "chili sin")]
)
def test_a_dish_about_it_is_left_out(word, dish):
    assert any(dish in r.name.lower() for r in planner.dinner_pool(home()))
    assert not any(dish in r.name.lower() for r in planner.dinner_pool(home(word)))


def test_an_allergy_still_rules_out_the_whole_dish():
    """Leaving the milk out does not make the dish safe for someone who is allergic."""
    profile = home("mælk", "feta", "ost", "smør", "fløde", "yoghurt", "creme fraiche",
                   members=[Member(name="a", allergies=["mælk"])])  # fmt: skip
    assert not [r for r in planner.dinner_pool(profile) if allergens.conflicts(r, ["mælk"])]
    milk = next(r for r in DINNERS if allergens.conflicts(r, ["mælk"]))
    with pytest.raises(ValueError, match="mælk"):
        planner.swap_dinner(
            planner.make_plan(profile, week_start=START, seed=1), 0, profile, recipe_id=milk.id
        )


def test_no_product_with_it_is_chosen():
    herbs = {"name": "Hakkede tomater m. basilikum", "price": "5", "size": "400 g"}
    plain = {"name": "Hakkede tomater", "price": "9", "size": "400 g"}
    line = "hakkede tomater 400 g"
    assert pick(home("basilikum"), line, herbs, plain).product.name == plain["name"]
    assert pick(home("basilikum"), line, herbs).product is None


async def test_the_cart_is_the_last_stop():
    """Prices from before the word was added must not put it in the cart."""
    product = basket.ChosenProduct(
        id="1", name="Koriander", price="10", quantity=1, line_total="10", check="safe"
    )
    quote = basket.StoreQuote(
        store="nemlig", lines=[basket.LineChoice(item="koriander 1 stk", status="ok", product=product)]
    )  # fmt: skip
    old = basket.Comparison(stores=[quote], recommended="nemlig", budget_per_week="1", summary="")
    assert basket.rules_changed(old, home("koriander"))
    with pytest.raises(ValueError, match="Ingen varer"):
        await basket.fill_cart(None, old, "nemlig", home("koriander"))


def test_everyday_goods_follow_it_too(client):  # noqa: F811
    item = groceries.Grocery(name="Koriander", query="koriander")
    assert groceries.choose(item, "nemlig", [], home("koriander")).status == "mangler"
    shown = [g for group in everyday.groups(home("smør")) for g in group.goods]
    assert "Smør" not in shown
    profile = client.get("/profile").json()
    after = {**profile, "never_buy": ["koriander", "xyz"]}
    client.patch("/profile", json={"before": profile, "after": after})
    assert client.post("/groceries", json={"name": "Koriander"}).status_code == 422
    hits = {w["word"]: w["hits"] for w in client.get("/profile/never-buy").json()["words"]}
    assert "stødt koriander" in hits["koriander"] and hits["xyz"] == []
    assert client.get(f"/recipes/{WITH.id}").json()["left_out"]
    assert find(WITH.id).ingredients  # the shared recipe is not changed
