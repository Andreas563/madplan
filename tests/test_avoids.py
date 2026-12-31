""" "Helst undgå": a wish, not an allergy. It never softens an allergy or the gluten check."""

import asyncio
import json
from datetime import date

import pytest
from pydantic import ValidationError

from madplan import ai, allergens, basket, planner, shopping
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import KNOWN, all_recipes, find

START = date(2027, 1, 4)


def family(avoids=(), allergies=(), **more):
    people = [Member(name="Voksen 1", avoids=list(avoids)),
              Member(name="Kim", allergies=list(allergies), madpakke=True)]  # fmt: skip
    return Profile(members=people, **more)


def holds(recipe_id, *asked):
    return allergens.conflicts(find(recipe_id), list(asked))


def test_allergy_is_the_default_and_the_strictest_wins():
    assert (
        Profile(members=[Member.model_validate({"name": "a", "allergies": ["mælk"]})]).avoids()
        == []
    )
    both = family(["mælk", "æg"], ["mælk"])
    assert both.allergies() == ["mælk"] and both.avoids() == ["æg"]
    same = Profile(members=[Member(name="a", allergies=["æg"], avoids=["æg"])])
    assert same.allergies() == ["æg"] and same.avoids() == []
    assert not any(holds(r.id, "mælk") for r in planner.dinner_pool(both))


def test_gluten_can_never_be_softer():
    with pytest.raises(ValidationError):
        Member(name="a", avoids=["gluten"])


@pytest.mark.parametrize("allergen", ["mælk", "æg", "fisk", "nødder", "soja", "selleri"])
def test_the_plan_avoids_it_when_it_can(allergen):
    for seed in range(3):
        plan = planner.make_plan(family([allergen]), week_start=START, seed=seed)
        assert not [d.name for d in plan.dinners if holds(d.recipe_id, allergen)]
        made = [m.recipe_id or m.leftovers_from for m in plan.madpakker]
        assert not [m for m in made if holds(m, allergen)]


def test_nothing_changes_for_those_who_do_not_use_it():
    a = planner.make_plan(family(), week_start=START, seed=4)
    b = planner.make_plan(family(["lupin"]), week_start=START, seed=4)
    assert [d.recipe_id for d in a.dinners] == [d.recipe_id for d in b.dinners]


def test_too_few_dishes_uses_one_and_says_so():
    few = [a for a in allergens.ALLERGENS if a not in ("gluten", "lupin")]
    profile = family(few, excluded_recipes=[r.id for r in KNOWN])  # leaves too few
    plan = planner.make_plan(profile, week_start=START, seed=1, days=14)
    used = [d for d in plan.dinners if holds(d.recipe_id, *few)]
    assert len(plan.dinners) == 14 and used
    assert all("ikke nok andre" in d.reason for d in used if not d.leftover)
    listed = {c.recipe_id for c in shopping.build(plan, profile).avoided}
    assert {d.recipe_id for d in used} <= listed
    # An allergy next to it is still never broken.
    strict = planner.make_plan(family(few, ["mælk"]), week_start=START, seed=1, days=14)
    assert not [d for d in strict.dinners if holds(d.recipe_id, "mælk")]


def test_a_dish_they_choose_is_theirs_to_have():
    profile = family(
        ["mælk"], favourite_recipes=["it-lasagne"], rules=PlanRules(max_cook_minutes=None)
    )
    plan = planner.make_plan(profile, week_start=START, seed=1)
    assert "it-lasagne" in [d.recipe_id for d in plan.dinners]
    plain = planner.make_plan(family(["mælk"]), week_start=START, seed=1)
    swapped = planner.swap_dinner(plain, 0, family(["mælk"]), recipe_id="it-lasagne")
    built = shopping.build(swapped, family(["mælk"]))
    assert [c.recipe_id for c in built.avoided] == ["it-lasagne"] and not built.conflicts
    with pytest.raises(ValueError, match="mælk"):
        planner.swap_dinner(plain, 0, family((), ["mælk"]), recipe_id="it-lasagne")
    for seed in range(5):
        other = planner.swap_dinner(swapped, 0, family(["mælk"]), seed=seed)
        assert not holds(other.dinners[0].recipe_id, "mælk")


def pick(profile, item, *products):
    found = [
        {"id": str(n), "line_total": p["price"], "quantity": 1, **p} for n, p in enumerate(products)
    ]
    raw = {"stores": {"nemlig": {"lines": [{"item": item, "candidates": found}]}}}
    return basket.analyse(raw, profile).stores[0].lines[0]


def test_ordinary_yoghurt_before_lactose_free():
    free = {"name": "Græsk yoghurt laktosefri", "price": "15", "size": "500 g"}
    plain = {"name": "Græsk yoghurt 10%", "price": "25", "size": "500 g"}
    marked = {
        "name": "Græsk yoghurt 10%",
        "brand": "Arla LactoFREE",
        "price": "15",
        "size": "500 g",
    }
    line = "græsk yoghurt 500 g"
    assert pick(family(), line, free, plain).product.name == plain["name"]
    assert pick(family(), line, marked, plain).product.id == "1"
    assert pick(family(), line, free).product.name == free["name"]
    assert pick(family(["mælk"]), line, free, plain).product.name == free["name"]


def test_a_product_without_it_goes_first_but_it_is_not_stopped():
    soy = {"name": "Bouillon", "price": "10", "declaration": "Vand, salt, sojaprotein, løg, gær"}
    none = {"name": "Bouillon", "price": "20", "declaration": "Vand, salt, løg, gær, peber"}
    assert pick(family(["soja"]), "bouillon 1 stk", soy, none).product.id == "1"
    assert (
        pick(family(["soja"]), "bouillon 1 stk", soy).status
        == pick(family(), "bouillon 1 stk", soy).status
    )


def test_the_ai_is_not_told_and_they_come_last(tmp_path):
    asked = []

    class Asker:
        async def ask(self, model, system, user):
            asked.append(system + user)
            text = json.dumps({"known": list(range(40)), "recipes": []})
            return ai.Reply(text=text, input_tokens=10, output_tokens=10)

    def run(profile):
        budget = ai.Budget(tmp_path / "ai.json", 5.0)
        suggester = ai.Suggester(Asker(), next(iter(ai.PRICES)), budget)
        return asyncio.run(suggester.suggest("noget godt", profile, all_recipes()))

    run(family())
    answer = run(family(["mælk"]))
    assert asked[0] == asked[1] and answer.allergic == 0
    has = [bool(holds(r.id, "mælk")) for r in answer.known]
    assert has == sorted(has) and sum(has) == len(answer.avoided)
