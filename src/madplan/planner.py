"""Make a week's meal plan: dinners for 7 days and, if wanted, madpakker on weekdays.

The rules, in order:

1. Gluten: only recipes from our gluten-free library (and the household's own recipes that pass
   the gluten check). Nothing with gluten is ever picked.
2. Dislikes: a recipe with a disliked word in its name, tags or ingredients is left out.
3. Offers (``rules.offers_only``, on by default): the main ingredient (fish, meat, legumes)
   should be on offer this week. A vegetarian dish counts when one of its fresh ingredients is
   on offer. When too few dishes fit, the rest are picked freely and the plan says so.
4. Kostråd: at least ``fish_dinners`` fish days and ``vegetarian_dinners`` meat-free days,
   at most ``max_red_meat_dinners`` with red meat; not the same protein two days in a row.
5. Wishes: "tacos fredag" puts a taco dish on Friday. Likes and favourites score higher.
6. Madpakker: leftovers from a suitable dinner the evening before (cook extra portions), else a
   gluten-free madpakke from the library.
"""

from __future__ import annotations

import random
import re
import uuid
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from .gluten import GlutenStatus, classify
from .kostraad import KostraadReport, check_week
from .offers import OfferProduct, offers_for, price_per_unit
from .profile import Profile
from .recipes import DINNERS, MADPAKKER, Ingredient, Recipe

WEEKDAYS = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]
MAIN_GROUPS = ("fisk", "fjerkræ", "rødt kød", "bælgfrugter", "æg")


class OfferHit(BaseModel):
    ingredient: str
    store: str
    product: str
    price: str
    offer_text: str | None = None


class PlannedDinner(BaseModel):
    date: date
    weekday: str
    recipe_id: str
    name: str
    minutes: int
    protein: str
    portions: float = Field(description="Portioner der spises til aftensmaden.")
    cook_portions: float = Field(description="Portioner der laves, inkl. rester til madpakker.")
    offers: list[OfferHit] = Field(default_factory=list)
    reason: str | None = None


class PlannedMadpakke(BaseModel):
    date: date
    weekday: str
    members: list[str]
    recipe_id: str | None = Field(None, description="Opskrift fra madpakke-biblioteket.")
    leftovers_from: str | None = Field(None, description="Rester fra denne aftensmad.")
    name: str


class WeekPlan(BaseModel):
    id: str
    created: datetime
    week_start: date
    portions: float
    dinners: list[PlannedDinner]
    madpakker: list[PlannedMadpakke] = Field(default_factory=list)
    kostraad: KostraadReport
    warnings: list[str] = Field(default_factory=list)
    offers_only: bool
    offers_checked: int = 0


def next_monday(today: date | None = None) -> date:
    today = today or date.today()
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


def main_ingredient(recipe: Recipe) -> Ingredient | None:
    return next((i for i in recipe.ingredients if i.group in MAIN_GROUPS), None)


def is_gluten_free(recipe: Recipe) -> bool:
    return all(classify(i.shop_name).status != GlutenStatus.CONTAINS for i in recipe.ingredients)


def _text(recipe: Recipe) -> str:
    return " ".join([recipe.name, *recipe.tags, *(i.name for i in recipe.ingredients)]).lower()


def _disliked(recipe: Recipe, dislikes: list[str]) -> bool:
    text = _text(recipe)
    return any(re.search(rf"\b{re.escape(word)}", text) for word in dislikes)


def _offer_hits(recipe: Recipe, offers: list[OfferProduct]) -> list[OfferHit]:
    hits = []
    for ing in recipe.ingredients:
        if ing.pantry:
            continue
        found = offers_for(ing, offers)
        if found:
            best = min(found, key=price_per_unit)
            hits.append(OfferHit(
                ingredient=ing.name, store=best.store, product=best.name, price=str(best.price),
                offer_text=best.offer_text,
            ))  # fmt: skip
    return hits


def _fits_offers(recipe: Recipe, hits: list[OfferHit]) -> bool:
    main = main_ingredient(recipe)
    names = {h.ingredient for h in hits}
    if main is not None and main.name in names:
        return True
    return recipe.vegetarian and bool(names)


def _pinned_by_wishes(wishes: list[str], recipes: list[Recipe]) -> dict[int, Recipe]:
    """'tacos fredag' -> {4: the taco recipe}. Only wishes that name a weekday and a dish."""
    pinned: dict[int, Recipe] = {}
    for wish in wishes:
        text = wish.lower()
        day = next((n for n, d in enumerate(WEEKDAYS) if d in text), None)
        if day is None:
            continue
        words = [w for w in re.findall(r"[a-zæøå]+", text) if w not in WEEKDAYS and len(w) > 2]
        for recipe in recipes:
            hay = (recipe.name + " " + " ".join(recipe.tags)).lower()
            if any(w in hay or w.rstrip("s") in hay for w in words):
                pinned[day] = recipe
                break
    return pinned


