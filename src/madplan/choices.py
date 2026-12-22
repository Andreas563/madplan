"""Which recipe a household gets for a dish: the one it chose, else its preferred source.

The gluten check and the allergies go before any choice. A recipe that holds an allergen is passed
over for the next one, also when it was chosen before the allergy was set.

A plan remembers the recipes it was made with (``WeekPlan.variants``). So a new choice, or a new
version of the app, never changes what a household has already bought for.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .allergens import conflicts
from .omit import left_out, spoils
from .planner import WeekPlan, is_disliked
from .profile import Profile
from .recipes import VARIANTS, Recipe, base_recipe, is_gluten_free
from .variants import OURS, SOURCES, source_of


class Option(BaseModel):
    key: str
    name: str = Field(description="Kilden, fx Valdemarsro.")
    url: str | None = None
    minutes: int
    chosen: bool
    allergens: list[str] = Field(
        description="Husstandens allergener i den. Så kan den ikke vælges."
    )
    avoided: list[str] = Field(description="Det, husstanden helst undgår, som er i den.")


class RecipeView(Recipe):
    left_out: list[str] = Field(
        default_factory=list, description="Ingredienser, husstanden aldrig køber: laves uden."
    )
    options: list[Option] = Field(
        default_factory=list, description="Opskrifterne, der kan vælges mellem til retten."
    )


class Source(BaseModel):
    key: str
    name: str
    dishes: int = Field(description="Så mange retter har en opskrift derfra.")


def sources() -> list[Source]:
    """What "foretrukken opskrift" can be, the first one first."""
    count = {
        key: sum(any(source_of(k) == key for k in found) for found in VARIANTS.values())
        for key in SOURCES
    }
    listed = [Source(key=k, name=SOURCES[k][0], dishes=n) for k, n in count.items() if n]
    return [*listed, Source(key=OURS, name="Appens egne", dishes=len(VARIANTS))]


def recipes_of(dish: str) -> dict[str, Recipe]:
    """{key: recipe} for a dish with more than one. The app's own is last."""
    found = VARIANTS.get(dish)
    if not found:
        return {}
    ours = base_recipe(dish)
    return {**found, OURS: ours} if ours and is_gluten_free(ours) else dict(found)


def pick(profile: Profile, dish: str) -> str:
    """The key of the recipe this household gets for a dish."""
    recipes = recipes_of(dish)
    if not recipes:
        return OURS
    allergies, avoids = profile.allergies(), profile.avoids()
    safe = [k for k, r in recipes.items() if not conflicts(r, allergies)]
    own_choice = profile.recipe_choices.get(dish)
    if own_choice in safe:
        return own_choice
    # Python keeps the order of equals, so the sources stay in their own order after the first.
    order = sorted(safe or recipes, key=lambda k: source_of(k) != profile.recipe_source)
    dislikes, limit = profile.all_dislikes(), profile.rules.max_cook_minutes

    def suits(recipe: Recipe) -> bool:
        return (
            not conflicts(recipe, avoids)
            and not is_disliked(recipe, dislikes)
            and not spoils(recipe, profile.omitted())
            and (limit is None or recipe.minutes <= limit)
        )

    return next((k for k in order if suits(recipes[k])), order[0])


def _dishes(plan: WeekPlan) -> set[str]:
    return {d.recipe_id for d in plan.dinners} | {e.recipe_id for e in plan.extras}


def for_household(
    profile: Profile, own: list[Recipe], plan: WeekPlan | None = None
) -> list[Recipe]:
    """The household's own recipes and the chosen variants, to give to the planner and the
    shopping list. With ``plan``: its dishes keep the recipes it was made with."""
    kept = {d: plan.variants.get(d, OURS) for d in _dishes(plan)} if plan else {}
    chosen = ((dish, kept.get(dish) or pick(profile, dish)) for dish in VARIANTS)
    return [*own, *(r for dish, key in chosen if (r := VARIANTS[dish].get(key)))]


def remember(plan: WeekPlan, recipes: list[Recipe]) -> WeekPlan:
    """The plan with a note of which recipe each dish was planned with."""
    used = {r.id: r.variant for r in recipes if r.variant}
    return plan.model_copy(update={"variants": {d: used[d] for d in _dishes(plan) if d in used}})


def view(recipe: Recipe, profile: Profile) -> RecipeView:
    now = recipe.variant or OURS
    options = [
        Option(
            key=key, name=r.source.name if r.source else "Appens egen",
            url=r.source.url if r.source else None, minutes=r.minutes, chosen=key == now,
            allergens=conflicts(r, profile.allergies()), avoided=conflicts(r, profile.avoids()),
        )
        for key, r in recipes_of(recipe.id).items()
    ]  # fmt: skip
    without = left_out(recipe, profile.omitted())
    return RecipeView(**dict(recipe), options=options, left_out=without)
