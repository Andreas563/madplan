"""Which recipe a household gets for a dish: the one it chose, else its preferred source.

The gluten check and the allergies go before any choice. A recipe that holds an allergen is passed
over for the next one, also when it was chosen before the allergy was set.

A plan remembers the recipes it was made with (``WeekPlan.variants``). So a new choice, or a new
version of the app, never changes what a household has already bought for.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from . import sides
from .allergens import conflicts
from .easy import READY
from .nutrition import Nutrition
from .omit import left_out, spoils
from .ordinary import term
from .planner import QUICK, WeekPlan, is_disliked
from .profile import Pin, Profile
from .ready import recipe_of
from .recipes import VARIANTS, ReadyMeal, Recipe, base_recipe, is_gluten_free
from .variants import ALREADY_EASY, EASY, OURS, SOURCES, source_of


class Option(BaseModel):
    key: str
    name: str = Field(description="Kilden, fx Valdemarsro.")
    url: str | None = None
    minutes: int
    oven_minutes: int = 0
    chosen: bool
    allergens: list[str] = Field(
        description="Husstandens allergener i den. Så kan den ikke vælges."
    )
    avoided: list[str] = Field(description="Det, husstanden helst undgår, som er i den.")


class RecipeView(Recipe):
    nutrition: Nutrition | None = Field(None, description="Kalorier og næring pr. person.")
    origin: str = Field("", description="Hvad opskriften er: fra en kilde, tilpasset eller vores.")
    left_out: list[str] = Field(
        default_factory=list, description="Ingredienser, husstanden aldrig køber: laves uden."
    )
    sides: list[str] = Field(
        default_factory=list, description="Forslag til tilbehør. Købes kun, når de vælger det."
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
    ours = sum(any(k != EASY for k in found) for found in VARIANTS.values())
    listed = [Source(key=k, name=SOURCES[k][0], dishes=n) for k, n in count.items() if n]
    return [*listed, Source(key=OURS, name="Appens egne", dishes=ours)]


def recipes_of(dish: str) -> dict[str, Recipe]:
    """{key: recipe} for a dish with more than one. The app's own is last."""
    found = VARIANTS.get(dish)
    if not found:
        return {}
    ours = base_recipe(dish)
    return {**found, OURS: ours} if ours and is_gluten_free(ours) else dict(found)


def pick(profile: Profile, dish: str, ready: frozenset[str] | None = None) -> str:
    """The key of the recipe this household gets for a dish. ``ready``: they want easy food, and
    these ready things can be bought. Unless they allow the app's own recipes, only one from a
    known site is chosen for them, and easy food means a quick one."""
    recipes = recipes_of(dish)
    if not recipes:
        return OURS
    allergies, avoids = profile.allergies(), profile.avoids()
    safe = [k for k, r in recipes.items() if not conflicts(r, allergies)]
    ours_too = profile.rules.own_recipes
    easy = recipes.get(EASY)
    if ours_too and ready is not None and easy and EASY in safe:
        bought = {i.shop_name for i in easy.ingredients} & READY
        unwanted = conflicts(easy, avoids) or spoils(easy, profile.omitted())
        if bought <= ready and not unwanted and not is_disliked(easy, profile.all_dislikes()):
            return EASY
    own_choice = profile.recipe_choices.get(dish)
    if own_choice in safe:
        return own_choice
    # Python keeps the order of equals, so the sources stay in their own order after the first.
    usual = [
        k for k in safe or recipes if k != EASY and (ours_too or recipes[k].source)
    ]  # the easy one only when asked for
    if not usual:
        return OURS
    quick = ready is not None and not ours_too
    order = sorted(
        usual,
        key=lambda k: (quick and recipes[k].minutes > QUICK, source_of(k) != profile.recipe_source),
    )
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
    profile: Profile,
    own: list[Recipe],
    plan: WeekPlan | None = None,
    ready: frozenset[str] | None = None,
) -> list[Recipe]:
    """The household's own recipes and the chosen variants, to give to the planner and the
    shopping list. With ``plan``: its dishes keep the recipes it was made with."""
    kept = {d: plan.variants.get(d, OURS) for d in _dishes(plan)} if plan else {}
    chosen = ((dish, kept.get(dish) or pick(profile, dish, ready)) for dish in VARIANTS)
    meals = [recipe_of(m) for m in plan.ready.values()] if plan else []
    return [*own, *meals, *(r for dish, key in chosen if (r := VARIANTS[dish].get(key)))]


