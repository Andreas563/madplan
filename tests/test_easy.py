"""Nem mad: only when asked for, and never a ready product that is not checked for gluten."""

from fastapi.testclient import TestClient

from madplan import choices, easy
from madplan.api import create_app
from madplan.basket import usable_products
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Profile
from madplan.recipes import VARIANTS, base_recipe, is_gluten_free
from madplan.variants import EASY
from madplan.variants.shortcuts import swaps_for

DISH = "fiskefrikadeller-kartofler"


def product(name, **more):
    return {"id": name, "name": name, "price": 30, "size": "500 g", "available": True,
            "category": "Fisk", **more}  # fmt: skip


def usable(*products):
    return [
        p["name"] for p in usable_products("fiskefrikadeller", list(products), Profile(), "nemlig")
    ]


def test_every_ready_thing_is_used():
    assert easy.needed() == easy.READY


def test_a_ready_product_must_be_checked():
    assert usable(product("Fiskefrikadeller")) == []  # could hold wheat
    assert usable(product("Glutenfri fiskefrikadeller")) == ["Glutenfri fiskefrikadeller"]


def test_the_easy_version_only_when_asked_and_bought():
    assert choices.pick(Profile(), DISH) != EASY
    assert choices.pick(Profile(), DISH, frozenset()) != EASY  # the store has not got them
    assert choices.pick(Profile(), DISH, easy.READY) == EASY


def test_nothing_is_ready_without_the_goods():
    assert easy.available(None, Profile()) == frozenset()


def test_what_the_recipe_is():
    recipes = choices.recipes_of(DISH)
    assert "ikke prøvekogt" in choices.origin(recipes[EASY])
    assert "Appens egen" in choices.origin(recipes[choices.OURS])


def test_a_plan_made_with_easy_food_keeps_it(tmp_path, monkeypatch):
    monkeypatch.setattr(easy, "available", lambda goods, profile: easy.READY)
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    c = TestClient(create_app(settings, DemoGateway()))
    c.headers["Authorization"] = "Bearer t"
    asked = c.post("/plans", json={"seed": 1, "easy": True}).json()
    assert asked["easy"] and "nem" in asked["variants"].values()
    usual = c.post("/plans", json={"seed": 1}).json()
    assert not usual["easy"] and "nem" not in usual["variants"].values()


def test_every_easy_version_is_the_same_dish():
    for dish, found in VARIANTS.items():
        if EASY in found:
            recipe, base = found[EASY], base_recipe(dish)
            assert (recipe.protein, recipe.kind) == (base.protein, base.kind), dish
            assert is_gluten_free(recipe) and len(recipe.steps) >= 2 and recipe.easy, dish
            assert recipe.minutes + recipe.oven_minutes <= base.minutes + base.oven_minutes, dish


def test_a_shortcut_by_rule_only_where_the_steps_fit():
    names = {"salat": 1.0, "løg": 2.0}
    assert [s.name for s in swaps_for(names, ["Skær løg i ringe."])] == ["salat"]
    assert [s.name for s in swaps_for(names, ["Hak løg."])] == ["salat", "løg"]


def test_the_search_words_find_nemligs_own_names():
    for wanted, name in (("løg i tern", "Løg i tern"), ("broccoli buketter", "Broccoli buketter")):
        found = product(name, category="Frost > Grøntsager")
        assert usable_products(wanted, [found], Profile(), "nemlig"), wanted
