"""The app's own recipes are only chosen by it when the household asks."""

from datetime import date

import pytest

from madplan import choices, planner
from madplan.profile import Profile
from madplan.recipes import VARIANTS

WEEK = date(2026, 12, 28)


def _profile(**rules) -> Profile:
    return Profile(rules={"offers_only": False, **rules})


def _plan(profile: Profile, **more) -> tuple[planner.WeekPlan, list]:
    recipes = choices.for_household(
        profile, [], ready=frozenset() if more.get("easy_food") else None
    )
    plan = planner.make_plan(profile, week_start=WEEK, extra_recipes=recipes, seed=1, **more)
    return plan, planner.dinner_pool(profile, recipes)


def test_off_by_default():
    assert Profile().rules.own_recipes is False


@pytest.mark.parametrize("easy", [False, True])
def test_only_known_recipes_are_planned(easy):
    plan, pool = _plan(_profile(plan_days=14), easy_food=easy)
    known = {r.id: r for r in pool}
    for dinner in plan.dinners:
        assert known[dinner.recipe_id].source, dinner.name
        assert known[dinner.recipe_id].variant != "nem"


def test_suggestions_and_swaps_are_known_too():
    profile = _profile()
    plan, pool = _plan(profile)
    recipes = choices.for_household(profile, [])
    found = planner.suggest_dinners(plan, 0, profile, extra_recipes=recipes, seed=1)
    assert found and {s.recipe_id for s in found} <= {r.id for r in pool}


def test_easy_food_is_quick_known_food():
    profile = _profile()
    for dish, found in VARIANTS.items():
        quick = [r for k, r in found.items() if k != "nem" and r.source and r.minutes <= 30]
        if quick:
            key = choices.pick(profile, dish, ready=frozenset())
            assert choices.recipes_of(dish)[key].minutes <= 30, dish


def test_own_recipes_again_with_the_switch():
    on, off = _profile(own_recipes=True), _profile()
    assert len(planner.dinner_pool(on, choices.for_household(on, []))) > len(
        planner.dinner_pool(off, choices.for_household(off, []))
    )


def test_own_recipes_can_still_be_chosen_by_hand():
    profile = _profile()
    everything = planner.dinner_pool(profile, by_hand=True)
    own = next(r for r in everything if not r.source)
    plan, _ = _plan(profile)
    changed = planner.swap_dinner(plan, 0, profile, recipe_id=own.id)
    assert changed.dinners[0].recipe_id == own.id


def test_too_few_dishes_names_the_setting():
    profile = _profile(plan_days=14)
    recipes = choices.for_household(profile, [])
    whole = planner.dinner_pool(profile, recipes, whole_collection=True)
    keep = [r.id for r in planner.dinner_pool(profile, recipes)][:3]
    profile.excluded_recipes = [r.id for r in whole if r.id not in keep]
    plan, _ = _plan(profile)
    assert any("Appens egne retter" in w for w in plan.warnings)
