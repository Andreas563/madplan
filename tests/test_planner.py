from datetime import date
from itertools import pairwise

import pytest

from madplan import planner, shopping
from madplan.demo import DemoGateway
from madplan.gluten import GlutenStatus
from madplan.offers import parse_offers
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import DINNERS, find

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
    from madplan.profile import Profile

    profile = Profile()
    first = planner.make_plan(profile, [], seed=3)
    keep = {0: first.dinners[0].recipe_id, 4: first.dinners[4].recipe_id}
    avoid = [d.recipe_id for d in first.dinners]
    second = planner.make_plan(profile, [], seed=4, keep=keep, avoid=avoid)
    assert second.dinners[0].recipe_id == keep[0]
    assert second.dinners[4].recipe_id == keep[4]
    assert second.dinners[0].reason == "I beholdt den fra sidste plan."
    others = {d.recipe_id for n, d in enumerate(second.dinners) if n not in keep}
    assert len(others & set(avoid)) <= 1  # new dishes, as far as the rules allow


def test_plan_length_and_leftovers():
    from madplan.leftovers import Stock
    from madplan.profile import Profile
    from madplan.recipes import DINNERS

    for days in (3, 7, 10, 14):
        plan = planner.make_plan(Profile(), [], seed=5, days=days)
        assert plan.days == days == len(plan.dinners)
        assert len({d.recipe_id for d in plan.dinners}) == days  # no repeats
        assert [d.date for d in plan.dinners] == sorted({d.date for d in plan.dinners})

    # Leftovers from an opened pack are reused, and fresh fish late in the period is frozen.
    long = planner.make_plan(Profile(), [], seed=5, days=10)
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


# Cook double so the next day is leftovers --------------------------------------------------


def _leftover_plan(n=2, days=7, seed=3):
    from madplan.profile import Profile

    profile = Profile()
    profile.rules.offers_only = False
    return profile, planner.make_plan(
        profile, [], seed=seed, days=days, leftover_dinners=n, madpakke=False
    )


def test_leftover_days_follow_a_dish_that_keeps():
    from madplan.recipes import find

    _, plan = _leftover_plan()
    leftover = [i for i, d in enumerate(plan.dinners) if d.leftover]
    assert len(leftover) == 2
    for i in leftover:
        d, cook = plan.dinners[i], plan.dinners[i - 1]
        assert d.recipe_id == cook.recipe_id and not cook.leftover
        assert find(d.recipe_id).leftovers_ok
        assert d.cook_portions == 0
        assert cook.cook_portions == cook.portions + d.portions


def test_shopping_buys_for_both_days_once():
    from madplan import shopping

    profile, plan = _leftover_plan(n=0)
    i = next(n for n, d in enumerate(plan.dinners[:-1]) if not d.leftover)
    from madplan.planner import set_leftovers

    before = shopping.build(plan, profile, [])
    doubled = set_leftovers(plan, i, True, profile)
    after = shopping.build(doubled, profile, [])
    assert doubled.dinners[i + 1].leftover
    assert doubled.dinners[i].cook_portions == 2 * plan.dinners[i].portions
    assert before != after  # the next day's own dish is gone, the doubled one counts twice


def test_leftovers_can_be_turned_off_again():
    from madplan.planner import set_leftovers

    profile, plan = _leftover_plan(n=1)
    i = next(n for n, d in enumerate(plan.dinners) if d.leftover)
    back = set_leftovers(plan, i - 1, False, profile)
    assert not back.dinners[i].leftover
    assert back.dinners[i].recipe_id != back.dinners[i - 1].recipe_id
    assert back.dinners[i].cook_portions == back.dinners[i].portions
    assert back.dinners[i - 1].cook_portions == back.dinners[i - 1].portions


def test_no_leftovers_unless_asked():
    _, plan = _leftover_plan(n=0)
    assert not any(d.leftover for d in plan.dinners)


def test_every_recipe_has_a_reheat_guide():
    from madplan.recipes import DINNERS

    assert all(r.leftovers_guide and "🔥" in r.leftovers_guide for r in DINNERS)


def test_carried_leftovers_are_not_bought_again():
    from madplan import shopping
    from madplan.planner import CarryItem
    from madplan.profile import Profile

    profile = Profile()
    profile.rules.offers_only = False
    plan = planner.make_plan(profile, [], seed=4, madpakke=False)
    items = shopping.build(plan, profile, [])
    first = items.items[0] if hasattr(items, "items") else None
    assert first is not None
    carried = [CarryItem(name=first.name, unit=first.unit, amount=first.amount * 10, good_until=6)]
    again = planner.make_plan(profile, [], seed=4, madpakke=False, carried=carried)
    names = [i.name for i in shopping.build(again, profile, []).items]
    assert first.name not in names


