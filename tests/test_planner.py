from datetime import date

import pytest

from madplan import planner, shopping
from madplan.demo import DemoGateway
from madplan.gluten import GlutenStatus
from madplan.offers import parse_offers
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import find

MONDAY = date(2026, 12, 28)


async def demo_offers(profile):
    raw = await DemoGateway().call("list_offers", {"stores": profile.stores})
    return parse_offers(raw, profile)[0]


def recipes_of(plan):
    return [find(d.recipe_id) for d in plan.dinners]


@pytest.mark.parametrize("seed", range(10))
async def test_plan_follows_rules(seed):
    profile = Profile()
    plan = planner.make_plan(profile, await demo_offers(profile), week_start=MONDAY, seed=seed)
    recipes = recipes_of(plan)
    assert len(recipes) == 7 and len({r.id for r in recipes}) == 7
    assert sum(r.protein == "fisk" for r in recipes) >= 2
    assert sum(r.vegetarian for r in recipes) >= 2
    assert sum(r.protein == "rødt kød" for r in recipes) <= 2
    assert all(planner.is_gluten_free(r) for r in recipes)
    assert plan.dinners[0].weekday == "mandag"


async def test_dislikes_are_never_planned():
    profile = Profile(dislikes=["laks", "kylling"])
    for seed in range(10):
        plan = planner.make_plan(profile, [], week_start=MONDAY, seed=seed)
        for r in recipes_of(plan):
            text = (r.name + " ".join(i.name for i in r.ingredients)).lower()
            assert "laks" not in text and "kylling" not in text


async def test_wish_pins_a_day():
    profile = Profile(wishes=["tacos fredag"])
    plan = planner.make_plan(profile, [], week_start=MONDAY, seed=1)
    assert "taco" in plan.dinners[4].name.lower()


async def test_offers_only_prefers_offers():
    profile = Profile()
    offers = await demo_offers(profile)
    plan = planner.make_plan(profile, offers, week_start=MONDAY, seed=3)
    on_offer = [d for d in plan.dinners if d.reason == "Hovedingrediensen er på tilbud."]
    assert len(on_offer) >= 4
    # Bread on offer has gluten and is never used.
    assert all("hvede" not in h.product.lower() for d in plan.dinners for h in d.offers)


async def test_without_offers_warns_when_offers_only():
    plan = planner.make_plan(Profile(), [], week_start=MONDAY, seed=1)
    assert any("Tilbud" in w for w in plan.warnings)


async def test_madpakke_uses_leftovers_and_gluten_free_bread():
    profile = Profile(
        members=[Member(name="A", madpakke=True), Member(name="B", celiac=True, madpakke=True)],
        rules=PlanRules(offers_only=False),
    )
    plan = planner.make_plan(profile, [], week_start=MONDAY, seed=4)
    assert len(plan.madpakker) == 5
    for mp in plan.madpakker:
        if mp.leftovers_from:
            dinner = next(d for d in plan.dinners if d.recipe_id == mp.leftovers_from)
            assert dinner.cook_portions > dinner.portions
    items = shopping.build(plan, profile)
    assert all(i.gluten.status != GlutenStatus.CONTAINS for i in items.items)


async def test_shopping_list_scales_and_skips_pantry():
    profile = Profile(rules=PlanRules(offers_only=False))
    plan = planner.make_plan(profile, [], week_start=MONDAY, seed=5)
    items = shopping.build(plan, profile)
    names = {i.name for i in items.items}
    assert "olivenolie" not in names and "salt" not in names
    assert all(i.amount > 0 for i in items.items)
    assert all(i.line.endswith((" g", " ml", " stk")) for i in items.items)


async def test_swap_dinner_keeps_kind():
    profile = Profile(rules=PlanRules(offers_only=False))
    plan = planner.make_plan(profile, [], week_start=MONDAY, seed=6)
    day = next(i for i, d in enumerate(plan.dinners) if d.protein == "fisk")
    swapped = planner.swap_dinner(plan, day, profile, seed=1)
    assert swapped.dinners[day].recipe_id != plan.dinners[day].recipe_id
    assert swapped.dinners[day].protein == "fisk"


def test_new_plan_keeps_chosen_days_and_avoids_the_rest():
    from madplan.planner import make_plan
    from madplan.profile import Profile

    profile = Profile()
    first = make_plan(profile, [], seed=3)
    keep = {0: first.dinners[0].recipe_id, 4: first.dinners[4].recipe_id}
    avoid = [d.recipe_id for d in first.dinners]
    second = make_plan(profile, [], seed=4, keep=keep, avoid=avoid)
    assert second.dinners[0].recipe_id == keep[0]
    assert second.dinners[4].recipe_id == keep[4]
    assert second.dinners[0].reason == "I beholdt den fra sidste plan."
    others = {d.recipe_id for n, d in enumerate(second.dinners) if n not in keep}
    assert len(others & set(avoid)) <= 1  # new dishes, as far as the rules allow


def test_plan_length_and_leftovers():
    from madplan.leftovers import Stock
    from madplan.planner import make_plan
    from madplan.profile import Profile
    from madplan.recipes import DINNERS

    for days in (3, 7, 10, 14):
        plan = make_plan(Profile(), [], seed=5, days=days)
        assert plan.days == days == len(plan.dinners)
        assert len({d.recipe_id for d in plan.dinners}) == days  # no repeats
        assert [d.date for d in plan.dinners] == sorted({d.date for d in plan.dinners})

    # Leftovers from an opened pack are reused, and fresh fish late in the period is frozen.
    long = make_plan(Profile(), [], seed=5, days=10)
    assert any(d.uses_leftovers for d in long.dinners)
    for n, d in enumerate(long.dinners):
        if d.protein == "fisk" and n > 2:
            assert d.freeze, d

    # A potato dish after another potato dish uses the rest of the bag.
    potato = [r for r in DINNERS if any("kartof" in i.shop_name for i in r.ingredients)]
    stock = Stock()
    stock.take(potato[0], 0, 0.5)
    assert stock.score(potato[1], 1, 0.5) > 0
    reused, _ = stock.take(potato[1], 1, 0.5)
    assert any("kartof" in x for x in reused)


def test_spinach_dish_goes_early():
    from madplan.leftovers import Stock
    from madplan.recipes import DINNERS

    spinach = next(r for r in DINNERS if any("spinat" in i.shop_name for i in r.ingredients))
    assert Stock().score(spinach, 9, 0.5) < Stock().score(spinach, 0, 0.5)
