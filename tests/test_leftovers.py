from datetime import date

import pytest

from madplan.leftovers import freezable, shelf_days
from madplan.planner import make_plan
from madplan.profile import Profile
from madplan.recipes import find


@pytest.mark.parametrize("seed", range(6))
def test_raw_meat_and_fish_never_wait_in_the_fridge(seed):
    """Every dinner with fresh meat or fish past its shelf life says to freeze it, also when it
    is the rest of a pack that an earlier dinner opened."""
    plan = make_plan(Profile(), [], week_start=date(2026, 12, 28), seed=seed, days=14)
    late = 0
    for day, dinner in enumerate(plan.dinners):
        for ing in find(dinner.recipe_id).ingredients:
            if freezable(ing) and not ing.pantry and day > shelf_days(ing):
                assert ing.name in dinner.freeze
                late += 1
    assert late