def _slots(fish: int, veg: int) -> list[str]:
    """Spread fish and vegetarian days over the week: e.g. veg Mon/Thu, fish Tue/Fri."""
    slots = ["fri"] * 7
    for k in range(min(fish, 7)):
        slots[(1 + round(k * 7 / max(fish, 1))) % 7] = "fisk"
    free = [n for n, s in enumerate(slots) if s == "fri"]
    for k in range(min(veg, len(free))):
        slots[free[round(k * len(free) / max(veg, 1)) % len(free)]] = "vegetar"
    return slots


def make_plan(
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    *,
    week_start: date | None = None,
    madpakke: bool | None = None,
    extra_recipes: list[Recipe] | None = None,
    seed: int | None = None,
    offer_errors: list[str] | None = None,
    keep: dict[int, str] | None = None,
    avoid: list[str] | None = None,
) -> WeekPlan:
    """``keep``: {day: recipe id} to keep from the last plan. ``avoid``: recipe ids to use only
    if nothing else fits (e.g. the dishes of the plan they did not like)."""
    rules = profile.rules
    start = week_start or next_monday()
    rng = random.Random(seed)
    offers = offers or []
    warnings: list[str] = list(offer_errors or [])
    dislikes = profile.all_dislikes()

    pool = [r for r in [*DINNERS, *(x for x in extra_recipes or [] if x.kind == "aftensmad")]]
    pool = [r for r in pool if is_gluten_free(r) and not _disliked(r, dislikes)]
    if not pool:
        raise ValueError("Ingen opskrifter passer til jeres fravalg. Fjern nogle fravalg.")

    hits = {r.id: _offer_hits(r, offers) for r in pool}
    on_offer = {r.id for r in pool if _fits_offers(r, hits[r.id])}
    use_offers = rules.offers_only and bool(offers)
    if rules.offers_only and not offers:
        warnings.append("Tilbud kunne ikke hentes, så retterne er valgt uden tilbud.")

    likes = [w.lower() for w in profile.likes]
    avoided = set(avoid or [])

    def score(r: Recipe) -> float:
        s = rng.random()
        s += 3 * sum(1 for w in likes if w in _text(r))
        s += 4 if r.id in profile.favourite_recipes else 0
        s += 2 * len(hits[r.id]) + (4 if r.id in on_offer else 0)
        s += 1 if any(i.group == "fuldkorn" for i in r.ingredients) else 0  # kostråd
        s -= 8 if r.id in avoided else 0
        return s

    def allowed_time(r: Recipe, day: int) -> bool:
        limit = rules.weekend_max_cook_minutes if day >= 5 else rules.max_cook_minutes
        return limit is None or r.minutes <= limit

    slots = _slots(rules.fish_dinners, rules.vegetarian_dinners)
    pinned = _pinned_by_wishes(profile.wishes, pool)
    kept: set[int] = set()
    by_id = {r.id: r for r in pool}
    for day, rid in (keep or {}).items():
        if 0 <= day < 7 and rid in by_id:
            pinned = {d: r for d, r in pinned.items() if r.id != rid}
            pinned[day] = by_id[rid]
            kept.add(day)
    chosen: dict[int, Recipe] = dict(pinned)
    used = {r.id for r in chosen.values()}
    red_meat = sum(1 for r in chosen.values() if r.protein == "rødt kød")
    free_picks = 0

    for day in range(7):
        if day in chosen:
            continue
        slot = slots[day]
        prev = chosen.get(day - 1)

        def ok(
            r: Recipe, strict: bool, day: int = day, slot: str = slot,
            prev: Recipe | None = prev, red_meat: int = red_meat,
        ) -> bool:  # fmt: skip
            if r.id in used or not allowed_time(r, day):
                return False
            if slot == "fisk" and r.protein != "fisk":
                return False
            if slot == "vegetar" and not r.vegetarian:
                return False
            if slot == "fri" and r.protein == "rødt kød" and red_meat >= rules.max_red_meat_dinners:
                return False
            if strict and prev is not None and prev.protein == r.protein:
                return False
            return not (strict and use_offers and r.id not in on_offer)

        pick = None
        for strict in (True, False):
            options = [r for r in pool if ok(r, strict)]
            if options:
                pick = max(options, key=score)
                if use_offers and pick.id not in on_offer:
                    free_picks += 1
                break
        if pick is None:  # relax everything but gluten, dislikes and repeats
            options = [r for r in pool if r.id not in used] or pool
            pick = max(options, key=score)
        chosen[day] = pick
        used.add(pick.id)
        red_meat += pick.protein == "rødt kød"

    if use_offers and free_picks:
        warnings.append(
            f"Kun {7 - free_picks} retter passede til ugens tilbud. "
            f"{free_picks} er valgt uden tilbud."
        )

    portions = profile.portions(start)
    # Madpakker
    mp_members = [m.name for m in profile.madpakke_members()]
    if madpakke and not mp_members:
        mp_members = [m.name for m in profile.members if m.age_group in ("voksen", "teenager")]
    if madpakke is False:
        mp_members = []
    madpakker: list[PlannedMadpakke] = []
    extra_portions = {d: 0.0 for d in range(7)}
    mp_library = [r for r in MADPAKKER if is_gluten_free(r) and not _disliked(r, dislikes)]
    mp_recipes: list[Recipe] = []
    if mp_members:
        rotation = list(mp_library)
        rng.shuffle(rotation)
        for day in range(5):  # Monday to Friday
            the_date = start + timedelta(days=day)
            evening_before = chosen.get(day - 1) if day > 0 else None
            if rules.leftovers_for_madpakke and evening_before and evening_before.leftovers_ok:
                extra_portions[day - 1] += len(mp_members)
                madpakker.append(PlannedMadpakke(
                    date=the_date, weekday=WEEKDAYS[day], members=mp_members,
                    leftovers_from=evening_before.id, name=f"Rester: {evening_before.name}",
                ))  # fmt: skip
                mp_recipes.append(evening_before)
            elif rotation:
                r = rotation[day % len(rotation)]
                madpakker.append(PlannedMadpakke(
                    date=the_date, weekday=WEEKDAYS[day], members=mp_members, recipe_id=r.id,
                    name=r.name,
                ))  # fmt: skip
                mp_recipes.append(r)

    dinners = []
    for day in range(7):
        r = chosen[day]
        reason = None
        if day in kept:
            reason = "I beholdt den fra sidste plan."
        elif day in pinned:
            reason = "Jeres ønske."
        elif r.id in on_offer:
            reason = "Hovedingrediensen er på tilbud."
        dinners.append(PlannedDinner(
            date=start + timedelta(days=day), weekday=WEEKDAYS[day], recipe_id=r.id, name=r.name,
            minutes=r.minutes, protein=r.protein, portions=round(portions, 2),
            cook_portions=round(portions + extra_portions[day], 2), offers=hits[r.id],
            reason=reason,
        ))  # fmt: skip

    report = check_week([chosen[d] for d in range(7)], mp_recipes, rules.fish_dinners)
    return WeekPlan(
        id=uuid.uuid4().hex[:12],
        created=datetime.now().replace(microsecond=0),
        week_start=start,
        portions=round(portions, 2),
        dinners=dinners,
        madpakker=madpakker,
        kostraad=report,
        warnings=warnings,
        offers_only=rules.offers_only,
        offers_checked=len(offers),
    )


