from datetime import date, datetime

import pytest

from madplan.leftovers import Stock, freezable, fridge_days, tinned
from madplan.planner import Purchase, make_plan, note_freeze
from madplan.profile import Profile
from madplan.recipes import Ingredient, find


@pytest.mark.parametrize("seed", range(6))
def test_raw_meat_and_fish_never_wait_in_the_fridge(seed):
    """Every dinner with fresh meat or fish past its shelf life says to freeze it, also when it
    is the rest of a pack that an earlier dinner opened."""
    plan = make_plan(Profile(), [], week_start=date(2026, 12, 28), seed=seed, days=14)
    late = 0
    for day, dinner in enumerate(plan.dinners):
        for ing in find(dinner.recipe_id).ingredients:
            if freezable(ing) and not ing.pantry and not tinned(ing):
                assert (ing.name in dinner.freeze) == (day > fridge_days(ing))
                late += day > fridge_days(ing)
    assert late


@pytest.mark.parametrize(
    ("name", "group", "days"),
    [
        ("torskefilet", "fisk", 1), ("rejer", "fisk", 1), ("kyllingebryst", "fjerkræ", 2),
        ("hakket oksekød 8-12%", "rødt kød", 2), ("oksekød i tern", "rødt kød", 2),
        ("glutenfri medister", "rødt kød", 2), ("noget nyt kød", "rødt kød", 2),
        ("svinemørbrad", "rødt kød", 3), ("oksebøffer", "rødt kød", 3), ("bacon", "rødt kød", 7),
    ],
)  # fmt: skip
def test_how_long_raw_meat_waits_in_the_fridge(name, group, days):
    ing = Ingredient(name=name, amount=400, unit="g", group=group)
    dish = find(make_plan(Profile(), [], seed=1).dinners[0].recipe_id)
    dish = dish.model_copy(update={"ingredients": [ing]})
    assert Stock().to_freeze(dish, days) == []
    assert Stock().to_freeze(dish, days + 1) == [name]


def test_a_tin_is_never_frozen_and_its_rest_is_not_used_days_later():
    tuna = Ingredient(name="tun i vand", amount=100, unit="g", group="fisk")
    dish = find(make_plan(Profile(), [], seed=1).dinners[0].recipe_id)
    dish = dish.model_copy(update={"ingredients": [tuna]})
    stock = Stock()
    assert stock.take(dish, 0, 1) == ([], [])
    assert stock.usable(tuna, 2) > 0
    assert stock.take(dish, 5, 1) == ([], [])


def test_what_to_freeze_follows_the_day_the_food_arrives():
    start = date(2026, 12, 28)
    plan = make_plan(Profile(), [], week_start=start, seed=1, days=7)

    def arrives(at: date, **more):
        bought = Purchase(store="nemlig", at=datetime(at.year, at.month, at.day), **more)
        noted = note_freeze(plan.model_copy(update={"purchase": bought}), Profile())
        return [bool(d.freeze) for d in noted.dinners]

    def expected(offset: int):
        out = []
        for n, d in enumerate(plan.dinners):
            meat = [i for i in find(d.recipe_id).ingredients if freezable(i) and not tinned(i)]
            out.append(not d.leftover and any(n + offset > fridge_days(i) for i in meat))
        return out

    early = date(2026, 12, 24)
    assert arrives(early, auto=True, delivery=date(2026, 12, 30)) == expected(-2)
    assert arrives(early, auto=True, delivery=date(2026, 12, 26)) == expected(2)
    assert arrives(early, auto=True) == expected(0)  # ordered early, delivery not told
    assert arrives(early) == expected(1)  # they say so themselves: maybe the day before
    assert arrives(date(2026, 12, 31)) == expected(0)  # marked late, eaten since Monday
