"""Turn a week plan into one shopping list."""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, Field

from .allergens import conflicts, of_ingredient
from .allergy import name_verdict, words
from .gluten import GlutenStatus, GlutenVerdict, classify
from .omit import leaves_out
from .ordinary import find_dish
from .planner import WeekPlan, about, to_buy, usable_leftovers
from .profile import Profile
from .recipes import Recipe, is_gluten_free
from .units import format_line, round_amount


class ShoppingItem(BaseModel):
    name: str
    amount: float
    unit: str
    line: str = Field(description="Linjen sendt til butikkerne, fx 'kartofler 2000 g'.")
    used_in: list[str]
    gluten: GlutenVerdict
    allergens: list[str] = Field(
        default_factory=list, description="Husstandens allergener, som varen skal tjekkes for."
    )


class DishConflict(BaseModel):
    """A dish in the plan that holds something the household must avoid: planned before they said
    so."""

    recipe_id: str
    name: str
    allergens: list[str]


class LeftOut(BaseModel):
    """What the household never buys, and the dishes that are made without it."""

    name: str
    dishes: list[str]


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
    pantry_allergy_check: list[str] = Field(
        default_factory=list,
        description="Ting I har hjemme, som tit har et af husstandens allergener.",
    )
    conflicts: list[DishConflict] = Field(default_factory=list)
    avoided: list[DishConflict] = Field(
        default_factory=list, description="Retter med noget, husstanden helst vil undgå."
    )

    disliked: list[DishConflict] = Field(
        default_factory=list,
        description="Retter med noget, husstanden ikke kan lide. ``allergens`` er deres ord.",
    )

    left_out: list[LeftOut] = Field(
        default_factory=list, description="Købes ikke, fordi husstanden undgår det."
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
    allergies = profile.allergies()
    pantry_check: set[str] = set()
    clash: dict[str, DishConflict] = {}
    avoided: dict[str, DishConflict] = {}
    avoids = profile.avoids()
    dislikes = profile.all_dislikes()
    disliked: dict[str, DishConflict] = {}
    maybe: dict[str, set[str]] = defaultdict(set)
    omit = profile.omitted()
    without: dict[str, set[str]] = defaultdict(set)

    def add(recipe: Recipe, factor: float) -> None:
        if profile.gluten_free and not is_gluten_free(recipe):
            # Planned while they had ordinary goods. Nothing is bought for it.
            clash[recipe.id] = DishConflict(
                recipe_id=recipe.id, name=recipe.name, allergens=["gluten"]
            )  # fmt: skip
            return
        if found := conflicts(recipe, allergies):
            clash[recipe.id] = DishConflict(
                recipe_id=recipe.id, name=recipe.name, allergens=found
            )  # fmt: skip
        if found := [word for word in dislikes if about(recipe, word)]:
            disliked[recipe.id] = DishConflict(
                recipe_id=recipe.id, name=recipe.name, allergens=found
            )  # fmt: skip
        if found := conflicts(recipe, avoids):
            avoided[recipe.id] = DishConflict(
                recipe_id=recipe.id, name=recipe.name, allergens=found
            )  # fmt: skip
        for ing in to_buy(recipe, plan).ingredients:
            if leaves_out(ing, omit):
                without[ing.name].add(recipe.name)
                continue
            name = ing.shop_name
            holds = set().union(*of_ingredient(ing)) & set(allergies) if allergies else set()
            if name.lower() in _ALWAYS_THERE:
                continue
            if ing.pantry or name.lower() in pantry or ing.name.lower() in pantry:
                skipped.add(ing.name)
                if profile.gluten_free and classify(name).status != GlutenStatus.SAFE:
                    unchecked.add(ing.name)
                if holds:
                    pantry_check.add(f"{ing.name} ({words(sorted(holds))})")
                continue
            key = (name, ing.unit)
            sums[key] += ing.amount * factor
            maybe[name] |= holds
            used[key].add(recipe.name)

    off = plan.skipped_dates()  # nothing is bought for the evenings they left out
    for dinner in plan.dinners:
        if dinner.skipped:
            continue
        recipe = find_dish(dinner.recipe_id, extra, profile)
        if recipe:
            add(recipe, dinner.cook_portions / recipe.servings)
    passed = plan.passed_dates()
    for mp in plan.madpakker:
        # Leftovers are already in the dinner's cook_portions.
        if mp.recipe_id and mp.date not in passed:
            recipe = find_dish(mp.recipe_id, extra, profile)
            if recipe:
                add(recipe, len(mp.members) / recipe.servings)

    for e in plan.extras:
        if e.date in off:
            continue
        recipe = find_dish(e.recipe_id, extra, profile)
        if recipe:
            add(recipe, e.portions / recipe.servings)

    # Left from the period before: buy only what is missing.
    have = {(c.name.lower(), c.unit): c.amount for c in usable_leftovers(plan, profile)}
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
            used_in=sorted(used[(name, unit)]), gluten=name_verdict(name, profile),
            allergens=[a for a in allergies if a in maybe[name]],
        ))  # fmt: skip
    return ShoppingList(
        plan_id=plan.id, items=[] if plan.emptied else items, skipped_pantry=sorted(skipped),
        pantry_gluten_check=sorted(unchecked), pantry_allergy_check=sorted(pantry_check),
        conflicts=list(clash.values()), avoided=list(avoided.values()),
        disliked=list(disliked.values()),
        left_out=[LeftOut(name=n, dishes=sorted(d)) for n, d in sorted(without.items())],
    )  # fmt: skip