def swap_dinner(
    plan: WeekPlan,
    day: int,
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    extra_recipes: list[Recipe] | None = None,
    recipe_id: str | None = None,
    seed: int | None = None,
) -> WeekPlan:
    """Change one day's dinner: to ``recipe_id``, or to the best other dish of the same kind."""
    from .recipes import find

    old = plan.dinners[day]
    if recipe_id:
        new = find(recipe_id, extra_recipes)
        if new is None or new.kind != "aftensmad":
            raise ValueError(f"Ukendt opskrift: {recipe_id}")
        if not is_gluten_free(new):
            raise ValueError("Opskriften er ikke glutenfri.")
    else:
        rng = random.Random(seed)
        used = {d.recipe_id for d in plan.dinners}
        dislikes = profile.all_dislikes()
        pool = [*DINNERS, *(x for x in extra_recipes or [] if x.kind == "aftensmad")]
        options = [
            r for r in pool if r.id not in used and is_gluten_free(r) and not _disliked(r, dislikes)
        ]
        same_kind = [r for r in options if (r.protein == old.protein)]
        options = same_kind or options
        if not options:
            raise ValueError("Der er ikke flere retter at bytte til.")
        new = rng.choice(options)
    hits = _offer_hits(new, offers or [])
    dinners = list(plan.dinners)
    dinners[day] = old.model_copy(update={
        "recipe_id": new.id, "name": new.name, "minutes": new.minutes, "protein": new.protein,
        "offers": hits, "reason": "Byttet af jer.",
    })  # fmt: skip
    madpakker = [
        m.model_copy(update={"leftovers_from": new.id, "name": f"Rester: {new.name}"})
        if m.leftovers_from == old.recipe_id
        else m
        for m in plan.madpakker
    ]
    from .recipes import find as _find

    recipes = [_find(d.recipe_id, extra_recipes) for d in dinners]
    mp = [_find(m.leftovers_from or m.recipe_id or "", extra_recipes) for m in madpakker]
    report = check_week([r for r in recipes if r], [r for r in mp if r], profile.rules.fish_dinners)
    return plan.model_copy(update={"dinners": dinners, "madpakker": madpakker, "kostraad": report})