def _on_the_list(meal: ReadyMeal) -> set[str]:
    """What the shopping list calls a ready meal, also when they eat gluten."""
    name = recipe_of(meal).ingredients[0].name
    return {name.lower(), term(name).lower()}


def remember(plan: WeekPlan, recipes: list[Recipe]) -> WeekPlan:
    """The plan with a note of which recipe each dish was planned with, and of its ready meals.
    Exactly those are bought, in the store they are from."""
    used = {r.id: r.variant for r in recipes if r.variant}
    dishes = _dishes(plan)
    meals = {r.id: r.ready for r in recipes if r.ready and r.id in dishes}
    old = {(name, m.store, m.id) for m in plan.ready.values() for name in _on_the_list(m)}
    chosen = {
        name: {s: p for s, p in pins.items() if (name, s, p.id) not in old}
        for name, pins in plan.picks.items()
    }
    for m in meals.values():
        for name in _on_the_list(m):
            chosen.setdefault(name, {}).setdefault(m.store, Pin(id=m.id, name=m.name))
    return plan.model_copy(update={
        "variants": {d: used[d] for d in dishes if d in used}, "ready": meals,
        "picks": {name: pins for name, pins in chosen.items() if pins},
    })  # fmt: skip


def view(recipe: Recipe, profile: Profile) -> RecipeView:
    now = recipe.variant or OURS
    options = [
        Option(
            key=key, name="Nem udgave" if key == EASY else r.source.name if r.source else "Appens egen",
            url=r.source.url if r.source else None, minutes=r.minutes, oven_minutes=r.oven_minutes, chosen=key == now,
            allergens=conflicts(r, profile.allergies()), avoided=conflicts(r, profile.avoids()),
        )
        for key, r in recipes_of(recipe.id).items()
    ]  # fmt: skip
    without = left_out(recipe, profile.omitted())
    return RecipeView(
        **dict(recipe),
        options=options,
        left_out=without,
        origin=origin(recipe),
        sides=sides.for_dish(recipe, profile),
    )


def origin(recipe: Recipe) -> str:
    """What the recipe is, said honestly: from a source, changed by us, or our own."""
    if recipe.ready:
        return ""
    if recipe.own:
        return "Jeres egen opskrift."
    if recipe.variant == EASY:
        return f"Nem udgave, appens egen og ikke prøvekogt. {recipe.easy}"
    easy = " Retten er allerede nem." if recipe.id in ALREADY_EASY else ""
    if not recipe.source:
        swapped = " Laves normalt med gluten." if recipe.normally_gluten else ""
        return f"Appens egen opskrift, ikke prøvekogt.{swapped}{easy}"
    if recipe.source.changes.startswith("Kildens egen opskrift er glutenfri"):
        return f"Glutenfri opskrift fra {recipe.source.name}.{easy}"
    free = [i.name for i in recipe.ingredients if "glutenfri" in i.name or i.name == "tamari"]
    changes = recipe.source.changes.lower()
    if free or any(w in changes for w in ("byttet", "i stedet", "udeladt", "lagt til")):
        what = f": glutenfri udgave af {', '.join(free).replace('glutenfri ', '')}" if free else ""
        return f"Tilpasset fra {recipe.source.name}{what}.{easy}"
    return f"Fra {recipe.source.name}, uden erstatninger for gluten.{easy}"
