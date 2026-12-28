"""What is suggested beside a dish, dinners without soup, and the potato pizza."""

import pytest

from madplan import planner, sides
from madplan.choices import recipes_of, view
from madplan.gluten import GlutenStatus, classify
from madplan.matching import same_food, same_grocery
from madplan.ordinary import find_dish
from madplan.profile import Member, Profile
from madplan.recipes import DINNERS, Ingredient, ReadyMeal, Recipe, is_gluten_free


def dish(name, **more):
    have = [Ingredient(name="løg", amount=1, unit="stk", group="grønt")]
    return Recipe(id="x", name=name, minutes=20, protein="fjerkræ", ingredients=have, **more)


def test_each_dish_gets_what_goes_with_it():
    assert "mozzarella" in sides.for_dish(dish("Nachos med kylling"), Profile())
    assert sides.for_dish(dish("Tomatsuppe"), Profile())[0] == "glutenfrit brød"
    assert sides.for_dish(dish("Pasta med kylling"), Profile())[0] == "parmesan"
    assert sides.for_dish(dish("Tomatsuppe"), Profile(dislikes=["brød"])) == ["creme fraiche 9%"]
    milk = Profile(members=[Member(name="A", allergies=["mælk"])])
    assert "parmesan" not in sides.for_dish(dish("Pasta med kylling"), milk)


def test_bread_is_ordinary_only_where_nobody_avoids_gluten():
    home = Profile(members=[Member(name="A")], ordinary_goods=True)
    assert sides.for_dish(dish("Tomatsuppe"), home)[0] == "brød"
    for r in DINNERS:
        for name in sides.for_dish(r, Profile()):
            assert classify(name).status != GlutenStatus.CONTAINS, name


@pytest.mark.parametrize(
    ("name", "declaration", "needs"),
    [
        ("Kylling i karry", None, "ris"),
        ("Tikka masala", "kylling, jasminris (vand, ris), tomat", None),
        ("Butter chicken", "kylling, fløde, rismel", "ris"),  # flour is no rice
        ("Boeuf bourguignon", "oksekød, kartoffelstivelse", "kartofler"),
        ("Mørbradgryde med kartoffelmos", None, None),
        ("Bolognese", "oksekød, tomat", "glutenfri pasta"),
        ("Karrysuppe", None, None),
        ("Pizza Margherita", None, None),
    ],
)
def test_a_ready_meal_says_when_the_rice_is_missing(name, declaration, needs):
    assert sides.needed(name, declaration) == needs
    meal = ReadyMeal(store="nemlig", id="1", name=name, price="40", protein="fjerkræ", needs=needs)
    found = sides.for_dish(dish(name, ready=meal), Profile())
    assert not needs or found[0] == needs


def test_soup_is_never_suggested_when_they_say_so_but_can_be_chosen():
    profile = Profile()
    assert any(sides.is_soup(r) for r in planner.dinner_pool(profile))
    profile.rules.no_soup = True
    assert not any(sides.is_soup(r) for r in planner.dinner_pool(profile, whole_collection=True))
    plan = planner.make_plan(Profile(), [], seed=1)
    assert planner.swap_dinner(plan, 1, profile, recipe_id="linsesuppe-gulerod")


def test_the_potato_pizza_is_gluten_free_in_every_version():
    versions = recipes_of("kartoffelpizza")
    assert {"meny"} < set(versions)
    assert all(is_gluten_free(r) for r in versions.values())
    for r in versions.values():  # flour, dough and husk are asked for as gluten-free
        for i in r.ingredients:
            if any(w in i.name for w in ("mel", "dej", "husk")):
                assert "glutenfri" in i.shop_name, i.name
    shown = view(find_dish("kartoffelpizza", None, Profile()), Profile())
    assert (
        shown.sides and view(versions["meny"], Profile()).origin == "Glutenfri opskrift fra MENY."
    )


def test_what_is_made_from_a_food_is_not_the_food():
    for food, product in [
        ("mango", "Mango chutney"),
        ("æble", "Æblejuice"),
        ("basilikum", "Basilikum pesto"),
    ]:
        assert not same_food(food, product) and not same_grocery(food, product)
    for food, product in [
        ("hakkede tomater", "Hakkede tomater i tomatjuice"),
        ("ananas", "Ananas i egen juice"),
        ("appelsiner", "Appelsiner til juice"),
        ("appelsiner", "Juiceappelsiner"),
        ("leverpostej", "Klassisk leverpostej"),
        ("hummus", "Hummus Classic"),
        ("hummus", "Hummus m. basilikumpesto"),
        ("skyr", "Skyr m. hindbærmarmelade"),
    ]:
        assert same_grocery(food, product)
    assert same_grocery("mango chutney", "Mango chutney")
    assert same_grocery("æblejuice", "Æblejuice 1 l")