def test_carry_over_drops_what_has_spoiled():
    from datetime import date, datetime

    from madplan.planner import CarryItem, Purchase, carry_over
    from madplan.profile import Profile

    profile = Profile()
    profile.rules.offers_only = False
    prev = planner.make_plan(profile, [], seed=1, week_start=date(2026, 12, 28), madpakke=False)
    prev.left_after = [
        CarryItem(name="spinat", unit="g", amount=100, good_until=3),
        CarryItem(name="kartofler", unit="g", amount=700, good_until=21),
        CarryItem(name="hakket oksekød", unit="g", amount=200, good_until=2, freezable=True),
    ]
    assert carry_over(prev, date(2027, 1, 4)) == []  # not bought
    prev.purchase = Purchase(store="nemlig", at=datetime(2026, 12, 27, 10))
    kept = {c.name: c for c in carry_over(prev, date(2027, 1, 4))}
    assert "spinat" not in kept
    assert kept["kartofler"].good_until == 14
    assert "hakket oksekød" not in kept  # raw mince: only if frozen, so we do not count on it
    assert carry_over(prev, date(2027, 2, 1)) == []  # not the week right after
    assert carry_over(prev, date(2027, 1, 11)) == []  # a week without a plan in between


def test_pantry_items_that_need_a_gluten_check_are_listed():
    from madplan import shopping

    profile, plan = _leftover_plan(n=0)
    result = shopping.build(plan, profile, [])
    # spices and blends are at home, so the app never checks them: they must be shown
    assert set(result.pantry_gluten_check) <= set(result.skipped_pantry)
    assert any(n in result.pantry_gluten_check for n in ("spidskommen", "karry", "paprika",
                                                          "garam masala", "kartoffelmel",
                                                          "gurkemeje", "røget paprika"))  # fmt: skip


def _clashes(plan, before=None):
    """Neighbours from the same cuisine that are not planned leftovers."""
    kitchens = [find(before).kitchen if before else None]
    for d in plan.dinners:
        if not d.leftover:
            kitchens.append(find(d.recipe_id).kitchen)
    return [a for a, b in pairwise(kitchens) if a and a == b]


@pytest.mark.parametrize("days", [5, 7, 14])
async def test_never_the_same_cuisine_two_days_in_a_row(days):
    offers = await demo_offers(Profile())
    for seed in range(40):
        for leftovers in (0, 2):
            plan = planner.make_plan(Profile(likes=["mexicansk"]), offers, seed=seed, days=days,
                             leftover_dinners=leftovers,
                             eaten_before={-1: "tacos-okse-boenner"})  # fmt: skip
            assert not _clashes(plan, "tacos-okse-boenner"), [d.name for d in plan.dinners]


def test_swap_keeps_the_cuisines_apart():
    for seed in range(20):
        plan = planner.make_plan(Profile(), seed=seed)
        for day in range(7):
            assert not _clashes(planner.swap_dinner(plan, day, Profile(), seed=seed))


def test_last_dinners_come_from_the_week_before():
    old = planner.make_plan(Profile(), week_start=date(2026, 12, 21), seed=1)
    seen = planner.last_dinners(old, date(2026, 12, 28))
    assert seen == {n: old.dinners[7 + n].recipe_id for n in range(-7, 0)}
    assert planner.last_dinners(old, date(2027, 1, 11)) == {}


def test_wishes_without_a_weekday_count():
    for seed in range(10):
        plan = planner.make_plan(Profile(wishes=["noget med laks", "suppe"]), seed=seed)
        ids = [d.recipe_id for d in plan.dinners]
        assert "ovnlaks-kartofler-broccoli" in ids
        assert "kyllingesuppe-ris" in ids
        assert not plan.warnings or "Tilbud" in plan.warnings[0]


def test_wishes_the_app_cannot_use_are_said():
    plan = planner.make_plan(Profile(wishes=["pizza fredag", "ikke fisk"]), seed=1)
    assert any("pizza fredag" in w for w in plan.warnings)
    assert any("ikke fisk" in w for w in plan.warnings)


def test_every_dinner_has_a_dish_and_a_base():
    assert all(r.dish and r.base for r in DINNERS)


def test_last_weeks_dishes_are_not_repeated():
    old = planner.make_plan(Profile(), week_start=date(2026, 12, 21), seed=1)
    seen = planner.last_dinners(old, date(2026, 12, 28))
    for seed in range(10):
        new = planner.make_plan(Profile(), week_start=date(2026, 12, 28), seed=seed,
                                eaten_before=seen)  # fmt: skip
        assert len({d.recipe_id for d in new.dinners} & set(seen.values())) <= 1
