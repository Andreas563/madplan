"""Turn a week plan into one shopping list."""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, Field

from .gluten import GlutenStatus, GlutenVerdict, classify
from .planner import WeekPlan
from .profile import Profile
from .recipes import Recipe, find, is_gluten_free
from .units import format_line, round_amount


class ShoppingItem(BaseModel):
    name: str
    amount: float
    unit: str
    line: str = Field(description="Linjen sendt til butikkerne, fx 'kartofler 2000 g'.")
    used_in: list[str]
    gluten: GlutenVerdict


class ShoppingList(BaseModel):
    plan_id: str
    items: list[ShoppingItem]
    skipped_pantry: list[str] = Field(default_factory=list)
    pantry_gluten_check: list[str] = Field(
        default_factory=list,
        description=(
            "Ting I har hjemme, som appen ikke køber og derfor ikke tjekker: de skal være "
            "glutenfri (fx krydderiblandinger)."
        ),
    )

    @property
    def lines(self) -> list[str]:
        return [i.line for i in self.items]


_ALWAYS_THERE = {"vand", "salt", "peber"}  # nothing to buy, and nothing to check


def build(plan: WeekPlan, profile: Profile, extra: list[Recipe] | None = None) -> ShoppingList:
    pantry = {p.lower() for p in profile.pantry}
    tolerance = profile.rules.pack_tolerance
    sums: dict[tuple[str, str], float] = defaultdict(float)
    used: dict[tuple[str, str], set[str]] = defaultdict(set)
    skipped: set[str] = set()
    unchecked: set[str] = set()

    def add(recipe: Recipe, factor: float) -> None:
        if not is_gluten_free(recipe):
            return  # no plan can hold one, but nothing may be bought for it if that ever fails
        for ing in recipe.ingredients:
            name = ing.shop_name
            if name.lower() in _ALWAYS_THERE:
                continue
            if ing.pantry or name.lower() in pantry or ing.name.lower() in pantry:
                skipped.add(ing.name)
                if classify(name).status != GlutenStatus.SAFE:
                    unchecked.add(ing.name)
                continue
            key = (name, ing.unit)
            sums[key] += ing.amount * factor
            used[key].add(recipe.name)

    for dinner in plan.dinners:
        recipe = find(dinner.recipe_id, extra)
        if recipe:
            add(recipe, dinner.cook_portions / recipe.servings)
    for mp in plan.madpakker:
        if mp.recipe_id:  # leftovers are already in the dinner's cook_portions
            recipe = find(mp.recipe_id, extra)
            if recipe:
                add(recipe, len(mp.members) / recipe.servings)

    for e in plan.extras:
        recipe = find(e.recipe_id, extra)
        if recipe:
            add(recipe, e.portions / recipe.servings)

    # Left from the period before: buy only what is missing.
    have = {(c.name.lower(), c.unit): c.amount for c in plan.carried}
    for key in list(sums):
        left = have.get((key[0].lower(), key[1]), 0.0)
        if left > 0:
            sums[key] = max(0.0, sums[key] - left)
            used[key].add("rester fra sidste uge")

    items = []
    for (name, unit), amount in sorted(sums.items()):
        rounded = round_amount(amount, unit, tolerance)
        if rounded <= 0:
            continue
        items.append(ShoppingItem(
            name=name, amount=rounded, unit=unit, line=format_line(name, rounded, unit),
            used_in=sorted(used[(name, unit)]), gluten=classify(name),
        ))  # fmt: skip
    return ShoppingList(
        plan_id=plan.id, items=items, skipped_pantry=sorted(skipped),
        pantry_gluten_check=sorted(unchecked),
    )  # fmt: skip
