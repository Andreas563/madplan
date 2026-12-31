"""Make a week's meal plan: dinners for 7 days and, if wanted, madpakker on weekdays.

The rules, in order:

1. Gluten: only recipes from our gluten-free library (and the household's own recipes that pass
   the gluten check). Nothing with gluten is ever picked.
   The household's other allergens (``Member.allergies``) work the same way for dinners,
   madpakker, desserts and extra dishes. When too few dishes are left, the plan says so.
   What they would rather avoid (``Member.avoids``) goes before everything below, but gives way
   when no other dish fits, or when they chose the dish themselves.
2. Dislikes: a recipe with a disliked word in its name, tags or ingredients is left out.
   What they never buy (``never_buy``, see ``omit.py``) is only left out of the dish, unless the
   dish is about it.
3. Offers (``rules.offers_only``, on by default): the main ingredient (fish, meat, legumes)
   should be on offer this week. A vegetarian dish counts when one of its fresh ingredients is
   on offer. When too few dishes fit, the rest are picked freely and the plan says so.
4. Kostråd: at least ``fish_dinners`` fish days and ``vegetarian_dinners`` meat-free days,
   at most ``max_red_meat_dinners`` with red meat; not the same protein two days in a row.
5. Variety: never the same cuisine two days in a row while another dish fits (this goes before
   the offers), also across from the week before. Types of dish and what goes with it (rice,
   potatoes ...) are spread too. Planned leftovers are the exception.
   A dish that was bought and eaten less than ``rules.repeat_after_days`` ago is not suggested
   again (also before the offers). When too few are left, the one eaten longest ago is used.
6. Chosen dishes (``favourite_recipes``) come before the offers, on the days where they fit rule
   4 and 5. Excluded dishes (``excluded_recipes``) never come. The big collection
   (``world``) is only used for chosen dishes and wishes.
7. Wishes last until they are removed: each is in the plan at least every ``WISH_DAYS`` days,
   also when the dish was eaten less than ``repeat_after_days`` ago. "tacos fredag" puts a taco
   dish on Friday, and "noget med laks" puts a salmon dish on the day it fits best. A wish had so
   lately that it can wait for the next plan waits. With more wishes than days, those that have
   waited longest come first. Rule 1 and 2, also what they would rather avoid, go before a wish.
   Likes score higher.
   The time of year (``rules.seasonal``, on by default, see ``season.py``) only decides between
   dishes that are else about as good: it counts less than a like.
8. Rye bread with pålæg on as many days as they ask for (``rules.rye_dinners``, see ``rye.py``),
   spread over the days that no wish has taken.
9. Madpakker: leftovers from a suitable dinner the evening before (cook extra portions), else a
   gluten-free madpakke from the library.
"""

from __future__ import annotations

import math
import random
import re
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import NamedTuple

from pydantic import BaseModel, Field, model_validator

from . import foodwords, ready, rye, season
from .allergens import conflicts
from .allergy import words as listed
from .brands import maker
from .kostraad import KostraadReport, check_week
from .leftovers import Stock
from .offers import DENMARK, IndexedOffers, OfferProduct, offers_for, price_per_unit
from .omit import leaves_out, spoils
from .ordinary import dish, find_dish
from .profile import Pin, Profile, StoreName
from .recipes import (
    DINNERS,
    KNOWN,
    MADPAKKER,
    VARIANTS,
    WORLD,
    Ingredient,
    ReadyMeal,
    Recipe,
    is_gluten_free,
    not_variants,
    with_variants,
)
from .sides import is_soup
from .variants import EASY
from .vegan_dinners import VEGAN_DINNERS

WEEKDAYS = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]
MAIN_GROUPS = ("fisk", "fjerkræ", "rødt kød", "bælgfrugter", "æg")


def today() -> date:
    """The day it is in Denmark. The server's own clock is behind, so its day changes later."""
    return datetime.now(DENMARK).date()


class OfferHit(BaseModel):
    ingredient: str
    store: str
    product: str
    price: str
    offer_text: str | None = None
    brand: str | None = None
    saving: float = 0.0  # kr. off the normal price of one pack, when the store says it


class PlannedDinner(BaseModel):
    date: date
    weekday: str
    recipe_id: str
    name: str
    minutes: int
    oven_minutes: int = 0
    protein: str
    portions: float = Field(description="Portioner der spises til aftensmaden.")
    cook_portions: float = Field(description="Portioner der laves, inkl. rester til madpakker.")
    offers: list[OfferHit] = Field(default_factory=list)
    reason: str | None = None
    uses_leftovers: list[str] = Field(
        default_factory=list, description="Ingredienser der bruger rester fra en tidligere dag."
    )
    freeze: list[str] = Field(
        default_factory=list, description="Fryses ved levering og tøs op dagen før (holdbarhed)."
    )
    leftover: bool = Field(
        False, description="Rester fra dagen før: der laves ikke mad, og der købes ikke ind."
    )
    skipped: bool = Field(
        False, description="Fravalgt: de spiser ude eller har mad. Der købes ikke ind til dagen."
    )
    skipped_bought: bool = Field(False, description="Fravalgt, efter at varerne var købt.")
    moved: bool = Field(
        False, description="Skulle være rester, men laves i dag, fordi dagen før er fravalgt."
    )
    passed: bool = Field(
        False, description="Gået, før der var købt ind. Så er den også ``skipped``."
    )
    left_out: bool = Field(False, description="Gået, men var fravalgt af husstanden i forvejen.")
    had: bool = Field(
        False, description="Gået, og spist: købt med den plan, som denne er lavet om fra."
    )


class PlannedMadpakke(BaseModel):
    date: date
    weekday: str
    members: list[str]
    recipe_id: str | None = Field(None, description="Opskrift fra madpakke-biblioteket.")
    leftovers_from: str | None = Field(None, description="Rester fra denne aftensmad.")
    was_leftovers: bool = Field(
        False, description="Skulle være rester, men aftenen før er fravalgt."
    )
    name: str


class PlannedExtra(BaseModel):
    """A dish or dessert the household added next to the dinners."""

    id: str
    date: date
    recipe_id: str
    name: str
    minutes: int
    oven_minutes: int = 0
    kind: str
    portions: float


class CarryItem(BaseModel):
    """Something left in an opened pack, carried from one period to the next."""

    name: str
    unit: str
    amount: float
    good_until: int = Field(description="Holder til og med denne dag i planen (0 = første dag).")
    freezable: bool = False


class Purchase(BaseModel):
    store: str
    at: datetime
    auto: bool = Field(False, description="Fundet i butikkens ordrehistorik.")
    order_id: str | None = None
    total: str | None = None
    delivery: date | None = Field(None, description="Leveringsdagen, når butikken oplyser den.")


class Sent(BaseModel):
    """They went to the store to pay. Until the app sees the order, it asks whether they bought."""

    store: StoreName
    at: datetime
    later: datetime | None = Field(None, description="Da de svarede: ikke endnu.")


class WeekPlan(BaseModel):
    id: str
    created: datetime
    week_start: date
    portions: float
    dinners: list[PlannedDinner]
    madpakker: list[PlannedMadpakke] = Field(default_factory=list)
    extras: list[PlannedExtra] = Field(
        default_factory=list, description="Desserter og retter, husstanden selv har lagt til."
    )
    kostraad: KostraadReport
    warnings: list[str] = Field(default_factory=list)
    offers_only: bool
    easy: bool = Field(False, description="Nem mad: nye retter får også den nemme udgave.")
    offers_checked: int = 0
    days: int = 7
    leftovers: list[str] = Field(
        default_factory=list, description="Det der ca. er til overs efter perioden."
    )
    left_after: list[CarryItem] = Field(
        default_factory=list, description="Rester efter perioden, til næste periodes plan."
    )
    carried: list[CarryItem] = Field(
        default_factory=list, description="Rester fra perioden før, som planen bruger."
    )
    purchase: Purchase | None = Field(None, description="Når varerne er købt.")
    sent: Sent | None = Field(None, description="Sendt videre til butikken for at betale.")
    ordinary: bool = Field(
        False, description="Lavet eller købt med almindelige varer, så maden kan have gluten."
    )
    variants: dict[str, str] = Field(
        default_factory=dict,
        description="Hvilken opskrift planens retter er lavet med. Mangler en: appens egen.",
    )
    picks: dict[str, dict[StoreName, Pin]] = Field(
        default_factory=dict,
        description="Varer, de selv har valgt kun til denne plan: {varen på listen: {butik: vare}}.",
    )
    ready: dict[str, ReadyMeal] = Field(
        default_factory=dict, description="Planens færdigretter: {opskrift-id: varen i butikken}."
    )
    store: StoreName | None = Field(None, description="Butikken, husstanden har valgt til planen.")
    unticked: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Ingredienser, de har slået fra, så de ikke købes: {opskrift-id: [navn]}.",
    )
    counts: dict[str, dict[StoreName, int]] = Field(
        default_factory=dict,
        description="Antal, de selv har valgt: {linjen med mængde: {butik: antal}}. Ellers regner appen det ud.",
    )
    offers_store: StoreName | None = Field(
        None, description="Butikken, hvis tilbud retterne er valgt ud fra. Tom: ikke ud fra tilbud."
    )
    emptied: bool = Field(
        False, description="De har tømt kurven: retterne bliver, men der købes intet til dem."
    )

    @model_validator(mode="after")
    def _whole_portions(self) -> WeekPlan:
        """Plans from before counted a child as part of a portion. Now all are whole, rounded up."""
        parts = [self.portions, *(d.portions for d in self.dinners)]
        if all(p == int(p) for p in [*parts, *(e.portions for e in self.extras)]):
            return self
        self.portions = _whole(self.portions)
        self.extras = [e.model_copy(update={"portions": _whole(e.portions)}) for e in self.extras]
        dinners = [d.model_copy(update={"portions": _whole(d.portions)}) for d in self.dinners]
        self.dinners = _count_portions(dinners, self.madpakker)
        return self

    def skipped_dates(self) -> set[date]:
        return {d.date for d in self.dinners if d.skipped}

    def passed_dates(self) -> set[date]:
        return {d.date for d in self.dinners if d.passed}


def to_buy(recipe: Recipe, plan: WeekPlan) -> Recipe:
    """The dish without what they have at home and turned off."""
    off = plan.unticked.get(recipe.id)
    if not off:
        return recipe
    left = [i for i in recipe.ingredients if i.name not in off]
    return recipe.model_copy(update={"ingredients": left})


def set_ticked(
    plan: WeekPlan,
    recipe_id: str,
    name: str,
    on: bool,
    profile: Profile,
    extra_recipes: list[Recipe] | None = None,
) -> WeekPlan:
    """Buy an ingredient for a dish in the plan, or not."""
    dishes = {d.recipe_id for d in [*plan.dinners, *plan.extras]}
    recipe = find_dish(recipe_id, extra_recipes, profile) if recipe_id in dishes else None
    if recipe is None:
        raise ValueError("Retten er ikke i planen mere.")
    if all(i.name != name for i in recipe.ingredients):
        raise ValueError("Ingrediensen er ikke i retten mere.")
    names = [n for n in plan.unticked.get(recipe_id, []) if n != name]
    unticked = {r: n for r, n in plan.unticked.items() if r in dishes}
    unticked[recipe_id] = names if on else [*names, name]
    unticked = {r: n for r, n in unticked.items() if n}
    return _refresh(plan.model_copy(update={"unticked": unticked}), profile, extra_recipes, None)


def _whole(portions: float) -> float:
    return float(math.ceil(round(portions, 2)))


def _count_portions(
    dinners: list[PlannedDinner], madpakker: list[PlannedMadpakke]
) -> list[PlannedDinner]:
    """How much is cooked each day: the dinner, the leftovers for the day after and madpakker."""
    out = []
    for n, d in enumerate(dinners):
        after = dinners[n + 1] if n + 1 < len(dinners) else None
        cook = 0.0
        if not d.leftover:
            cook = d.portions
            if after and after.leftover and not after.skipped:
                cook += after.portions
            cook += sum(
                len(m.members) for m in madpakker
                if m.leftovers_from == d.recipe_id and m.date == d.date + timedelta(days=1)
            )  # fmt: skip
        out.append(d if cook == d.cook_portions else d.model_copy(update={"cook_portions": cook}))
    return out


def follows(previous: WeekPlan, start: date) -> bool:
    """Whether a plan starting on ``start`` comes right after ``previous`` (a day or two of
    slack, e.g. a 6-day plan followed by next Monday)."""
    return 0 <= (start - previous.week_start).days - previous.days <= 2


def carry_over(previous: WeekPlan | None, start: date, gluten_free: bool = True) -> list[CarryItem]:
    """What ``previous`` leaves for a plan starting on ``start``: only when it was bought, and
    only what still keeps in the fridge or cupboard. Shelf life moves to the new plan's days."""
    if previous is None or previous.purchase is None:
        return []
    if previous.ordinary and gluten_free:
        return []  # what is left may hold gluten
    if not follows(previous, start):
        return []  # a week without a plan in between: we cannot know what was eaten
    offset = (start - previous.week_start).days
    out = []
    for it in previous.left_after:
        good = it.good_until - offset
        # Fresh meat and fish only last if someone froze the rest: we do not count on that.
        if good >= 0:
            out.append(it.model_copy(update={"good_until": good, "freezable": False}))
    return out


def note_goods(plan: WeekPlan, ordinary: bool) -> None:
    """What the plan's food was bought as. Made for ordinary goods and then bought gluten-free,
    what was left from before may still hold gluten, so it is not counted on any more."""
    if plan.ordinary and not ordinary:
        plan.carried, plan.left_after = [], []
    plan.ordinary = ordinary


def usable_leftovers(plan: WeekPlan, profile: Profile) -> list[CarryItem]:
    """What is left from the period before. Bought as ordinary goods, it may hold gluten, so then
    it is nothing for a household that avoids it now. Days that passed before anything was bought:
    only what still keeps, and nothing when some of them were eaten, as it went with them."""
    if plan.ordinary and profile.gluten_free or any(d.had for d in plan.dinners):
        return []
    return [c for c in plan.carried if c.good_until >= len(plan.passed_dates())]


def last_dinners(previous: WeekPlan | None, start: date, days: int = 7) -> dict[int, str]:
    """The dinners just before ``start``: {-1: recipe id of the day before, -2: ...}."""
    if previous is None:
        return {}
    ago = {(d.date - start).days: d.recipe_id for d in previous.dinners if d.had or not d.skipped}
    return {n: rid for n, rid in ago.items() if -days <= n < 0}


def eaten_dishes(plans: list[WeekPlan], start: date) -> dict[str, date]:
    """{recipe id: the day closest to ``start`` it was eaten}, from the plans that were bought.

    Planned leftovers are the same dish, not one more time. A skipped day was not eaten, but one
    they ``had`` was. The plan for the same period does not count: it is being made again."""
    out: dict[str, date] = {}
    for plan in plans:
        if plan.week_start == start:
            continue
        had = {d.date for d in plan.dinners if d.had}  # bought with the plan before this one
        if plan.purchase is None:
            off = {d.date for d in plan.dinners} - had
        else:
            off = plan.skipped_dates() - had
        cooked = [d for d in plan.dinners if not d.leftover]
        for d in [*cooked, *(e for e in plan.extras if e.kind == "aftensmad")]:
            if d.date in off:
                continue
            old = out.get(d.recipe_id)
            if old is None or abs((d.date - start).days) < abs((old - start).days):
                out[d.recipe_id] = d.date
    return out


class Served(NamedTuple):
    """A dinner in an earlier plan, for ``WISH_DAYS``."""

    date: date
    recipe_id: str
    had: bool  # else only planned: it says who has waited longest, but fulfils no wish


def served_dinners(plans: Iterable[WeekPlan], before: date, now: date) -> list[Served]:
    """The dinners before that day. One from a plan nobody marked as bought counts until its day
    has passed, so two weeks can be planned ahead. A skipped day does not count."""
    out = []
    for plan in plans:
        had = {d.date for d in plan.dinners if d.had}
        off = plan.skipped_dates() - had
        cooked = [d for d in plan.dinners if not d.leftover]
        for d in [*cooked, *(e for e in plan.extras if e.kind == "aftensmad")]:
            if d.date < before:
                counts = plan.purchase is not None or d.date in had or d.date >= now
                out.append(Served(d.date, d.recipe_id, counts and d.date not in off))
    return out


def next_monday(after: date | None = None) -> date:
    after = after or today()
    return after + timedelta(days=(7 - after.weekday()) % 7 or 7)


def main_ingredient(recipe: Recipe) -> Ingredient | None:
    main = [i for i in recipe.ingredients if i.group in MAIN_GROUPS]
    return next((i for i in main if i.group == recipe.protein), main[0] if main else None)


def about(recipe: Recipe, word: str) -> bool:
    """Whether a dish is, or has in it, what someone likes or does not like."""
    texts = [recipe.name, recipe.about or "", *recipe.tags, *(i.name for i in recipe.ingredients)]
    return any(foodwords.names(word, text, near=True) for text in texts)


def _allowed(
    recipe: Recipe, profile: Profile, dislikes: list[str], kind: str = "aftensmad"
) -> bool:
    """Whether a dish may ever be in this household's plan."""
    return (
        recipe.kind == kind
        and (profile.ordinary or is_gluten_free(recipe))
        and recipe.id not in profile.excluded_recipes
        and not is_disliked(recipe, dislikes)
        and not (profile.rules.no_soup and is_soup(recipe))
        and not spoils(recipe, profile.omitted())
        and not conflicts(recipe, profile.allergies())
    )


def _madpakker(profile: Profile) -> list[Recipe]:
    dislikes = profile.all_dislikes()
    mine = [dish(r, profile) for r in MADPAKKER]
    library = [r for r in mine if _allowed(r, profile, dislikes, "madpakke")]
    return _without(library, profile) or library


def _without(recipes: list[Recipe], profile: Profile) -> list[Recipe]:
    """The dishes that also have nothing the household would rather avoid."""
    avoids = profile.avoids()
    return [r for r in recipes if not conflicts(r, avoids)] if avoids else recipes


def unsuited(recipe: Recipe, profile: Profile) -> list[str]:
    """What the household must avoid in a dish. Gluten counts for all but those who said that
    nobody avoids it."""
    found = conflicts(recipe, profile.allergies())
    gluten = profile.gluten_free and not is_gluten_free(recipe) and "gluten" not in found
    return ["gluten", *found] if gluten else found


def refuse_allergens(recipe: Recipe, profile: Profile) -> None:
    """Stops a dish the household adds by hand. Says what is in it, never who it is about."""
    if found := conflicts(recipe, profile.allergies()):
        raise ValueError(
            f"{recipe.name} har {listed(found)}, som I har valgt at undgå under Indstillinger."
        )


VEGAN_IDS = frozenset(d["id"] for d in VEGAN_DINNERS)


def dinner_pool(
    profile: Profile,
    own: list[Recipe] | None = None,
    whole_collection: bool = False,
    by_hand: bool = False,
) -> list[Recipe]:
    """The dinners a plan is made from: our own, the household's, and the ones they chose from
    the big collection. ``whole_collection``: also the ones they have not chosen. ``by_hand``:
    also those the app may not choose by itself (``may_suggest``)."""
    dislikes = profile.all_dislikes()
    world = [r for r in WORLD if whole_collection or r.id in profile.favourite_recipes]
    own = [r for r in own or [] if not r.ready]  # those are asked for by the day
    dishes = with_variants([*DINNERS, *KNOWN, *not_variants(own), *world], own)
    mine = [dish(r, profile) for r in dishes]
    if not profile.diet():  # the vegan dishes join on their own only for those who ask
        kept = set(profile.favourite_recipes)
        mine = [r for r in mine if whole_collection or r.id not in VEGAN_IDS or r.id in kept]
    return [
        r for r in mine if _allowed(r, profile, dislikes) and (by_hand or may_suggest(r, profile))
    ]


def is_disliked(recipe: Recipe, dislikes: list[str]) -> bool:
    return any(about(recipe, word) for word in dislikes)


def _offer_hits(recipe: Recipe, offers: list[OfferProduct], omit: list[str]) -> list[OfferHit]:
    hits = []
    for ing in recipe.ingredients:
        if ing.pantry or leaves_out(ing, omit):
            continue
        found = offers_for(ing, offers)
        if found:
            best = min(found, key=price_per_unit)
            saving = max(best.before_price - best.price, 0) if best.before_price else 0
            hits.append(OfferHit(
                saving=float(saving), ingredient=ing.name, store=best.store, product=best.name, price=str(best.price),
                offer_text=best.offer_text, brand=maker(best.store, best.brand, best.size),
            ))  # fmt: skip
    return hits


def _fits_offers(recipe: Recipe, hits: list[OfferHit]) -> bool:
    main = main_ingredient(recipe)
    names = {h.ingredient for h in hits}
    if main is not None and main.name in names:
        return True
    return recipe.vegetarian and bool(names)


# What a dish is worth for the money and for how well we know it. Offers count in every choice.
ON_OFFER = 8.0  # the main ingredient is on offer
SAVING_CAP = 40.0  # kr. A store's odd "before" price must not decide the week.
KR_PER_POINT = 5.0
NO_SOURCE = 10.0  # the app's own recipe only: used when the others run out
QUICK = 30  # minutes. Easy food: known dishes that take no longer than this.
QUICK_POINTS = 6.0
EVERYDAY_POINTS = 2.0  # easy food is also food they know
OWN_OFF = 'Slå "Appens egne retter" til under Indstillinger for at få flere.'


def may_suggest(recipe: Recipe, profile: Profile) -> bool:
    """Whether the app may choose this recipe by itself. Its own recipes only when they ask."""
    return bool(
        profile.rules.own_recipes
        or recipe.source
        or recipe.own
        or recipe.ready
        or rye.is_rye(recipe.id)
        or profile.recipe_choices.get(recipe.id) == (recipe.variant or "madplan")
    )


def _easy_points(recipe: Recipe) -> float:
    if recipe.minutes > QUICK:
        return 0.0
    return QUICK_POINTS + (0.0 if recipe.world else EVERYDAY_POINTS)


def _offer_points(recipe: Recipe, hits: list[OfferHit]) -> float:
    saved = min(sum(h.saving for h in hits), SAVING_CAP)
    return ON_OFFER * _fits_offers(recipe, hits) + len(hits) + saved / KR_PER_POINT


def _source_points(recipe: Recipe) -> float:
    """A recipe from a known site goes first, and a little more the more there are. A ready meal,
    bread and the household's own recipes need no site."""
    if recipe.ready or recipe.own or rye.is_rye(recipe.id):
        return 0.0
    found = sum(key != EASY for key in VARIANTS.get(recipe.id, {}))
    found = max(found, 1 if recipe.source else 0)
    return 0.5 * min(found - 1, 3) if found else -NO_SOURCE


# Words in a wish that do not name food. Without them "noget med laks" would match any "med".
_FILLER = {
    "med", "noget", "gerne", "ville", "vil", "have", "til", "den", "det", "der", "som", "for",
    "fra", "lidt", "mere", "meget", "igen", "mad", "ret", "retter", "aftensmad", "middag",
    "gang", "uge", "ugen", "denne", "næste", "dag", "hver", "kun", "helst", "måske", "måtte",
    "kunne", "skal", "lave", "spise", "ønsker", "ønske", "god", "godt", "gode", "dejlig",
}  # fmt: skip
_NEGATIVE = {"ikke", "ingen", "uden", "mindre", "undgå", "aldrig"}


def _wish(wish: str) -> tuple[int | None, list[str]]:
    """'Tacos på fredag' -> (4, ["tacos"]). No words: a wish the planner cannot use."""
    words = re.findall(r"[a-zæøåéü]+", wish.lower())
    day = next((n for n, d in enumerate(WEEKDAYS) if any(w.startswith(d) for w in words)), None)
    if _NEGATIVE & set(words):
        return day, []
    return day, [
        w for w in words
        if len(w) > 2 and w not in _FILLER and not any(w.startswith(d) for d in WEEKDAYS)
    ]  # fmt: skip


class _Due(NamedTuple):
    """A wish that must be in this plan."""

    wish: str
    weekday: int | None
    dishes: list[Recipe]
    latest: int | None  # the last day of the plan that is soon enough. None: they never had it
    planned: date  # when it was last in a plan, eaten or not


def _wish_match(recipe: Recipe, words: list[str]) -> int:
    """How well a dish fits a wish: 0 not at all. The name and tags count more than what is in it."""
    hay = " ".join(
        [recipe.name, recipe.about or "", *recipe.tags, recipe.kitchen or "", recipe.dish or ""]
    ).lower()
    inside = " ".join(i.name for i in recipe.ingredients).lower()
    total = 0
    for w in words:
        stem = re.escape(w[:-1] if len(w) > 4 and w.endswith("s") else w)
        if re.search(rf"\b{stem}", hay) or foodwords.names(w, hay):
            total += 4
        elif len(w) > 3 and re.search(stem, hay):
            total += 3
        elif re.search(rf"\b{stem}", inside) or foodwords.names(w, inside):
            total += 1
    return total


def _alike(a: Recipe | None, b: Recipe | None) -> bool:
    """The same cuisine, e.g. chili sin carne and tacos."""
    return a is not None and b is not None and a.kitchen is not None and a.kitchen == b.kitchen


def _slots(fish: int, veg: int, days: int = 7) -> list[str]:
    """Spread fish and vegetarian days over the period: e.g. veg Mon/Thu, fish Tue/Fri."""
    slots = ["fri"] * days
    for k in range(min(fish, days)):
        slots[(1 + round(k * days / max(fish, 1))) % days] = "fisk"
    free = [n for n, s in enumerate(slots) if s == "fri"]
    for k in range(min(veg, len(free))):
        slots[free[round(k * len(free) / max(veg, 1)) % len(free)]] = "vegetar"
    return slots


# The most the time of year adds or takes away. From the worst to the best dish is then less than
# one like (5), also with the draw (1).
SEASON = 2.0
# A swap has little else to go by, and must not go back and forth between two dishes.
SEASON_SWAP = 1.0
WISH_DAYS = 14  # a wish is in the plan at least this often
IN_SEASON = 0.35  # from here the plan says so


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
    days: int | None = None,
    leftover_dinners: int | None = None,
    carried: list[CarryItem] | None = None,
    eaten_before: dict[int, str] | None = None,
    eaten: dict[str, date] | None = None,
    rye_dinners: int | None = None,
    rye_offers: list[OfferProduct] | None = None,
    usual: set[str] | None = None,
    served: list[Served] | None = None,
    away: set[date] | None = None,
    ready_dinners: int = 0,
    meals: list[ReadyMeal] | None = None,
    easy_food: bool = False,
) -> WeekPlan:
    """``eaten_before``: {-1: recipe id of the dinner the day before the plan, -2: ...}.
    ``eaten``: {recipe id: when it was last eaten} for ``rules.repeat_after_days``.
    ``keep``: {day: recipe id} to keep from the last plan. ``avoid``: recipe ids to use only
    if nothing else fits (e.g. the dishes of the plan they did not like).
    ``leftover_dinners``: cook double this many times, so the next day's dinner is leftovers.
    ``rye_dinners``: so many days of bread. ``rye_offers``: the offers its pålæg is chosen from
    (else ``offers``). ``usual``: the pålæg they usually buy, see ``rye.usual``.
    ``served``: the dinners of the plans before, for the wishes. ``away``: skipped days.
    ``ready_dinners``: so many days with a ready meal, the first of ``meals`` that fit."""
    rules = profile.rules
    days = max(1, min(14, days or rules.plan_days))
    per_week = days / 7  # the kostråd targets are per week
    fish_n = round(profile.fish_days() * per_week)
    veg_n = round(rules.vegetarian_dinners * per_week)
    max_red = math.ceil(rules.max_red_meat_dinners * per_week)
    start = week_start or next_monday()
    rng = random.Random(seed)
    offers = IndexedOffers(offers or [])
    warnings: list[str] = list(offer_errors or [])

    pool = dinner_pool(profile, extra_recipes)
    # Wishes, and dishes kept from the last plan, may come from the whole collection.
    everything = dinner_pool(profile, extra_recipes, whole_collection=True, by_hand=True)
    if not pool:
        if not rules.own_recipes and dinner_pool(profile, extra_recipes, by_hand=True):
            raise ValueError(f"Ingen ret med en kendt opskrift passer til jer. {OWN_OFF}")
        if profile.allergies():
            raise ValueError(
                "Ingen aftensretter passer til jeres allergier og fravalg. Tilvælg nogle, der "
                "passer, under Opskrifter, eller fjern nogle fravalg. Appen går ikke på kompromis "
                "med allergierne."
            )
        raise ValueError("Ingen opskrifter passer til jeres fravalg. Fjern nogle fravalg.")
    if profile.allergies() and len(pool) < 2 * days:
        warnings.append(
            f"Kun {len(pool)} {'ret' if len(pool) == 1 else 'retter'} passer til jeres allergier "
            "og fravalg, så ugen bliver mindre varieret. Tilvælg flere under Opskrifter."
        )

    omit = profile.omitted()
    avoids = profile.avoids()
    easy = _without(pool, profile)

    hits: dict[str, list[OfferHit]] = {}
    on_offer: set[str] = set()

    sure = rye.sure(offers if rye_offers is None else rye_offers, profile)

    def look_up(recipes: Iterable[Recipe]) -> None:
        """Offers for these dishes. The whole collection would take too long."""
        for r in recipes:
            if r.id not in hits:
                hits[r.id] = _offer_hits(r, sure if rye.is_rye(r.id) else offers, omit)
                if _fits_offers(r, hits[r.id]):
                    on_offer.add(r.id)

    look_up(pool)
    use_offers = rules.offers_only and bool(offers)
    if rules.offers_only and not offers:
        warnings.append("Tilbud kunne ikke hentes, så retterne er valgt uden tilbud.")

    likes = {w.strip().lower() for w in profile.likes if w.strip()}
    liked: dict[str, int] = {}  # how many of their words each dish fits
    portions = profile.portions()
    stock = Stock(offers=offers, pantry={p.lower() for p in profile.pantry}, omit=omit)
    stock.seed([c.model_dump() for c in carried or []])
    current_day = [0]

    def scale(r: Recipe) -> float:
        return portions / r.servings

    avoided = set(avoid or [])

    def days_apart(r: Recipe, day: int) -> int | None:
        """How long since the dish was eaten, when that is too short a time. Else None."""
        last = (eaten or {}).get(r.id)
        if last is None:
            return None
        gap = abs((start + timedelta(days=day) - last).days)
        return gap if gap < rules.repeat_after_days else None

    library = {r.id: r for r in [*DINNERS, *KNOWN, *WORLD, *(extra_recipes or [])]}
    before = {d: library[rid] for d, rid in (eaten_before or {}).items() if rid in library}

    def variety(r: Recipe, day: int) -> float:
        """Below 0 when it is like the other dinners: most for the days next to it."""
        s = 0.0
        for d, other in {**before, **chosen}.items():
            near = abs(d - day) == 1
            if other.id == r.id:
                s -= 8
            if d < -3:
                continue  # last week: only not the same dish again
            if r.dish and r.dish == other.dish:
                s -= 4 if near else 1.5
            if r.base and r.base == other.base:
                s -= 3 if near else 0.5
            if _alike(r, other):
                s -= 6 if near else 2
        return s

    seasons: dict[tuple[str, int], float] = {}

    def in_season(r: Recipe, day: int) -> float:
        if not rules.seasonal:
            return 0.0
        on = start + timedelta(days=day)
        key = (r.id, on.month)
        if key not in seasons:
            seasons[key] = season.fit(r, on)
        return seasons[key]

    def score(r: Recipe) -> float:
        s = rng.random() + variety(r, current_day[0])
        s += SEASON * in_season(r, current_day[0])
        if r.id not in liked:
            liked[r.id] = sum(about(r, w) for w in likes)
        s += 5 * liked[r.id]
        s += 4 if r.id in profile.favourite_recipes else 0
        s += _offer_points(r, hits[r.id]) + _source_points(r)
        s += _easy_points(r) if easy_food else 0
        s += 1 if any(i.group == "fuldkorn" for i in r.ingredients) else 0  # kostråd
        s -= 8 if r.id in avoided else 0
        s += stock.score(r, current_day[0], scale(r))  # use what is left, fresh food first
        return s

    def weekday(day: int) -> int:
        return (start + timedelta(days=day)).weekday()

    def allowed_time(r: Recipe, day: int) -> bool:
        limit = rules.weekend_max_cook_minutes if weekday(day) >= 5 else rules.max_cook_minutes
        return limit is None or r.minutes <= limit

    slots = _slots(fish_n, veg_n, days)
    chosen: dict[int, Recipe] = {}
    pinned: dict[int, Recipe] = {}
    kept: set[int] = set()
    by_id = {r.id: r for r in everything}
    for day, rid in (keep or {}).items():
        bread = find_dish(rid, None, profile) if rye.is_rye(rid) else None
        if bread and not _allowed(bread, profile, profile.all_dislikes()):
            bread = None
        if 0 <= day < days and (dish_kept := by_id.get(rid) or bread):
            chosen[day] = dish_kept
            kept.add(day)
    look_up(chosen.values())

    def fits_day(r: Recipe, day: int) -> bool:
        slot_ok = slots[day] == "fri" or (
            r.protein == "fisk" if slots[day] == "fisk" else r.vegetarian
        )
        return slot_ok and allowed_time(r, day)

    wanted_rye = min(days, rules.rye_dinners if rye_dinners is None else rye_dinners)
    home_days = [d for d in range(days) if start + timedelta(days=d) not in (away or set())]
    due: list[_Due] = []
    wishable = _without([r for r in everything if may_suggest(r, profile)], profile)
    for wish in profile.wishes:
        wd, words = _wish(wish)
        if not words:
            warnings.append(f"Ønsket \"{wish}\" kunne ikke bruges. Skriv en ret eller en råvare, "
                            "eller brug \"Kan ikke lide\".")  # fmt: skip
            continue
        match = {r.id: _wish_match(r, words) for r in wishable}
        best = max(match.values(), default=0)
        if not best:
            warnings.append(f'Ingen af appens retter passer til ønsket "{wish}".')
            continue
        # The dishes they already have go before the rest of the collection.
        candidates = [r for r in pool if match.get(r.id) == best]
        if not candidates:  # "sushi" is the dish called sushi before one that is a bit like it
            candidates = [r for r in wishable if match[r.id] == best]
            named = [
                r
                for r in candidates
                if any(w in r.name.lower() or foodwords.names(w, r.name) for w in words)
            ]
            candidates = named or candidates
        ours = {r.id for r in candidates}
        fits = [
            s for s in served or []
            if s.recipe_id in ours
            or ((r := library.get(s.recipe_id)) and _wish_match(r, words) >= best)
        ]  # fmt: skip
        last = max((s.date for s in fits if s.had), default=None)
        latest = None if last is None else (last - start).days + WISH_DAYS
        if latest is not None and latest >= days + 2:
            continue  # had lately, and the next plan has room for it: its first day may be taken
        planned = max((s.date for s in fits), default=date.min)
        due.append(_Due(wish, wd, candidates, latest, planned))

    # Rye bread and ready meals keep their days, as long as every wish still can come once in
    # ``WISH_DAYS`` days.
    wanted_ready = min(days, ready_dinners)
    room = max(
        len(home_days) - wanted_rye - wanted_ready,
        math.ceil(len(profile.wishes) * days / WISH_DAYS),
    )
    due.sort(key=lambda w: w.planned)  # those that have waited longest
    late: list[str] = []
    placed = 0
    # Wishes for a weekday first, then those with the least time left, so the others go on the
    # days that are left.
    first = sorted(due[:room], key=lambda w: (w.weekday is None, days if w.latest is None or
                                              w.latest < 0 else w.latest))  # fmt: skip
    for wish, wd, candidates, latest, _ in [*first, *due[room:]]:
        if any(chosen[d] in candidates for d in home_days if d in chosen) and wd is None:
            continue  # already in the plan
        look_up(candidates)
        right_days = [d for d in home_days if wd is None or weekday(d) == wd]
        if wd is not None:
            if any(chosen.get(d) in candidates for d in right_days):
                continue
            if not right_days:
                continue  # that weekday is not in this plan
        free = [d for d in right_days if d not in chosen]
        if wd is not None:
            free = free[:1]  # in a 14-day plan: once
        free = [d for d in free if latest is not None and d <= latest] or free
        taken = {r.id for r in chosen.values()}
        options = [(r, d) for r in candidates for d in free if r.id not in taken]
        if not options or placed >= room:
            late.append(wish)
            continue

        def wish_score(rd: tuple[Recipe, int]) -> float:
            r, d = rd
            beside = [{**before, **chosen}.get(d + k) for k in (-1, 1)]
            return (score(r) + variety(r, d) + (6 if fits_day(r, d) else 0)
                    - (20 if any(_alike(r, o) for o in beside) else 0)
                    - (30 if days_apart(r, d) is not None else 0))  # fmt: skip

        pick, day = max(options, key=wish_score)
        chosen[day] = pinned[day] = pick
        placed += 1
    if late:
        warnings.append(f"Ikke plads til: {', '.join(late)}. De kommer først i næste plan.")
    rye_days: dict[int, str] = {}  # and why that pålæg
    if wanted_rye > 0:
        spread: Counter[str] = Counter()
        have = [d for d, r in chosen.items() if rye.is_rye(r.id)]
        for d in have:
            spread.update(t.key for t in rye.toppings_of(chosen[d].id))
        for _ in range(wanted_rye - len(have)):
            free = [d for d in range(days) if d not in chosen]
            if not free:
                warnings.append(
                    f"Der var kun plads til {len(have)} af {wanted_rye} dage med rugbrød, fordi "
                    "resten af dagene har jeres ønsker."
                )
                break
            day = max(free, key=lambda d: (
                min([3, *(abs(d - h) for h in have)]), slots[d] == "fri", weekday(d) < 5, -d
            ))  # fmt: skip
            choice = _bread(
                profile, sure, usual or set(), rng, kind=slots[day], used=spread,
                not_these=[r.id for r in chosen.values()],
            )  # fmt: skip
            if choice is None:
                warnings.append(
                    "Rugbrød med pålæg er ikke med i planen, fordi hverken brød eller pålæg passer "
                    "til jeres allergier og fravalg."
                    if not have
                    else f"Der er kun {len(have)} dage med rugbrød, fordi der ikke var mere pålæg, "
                    "der passer til jeres allergier og fravalg."
                )
                break
            chosen[day], rye_days[day] = choice
            look_up([choice.recipe])
            spread.update(t.key for t in rye.toppings_of(choice.recipe.id))
            have.append(day)
    # A ready meal: on the busy weekdays first, and spread like the bread.
    ready_days: dict[int, str] = {}
    fitting = [
        r for m in (meals or [] if wanted_ready else [])
        if _allowed(r := dish(ready.recipe_of(m), profile), profile, profile.all_dislikes())
    ]  # fmt: skip
    for _ in range(wanted_ready):
        free = [d for d in home_days if d not in chosen]
        taken = {r.name.lower() for r in chosen.values()}
        options = [r for r in fitting if r.name.lower() not in taken]
        if not free or not options:
            n = len(ready_days)
            why = ("resten af dagene er taget" if not free
                   else "butikken ikke har flere, der passer sikkert til jer")  # fmt: skip
            warnings.append(f"Der er {n or 'ingen'} færdigretter i planen, fordi {why}.")
            break
        day = max(free, key=lambda d: (
            weekday(d) < 5, min([3, *(abs(d - h) for h in ready_days)]), slots[d] == "fri", -d
        ))  # fmt: skip
        kinds = {chosen[d].dish for d in ready_days}
        # Offers and favourites stand first, so only skip one when it is like another.
        meal = min(options, key=lambda r: (r.id in avoided, r.dish in kinds))
        chosen[day] = meal
        if hit := ready.offer_of(meal):
            hits[meal.id] = [OfferHit(**hit)]
            on_offer.add(meal.id)
        else:
            hits[meal.id] = []
        ready_days[day] = "Færdigret på tilbud." if hit else "Færdigret: den skal kun varmes."
    used = {r.id for r in chosen.values()}
    # A little pålæg is no dinner of red meat. It does count in the kostråd's grams.
    red_meat = sum(1 for r in chosen.values() if r.protein == "rødt kød" and not rye.is_rye(r.id))
    free_picks = 0
    wanted = set(profile.favourite_recipes) - avoided
    by_choice: set[int] = set()
    repeats: dict[int, Recipe] = {}

    reused: dict[int, list[str]] = {}
    to_freeze: dict[int, list[str]] = {}
    fixed = sum(r.protein == "fisk" for r in chosen.values())
    free_days = [d for d in range(days) if d not in chosen]
    kinds_left = _slots(max(0, fish_n - fixed), veg_n, len(free_days))
    slots = ["fri"] * days
    for d, kind in zip(free_days, kinds_left, strict=True):
        slots[d] = kind
    want_leftovers = max(0, min(days // 2, rules.leftover_dinners if leftover_dinners is None
                                else leftover_dinners))  # fmt: skip
    spacing = max(2, days // want_leftovers) if want_leftovers else days
    leftover_days: set[int] = set()
    for day in range(days):
        current_day[0] = day
        prev = chosen.get(day - 1)
        beside = [prev or before.get(day - 1), chosen.get(day + 1)]
        if (
            len(leftover_days) < want_leftovers
            and day not in chosen
            and prev is not None
            and prev.leftovers_ok
            and prev.protein != "fisk"  # the fish days are counted
            and not conflicts(prev, avoids)
            and not _alike(prev, chosen.get(day + 1))
            and day - 1 not in leftover_days
            and all(abs(day - d) >= spacing for d in leftover_days)
        ):
            chosen[day] = prev  # cooked double yesterday
            leftover_days.add(day)
            reused[day], to_freeze[day] = stock.take(prev, day, scale(prev))
            continue
        if day in chosen:
            reused[day], to_freeze[day] = stock.take(chosen[day], day, scale(chosen[day]))
            continue
        slot = slots[day]

        def ok(
            r: Recipe, varied: bool, on_sale: bool, day: int = day, slot: str = slot,
            beside: list[Recipe | None] = beside, red_meat: int = red_meat,
        ) -> bool:  # fmt: skip
            if r.id in used or not allowed_time(r, day):
                return False
            if (slot == "fisk") != (r.protein == "fisk"):
                return False  # as many fish days as they asked for, no more
            if slot == "vegetar" and not r.vegetarian:
                return False
            if slot == "fri" and r.protein == "rødt kød" and red_meat >= max_red:
                return False
            if any(_alike(r, o) for o in beside):
                return False
            if varied and any(o is not None and o.protein == r.protein for o in beside):
                return False
            return not (on_sale and use_offers and r.id not in on_offer)

        pick = None

        # What they chose themselves goes first, but keeps the rules in ``ok``. Offers count here
        # too: without one it waits until no other dish on offer fits.
        def chosen_by_them(
            on_sale: bool, ok: Callable[..., bool] = ok, day: int = day
        ) -> Recipe | None:
            for varied in (True, False):
                options = [
                    r for r in pool
                    if r.id in wanted and ok(r, varied, on_sale) and days_apart(r, day) is None
                ]  # fmt: skip
                if options:
                    return max(options, key=score)
            return None

        if pick := chosen_by_them(True):
            by_choice.add(day)
        # Without what they would rather avoid, also on a fish or meat-free day. Then all dishes.
        tiers = [(easy, slot), (easy, "fri"), (pool, slot)] if avoids else [(pool, slot)]
        for dishes, kind in tiers:
            if pick is not None:
                break
            # Not eaten lately goes before the offers. The cuisine rule in ``ok`` is never relaxed.
            for varied, on_sale in ((True, True), (False, True), (True, False), (False, False)):
                if use_offers and not on_sale and (theirs := chosen_by_them(False)):
                    pick = theirs
                    by_choice.add(day)
                    break
                options = [
                    r for r in dishes
                    if ok(r, varied, on_sale, slot=kind) and days_apart(r, day) is None
                ]  # fmt: skip
                if options:
                    pick = max(options, key=score)
                    break
            else:  # all that fit were eaten lately: the one longest ago
                options = [r for r in dishes if ok(r, False, False, slot=kind)]
                if options:
                    pick = max(options, key=lambda r, day=day: (days_apart(r, day) or 0, score(r)))
        if pick is None:  # relax everything but gluten, allergies, dislikes and repeats
            options = [r for r in pool if r.id not in used] or pool
            options = _without(options, profile) or options
            options = [r for r in options if (r.protein == "fisk") == (slot == "fisk")] or options
            options = [r for r in options if not any(_alike(r, o) for o in beside)] or options
            pick = max(options, key=lambda r, day=day: (days_apart(r, day) or 999, score(r)))
        if days_apart(pick, day) is not None:
            repeats[day] = pick
        if use_offers and pick.id not in on_offer and day not in by_choice:
            free_picks += 1
        chosen[day] = pick
        reused[day], to_freeze[day] = stock.take(pick, day, scale(pick))
        used.add(pick.id)
        red_meat += pick.protein == "rødt kød"

    if use_offers and free_picks:
        warnings.append(
            f"Kun {days - len(leftover_days) - len(rye_days) - len(ready_days) - free_picks} retter passede til ugens tilbud. "
            f"{free_picks} er valgt uden tilbud."
        )

    needed = days - len(leftover_days) - len(rye_days) - len(ready_days)
    if not rules.own_recipes and len(pool) < needed:
        warnings.append(
            f"Kun {len(pool)} {'ret' if len(pool) == 1 else 'retter'} med en kendt opskrift "
            f"passer til jer, så noget går igen. {OWN_OFF}"
        )

    if repeats:
        n = len(repeats)
        warnings.append(
            f"{n} {'ret' if n == 1 else 'retter'} er spist for mindre end "
            f"{rules.repeat_after_days} dage siden, fordi der ikke var flere nye, der passer: "
            f"{', '.join(r.name for r in repeats.values())}."
        )

    # Madpakker
    mp_members = [m.name for m in profile.madpakke_members()]
    if madpakke and not mp_members:
        mp_members = [m.name for m in profile.members if m.age_group in ("voksen", "teenager")]
    if madpakke is False:
        mp_members = []
    madpakker: list[PlannedMadpakke] = []
    extra_portions = {d: 0.0 for d in range(days)}
    mp_library = _madpakker(profile)
    if mp_members and not mp_library and profile.allergies():
        warnings.append(
            "Ingen af appens madpakker passer til jeres allergier, så der er kun madpakker de "
            "dage, hvor der er rester."
        )
    mp_recipes: list[Recipe] = []
    if mp_members:
        rotation = list(mp_library)
        rng.shuffle(rotation)
        for day in range(days):
            if weekday(day) >= 5:
                continue  # madpakker on weekdays only
            the_date = start + timedelta(days=day)
            evening_before = chosen.get(day - 1) if day > 0 else None
            if (
                rules.leftovers_for_madpakke
                and evening_before
                and evening_before.leftovers_ok
                and day - 1 not in leftover_days  # not leftovers of leftovers
                and not (rotation and conflicts(evening_before, avoids))
            ):
                extra_portions[day - 1] += len(mp_members)
                madpakker.append(PlannedMadpakke(
                    date=the_date, weekday=WEEKDAYS[weekday(day)], members=mp_members,
                    leftovers_from=evening_before.id, name=f"Rester: {evening_before.name}",
                ))  # fmt: skip
                mp_recipes.append(evening_before)
            elif rotation:
                r = rotation[day % len(rotation)]
                madpakker.append(PlannedMadpakke(
                    date=the_date, weekday=WEEKDAYS[weekday(day)], members=mp_members, recipe_id=r.id,
                    name=r.name,
                ))  # fmt: skip
                mp_recipes.append(r)

    for day in leftover_days:
        extra_portions[day - 1] += portions
    dinners = []
    for day in range(days):
        r = chosen[day]
        reason = None
        if day in leftover_days:
            reason = "Rester fra i går."
        elif day in rye_days:
            reason = rye_days[day]
        elif day in ready_days:
            reason = ready_days[day]
        elif day in kept:
            reason = "I beholdt den fra sidste plan."
        elif day in pinned:
            reason = "Jeres ønske."
        elif day in by_choice:
            reason = "I har tilvalgt den."
        elif found := conflicts(r, avoids):
            reason = f"Har {listed(found)}. Der var ikke nok andre retter, der passede."
        elif r.id in on_offer:
            reason = None  # the offers are shown at the ingredients
        elif in_season(r, day) >= IN_SEASON:
            reason = "Passer til årstiden."
        dinners.append(PlannedDinner(
            date=start + timedelta(days=day), weekday=WEEKDAYS[weekday(day)], recipe_id=r.id,
            name=r.name,
            minutes=r.minutes, oven_minutes=r.oven_minutes, protein=r.protein, portions=round(portions, 2),
            cook_portions=0 if day in leftover_days else round(portions + extra_portions[day], 2),
            offers=[] if day in leftover_days else hits[r.id], reason=reason,
            uses_leftovers=[] if day in leftover_days else reused.get(day, []),
            freeze=[] if day in leftover_days else to_freeze.get(day, []),
            leftover=day in leftover_days,
        ))  # fmt: skip

    report = check_week(
        [chosen[d] for d in range(days)], mp_recipes, fish_n, days=days, ordinary=profile.ordinary
    )
    return WeekPlan(
        id=uuid.uuid4().hex[:12],
        created=datetime.now(),
        week_start=start,
        portions=round(portions, 2),
        ordinary=profile.ordinary,
        dinners=dinners,
        madpakker=madpakker,
        kostraad=report,
        warnings=warnings,
        offers_only=rules.offers_only,
        offers_checked=len(offers),
        days=days,
        leftovers=stock.remaining(days),
        left_after=[CarryItem(**it) for it in stock.items(days)],
        carried=list(carried or []),
    )


def _bread(
    profile: Profile,
    offers: list[OfferProduct],
    usual: set[str],
    rng: random.Random,
    *,
    kind: str = "fri",
    used: Counter[str] | None = None,
    not_these: Iterable[str] = (),
) -> rye.Choice | None:
    """Rye bread with pålæg that this household can have. Without what they would rather avoid,
    when there is any. ``offers``: only those from ``rye.sure``."""
    dislikes, avoids = profile.all_dislikes(), profile.avoids()
    cheap = rye.on_offer(offers, profile)
    likes = [w.strip().lower() for w in profile.likes if w.strip()]

    def allowed(r: Recipe) -> bool:
        return _allowed(dish(r, profile), profile, dislikes)

    def pleasant(r: Recipe) -> bool:
        return allowed(r) and not conflicts(r, avoids)

    for fits in (pleasant, allowed) if avoids else (allowed,):
        choice = rye.choose(
            fits, lambda r: any(about(r, w) for w in likes), cheap, usual, rng, kind=kind,
            red_meat=profile.rules.max_red_meat_dinners > 0, used=used, not_these=not_these,
        )  # fmt: skip
        if choice:
            return choice._replace(recipe=dish(choice.recipe, profile))
    return None


def _madpakke_without(plan: WeekPlan, recipe_id: str, on: date, profile: Profile) -> WeekPlan:
    """The madpakke that day is not leftovers of this dish any more, but one from the library."""
    library = _madpakker(profile)
    madpakker = []
    for n, m in enumerate(plan.madpakker):
        if m.leftovers_from == recipe_id and m.date == on:
            r = library[n % len(library)] if library else None
            m = m.model_copy(update={
                "leftovers_from": None, "recipe_id": r.id if r else None,
                "name": r.name if r else "Ingen rester til madpakken",
            })  # fmt: skip
        madpakker.append(m)
    return plan.model_copy(update={"madpakker": madpakker})


def _instead(
    plan: WeekPlan,
    day: int,
    profile: Profile,
    offers: list[OfferProduct] | None,
    extra_recipes: list[Recipe] | None,
    rng: random.Random,
    eaten_before: dict[int, str] | None,
    eaten: dict[str, date] | None,
) -> tuple[list[Recipe], Callable[[Recipe], float]]:
    """What a day's dinner can be changed to, and how well each dish fits the rest of the plan."""
    old = plan.dinners[day]
    used = {d.recipe_id for d in plan.dinners}
    options = [r for r in dinner_pool(profile, extra_recipes) if r.id not in used]
    options = _without(options, profile) or options
    if old.leftover:  # it had yesterday's dish: any other kind is better
        options = [r for r in options if r.protein != old.protein] or options
    after = day + 1
    while after < len(plan.dinners) and plan.dinners[after].leftover:
        after += 1  # the leftovers follow the new dish
    ids = [
        plan.dinners[day - 1].recipe_id if day else (eaten_before or {}).get(-1, ""),
        plan.dinners[after].recipe_id if after < len(plan.dinners) else "",
    ]
    near = [find_dish(rid, extra_recipes, profile) for rid in ids]
    varied = [r for r in options if not any(_alike(r, o) for o in near)] or options

    def gap(r: Recipe) -> int:
        last = (eaten or {}).get(r.id)
        limit = profile.rules.repeat_after_days
        return limit if last is None else min(limit, abs((old.date - last).days))

    fresh = [r for r in varied if gap(r) == profile.rules.repeat_after_days]
    if not fresh:  # all were eaten lately: the ones longest ago
        fresh = [r for r in varied if gap(r) == max(map(gap, varied))]
    # Prefer a dish that uses what the other days leave over.
    stock = _replay(plan, profile, extra_recipes, offers, until=day)
    portions = plan.portions or 1

    found = IndexedOffers(offers or [])
    omit = profile.omitted()

    def score(r: Recipe) -> float:
        s = stock.score(r, day, portions / r.servings) + rng.random()
        s += _offer_points(r, _offer_hits(r, found, omit)) + _source_points(r)
        s += _easy_points(r) if plan.easy else 0
        return s + SEASON_SWAP * season.fit(r, old.date) if profile.rules.seasonal else s

    return fresh, score


class Suggestion(BaseModel):
    recipe_id: str
    name: str
    offers: list[OfferHit] = Field(default_factory=list)


SUGGESTED = 6


def suggest_dinners(
    plan: WeekPlan,
    day: int,
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    extra_recipes: list[Recipe] | None = None,
    seed: int | None = None,
    eaten_before: dict[int, str] | None = None,
    eaten: dict[str, date] | None = None,
) -> list[Suggestion]:
    """A few dishes to choose between instead of a day's dinner: first those on offer, and not
    all with the same kind of meat."""
    options, score = _instead(
        plan, day, profile, offers, extra_recipes, random.Random(seed), eaten_before, eaten
    )
    found = IndexedOffers(offers or [])
    hits = {r.id: _offer_hits(r, found, profile.omitted()) for r in options}
    liked = set(profile.favourite_recipes)
    points = {r.id: score(r) + 4 * (r.id in liked) for r in options}
    best = sorted(options, key=lambda r: -points[r.id])
    kinds: Counter[str] = Counter()
    chosen, rest = [], []
    for r in best:
        kinds[r.protein] += 1
        (chosen if kinds[r.protein] <= 2 else rest).append(r)
    return [
        Suggestion(recipe_id=r.id, name=r.name, offers=hits[r.id])
        for r in [*chosen, *rest][:SUGGESTED]
    ]


def swap_dinner(
    plan: WeekPlan,
    day: int,
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    extra_recipes: list[Recipe] | None = None,
    recipe_id: str | None = None,
    seed: int | None = None,
    eaten_before: dict[int, str] | None = None,
    eaten: dict[str, date] | None = None,
    usual: set[str] | None = None,
    to_rye: bool | None = None,
) -> WeekPlan:
    """Change one day's dinner: to ``recipe_id``, or to the best other dish of the same kind.
    Rye bread gets other pålæg. ``to_rye``: rye bread on a day with hot food, or (False) hot food
    again. Bread leaves nothing to heat, so what should have been leftovers of the old dish gets a
    dish of its own."""
    bread = not recipe_id and (
        rye.is_rye(plan.dinners[day].recipe_id) if to_rye is None else to_rye
    )
    no_rest = bread or ready.is_ready(recipe_id or "")  # nothing is left for tomorrow
    if no_rest and day + 1 < len(plan.dinners) and plan.dinners[day + 1].leftover:
        plan = swap_dinner(
            plan, day + 1, profile, extra_recipes=extra_recipes, seed=seed, eaten=eaten
        )  # fmt: skip
    old = plan.dinners[day]
    reason = "Byttet af jer."
    if recipe_id:
        new = find_dish(recipe_id, extra_recipes, profile)
        if new is None or new.kind != "aftensmad":
            raise ValueError(f"Ukendt opskrift: {recipe_id}")
        if profile.gluten_free and not is_gluten_free(new):
            raise ValueError("Opskriften er ikke glutenfri.")
        refuse_allergens(new, profile)
    elif bread:
        offers = rye.sure(offers or [], profile)
        ids = [d.recipe_id for d in plan.dinners if rye.is_rye(d.recipe_id)]
        spread = Counter(t.key for rid in [*ids, old.recipe_id] for t in rye.toppings_of(rid))
        kind = "fisk" if old.protein == "fisk" else "fri"
        kind = "vegetar" if old.protein in ("bælgfrugter", "æg og mejeri") else kind
        choice = _bread(
            profile, offers, usual or set(), random.Random(seed), kind=kind, used=spread,
            not_these=ids,
        )  # fmt: skip
        if choice is None:
            raise ValueError("Der er ikke mere pålæg, der passer til jer. Vælg selv en ret.")
        new, reason = choice
    else:
        options, score = _instead(
            plan, day, profile, offers, extra_recipes, random.Random(seed), eaten_before, eaten
        )
        options = [r for r in options if r.protein == old.protein] or options
        if not options:
            hint = "" if profile.rules.own_recipes else f" {OWN_OFF}"
            raise ValueError(f"Der er ikke flere retter at bytte til.{hint}")
        new = max(options, key=score)
    hits = _offer_hits(new, offers or [], profile.omitted())
    if hit := ready.offer_of(new):
        hits = [OfferHit(**hit)]
    dinners = list(plan.dinners)
    update: dict = {
        "recipe_id": new.id, "name": new.name, "minutes": new.minutes, "oven_minutes": new.oven_minutes, "protein": new.protein,
        "offers": hits, "reason": reason, "moved": False,
    }  # fmt: skip
    if old.leftover:  # a real dish again: yesterday cooks for one day only
        prev = dinners[day - 1]
        dinners[day - 1] = prev.model_copy(
            update={
                "cook_portions": round(max(prev.portions, prev.cook_portions - old.portions), 2)
            }
        )
        update |= {"leftover": False, "cook_portions": old.portions}
    dinners[day] = old.model_copy(update=update)
    after = dinners[day + 1] if day + 1 < len(dinners) else None
    if after and (after.leftover or after.moved):  # tomorrow's leftovers follow
        dinners[day + 1] = dinners[day + 1].model_copy(update={
            "recipe_id": new.id, "name": new.name, "minutes": new.minutes, "oven_minutes": new.oven_minutes, "protein": new.protein,
        })  # fmt: skip
    next_day = old.date + timedelta(days=1)
    if bread or new.ready:
        plan = _madpakke_without(plan, old.recipe_id, next_day, profile)
    madpakker = [
        m.model_copy(update={"leftovers_from": new.id, "name": f"Rester: {new.name}"})
        if m.leftovers_from == old.recipe_id and m.date == next_day
        else m
        for m in plan.madpakker
    ]
    return _refresh(
        plan.model_copy(update={"dinners": dinners, "madpakker": madpakker}),
        profile, extra_recipes, offers,
    )  # fmt: skip


def set_leftovers(
    plan: WeekPlan,
    day: int,
    on: bool,
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    extra_recipes: list[Recipe] | None = None,
) -> WeekPlan:
    """Cook double on ``day`` so ``day + 1`` is leftovers (``on``), or give ``day + 1`` its own
    dish again (not ``on``)."""
    if not 0 <= day < len(plan.dinners) - 1:
        raise ValueError("Der er ingen dag efter i planen.")
    if not on:
        if not plan.dinners[day + 1].leftover:
            return plan
        return swap_dinner(plan, day + 1, profile, offers, extra_recipes)
    if plan.dinners[day].leftover:
        raise ValueError("Den dag er selv rester. Vælg dagen før.")
    if rye.is_rye(plan.dinners[day].recipe_id):
        raise ValueError("Rugbrød smøres samme dag, så der bliver ingen rester at varme.")
    if ready.is_ready(plan.dinners[day].recipe_id):
        raise ValueError("En færdigret er til én aften. Vælg en ret, I selv laver.")
    if plan.dinners[day].skipped or plan.dinners[day + 1].skipped:
        raise ValueError("Den ene af dagene er fravalgt. Vælg den til først.")
    if plan.dinners[day + 1].leftover:
        return plan
    if day + 2 < len(plan.dinners) and plan.dinners[day + 2].leftover:
        plan = swap_dinner(plan, day + 2, profile, offers, extra_recipes)
    dinners = list(plan.dinners)
    cook, nxt = dinners[day].model_copy(update={"moved": False}), dinners[day + 1]
    # A madpakke from tomorrow's dinner gets a dish from the madpakke library instead.
    library = _madpakker(profile)
    madpakker = []
    for n, m in enumerate(plan.madpakker):
        if m.leftovers_from == nxt.recipe_id and m.date == nxt.date + timedelta(days=1) and library:
            r = library[n % len(library)]
            m = m.model_copy(update={"leftovers_from": None, "recipe_id": r.id, "name": r.name})
        madpakker.append(m)
    dinners[day] = cook.model_copy(
        update={"cook_portions": round(cook.cook_portions + nxt.portions, 2)}
    )
    dinners[day + 1] = cook.model_copy(update={
        "date": nxt.date, "weekday": nxt.weekday, "portions": nxt.portions, "cook_portions": 0,
        "offers": [], "reason": "Rester fra i går.", "uses_leftovers": [], "freeze": [],
        "leftover": True,
    })  # fmt: skip
    return _refresh(
        plan.model_copy(update={"dinners": dinners, "madpakker": madpakker}),
        profile, extra_recipes, offers,
    )  # fmt: skip


def set_portions(
    plan: WeekPlan,
    day: int,
    portions: int,
    profile: Profile,
    extra_recipes: list[Recipe] | None = None,
) -> WeekPlan:
    """How many eat that evening. What is cooked for the day after and madpakker comes on top."""
    if plan.dinners[day].leftover:
        raise ValueError("Den dag er rester. Skift antallet dagen før.")
    dinners = list(plan.dinners)
    dinners[day] = dinners[day].model_copy(update={"portions": float(portions)})
    return _refresh(plan.model_copy(update={"dinners": dinners}), profile, extra_recipes, None)


def set_skipped(
    plan: WeekPlan,
    day: int,
    skipped: bool,
    profile: Profile,
    extra_recipes: list[Recipe] | None = None,
) -> tuple[WeekPlan, list[str]]:
    """Leave a day out (they eat out, or have food), or take it in again. The dish stays on the
    day, so it is there when they change their mind. Also returns what else changed, in words."""
    old = plan.dinners[day]
    if old.skipped == skipped:
        return plan, []
    dinners = list(plan.dinners)
    dinners[day] = old.model_copy(
        update={
            "skipped": skipped, "skipped_bought": skipped and plan.purchase is not None,
            "passed": False, "left_out": False, "had": False,
        }
    )  # fmt: skip
    new = _refresh(plan.model_copy(update={"dinners": dinners}), profile, extra_recipes, None)

    now = new.dinners[day]
    before = new.dinners[day - 1] if day else None
    after = new.dinners[day + 1] if day + 1 < len(dinners) else None
    notes = []
    if after and not after.skipped and after.moved != plan.dinners[day + 1].moved:
        notes.append(
            f"Der er ingen rester {after.weekday}, så {after.name} laves den dag i stedet."
            if after.moved else f"Der er rester igen {after.weekday}."
        )  # fmt: skip
    if before and now.leftover:
        notes.append(
            f"Der laves kun mad til én dag {before.weekday}." if skipped
            else f"Der laves dobbelt igen {before.weekday}, så {now.weekday} er rester."
        )  # fmt: skip
    elif before and now.moved and not skipped:
        notes.append(f"Retten laves {now.weekday}, fordi {_no_leftovers(before)}.")
    bought = plan.purchase is not None
    for m, was in zip(new.madpakker, plan.madpakker, strict=True):
        if m.was_leftovers and not was.was_leftovers:
            instead = f"Nu er den {m.name}." if m.recipe_id else "Den må I selv finde på."
            notes.append(f"Madpakken {m.weekday} skulle være rester. {instead}")
            if bought and m.recipe_id:
                notes.append("Varerne til den er ikke købt.")
        elif was.was_leftovers and not m.was_leftovers:
            notes.append(f"Madpakken {m.weekday} er rester igen.")
    if bought and skipped and not old.leftover:
        notes.append("Varerne er allerede købt. Frys det, der ikke kan holde sig.")
    elif bought and not skipped and not old.skipped_bought:
        notes.append(f"Varerne til {now.weekday} er ikke købt. Dem skal I selv købe.")
    return new, notes


def drop_passed(
    plan: WeekPlan, as_of: date, profile: Profile, extra_recipes: list[Recipe] | None = None
) -> WeekPlan:
    """The plan without the days before ``as_of``, when nothing was bought for them: no dishes, no
    goods and no leftovers from them. The same plan back when there is nothing to change: it is
    bought, or all of it has passed."""
    gone = [n for n, d in enumerate(plan.dinners) if d.date < as_of and not d.passed]
    if plan.purchase is not None or not gone or plan.dinners[-1].date < as_of:
        return plan
    plan = plan.model_copy(deep=True)  # ``_refresh`` writes on the dinners
    for n in gone:
        d = plan.dinners[n]
        plan.dinners[n] = d.model_copy(
            update={"skipped": True, "passed": True, "left_out": d.skipped}
        )
    return _refresh(plan, profile, extra_recipes, None)


def take_back_passed(
    plan: WeekPlan, profile: Profile, extra_recipes: list[Recipe] | None = None
) -> WeekPlan:
    """They had bought it all along: the days that passed are as they were planned."""
    if not any(d.passed and not d.had for d in plan.dinners):
        return plan
    plan = plan.model_copy(deep=True)
    for n, d in enumerate(plan.dinners):
        if d.passed and not d.had:
            plan.dinners[n] = d.model_copy(
                update={"skipped": d.left_out, "passed": False, "left_out": False}
            )
    return _refresh(plan, profile, extra_recipes, None)


def join_passed(
    old: WeekPlan,
    rest: WeekPlan,
    carried: list[CarryItem],
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    extra_recipes: list[Recipe] | None = None,
) -> WeekPlan:
    """A plan made again after it began: the days of ``old`` that have passed, then ``rest``."""
    bought = old.purchase is not None
    gone = [
        d.model_copy(
            update={
                "skipped": True, "passed": True, "skipped_bought": False,
                "left_out": d.left_out if d.passed else d.skipped,
                "had": d.had or (bought and not d.skipped),
            }
        )
        for d in old.dinners
        if d.date < rest.week_start
    ]  # fmt: skip
    dinners = [*gone, *rest.dinners]
    update = {
        "week_start": old.week_start, "days": len(dinners), "dinners": dinners, "carried": carried
    }  # fmt: skip
    return _refresh(rest.model_copy(update=update), profile, extra_recipes, offers)


def _no_leftovers(before: PlannedDinner) -> str:
    """Why there are no leftovers from the day before."""
    if before.passed:
        return f"der ikke var købt ind til {before.weekday}"
    return f"{before.weekday} er fravalgt"


def _settle(plan: WeekPlan, profile: Profile) -> WeekPlan:
    """No leftovers from a day they left out: the next day cooks the dish itself, and the madpakke
    comes from the library. When the day is taken in again, both go back to leftovers.
    Days that have passed stay as they were."""
    dinners = list(plan.dinners)
    for n in range(1, len(dinners)):
        d, before = dinners[n], dinners[n - 1]
        if d.passed:
            continue
        if d.leftover and before.skipped:
            dinners[n] = d.model_copy(update={
                "leftover": False, "moved": True, "offers": before.offers,
                "reason": f"Laves i dag, fordi {_no_leftovers(before)}.",
            })  # fmt: skip
        elif d.moved and not before.skipped:
            dinners[n] = d.model_copy(update={
                "leftover": True, "moved": False, "offers": [], "uses_leftovers": [],
                "freeze": [], "reason": "Rester fra i går.",
            })  # fmt: skip

    by_date = {d.date: d for d in dinners}
    madpakker = []
    for n, m in enumerate(plan.madpakker):
        evening = by_date.get(m.date - timedelta(days=1))
        if m.date in by_date and by_date[m.date].passed:
            pass
        elif evening and evening.skipped and m.leftovers_from:
            library = _madpakker(profile)
            r = library[n % len(library)] if library else None
            m = m.model_copy(update={
                "leftovers_from": None, "was_leftovers": True, "recipe_id": r.id if r else None,
                "name": r.name if r else "Ingen rester til madpakken",
            })  # fmt: skip
        elif evening and not evening.skipped and m.was_leftovers:
            m = m.model_copy(update={
                "leftovers_from": evening.recipe_id, "was_leftovers": False, "recipe_id": None,
                "name": f"Rester: {evening.name}",
            })  # fmt: skip
        madpakker.append(m)

    dinners = _count_portions(dinners, madpakker)
    return plan.model_copy(update={"dinners": dinners, "madpakker": madpakker})


def change_recipe(
    plan: WeekPlan,
    recipe: Recipe,
    profile: Profile,
    offers: list[OfferProduct] | None = None,
    extra_recipes: list[Recipe] | None = None,
) -> WeekPlan:
    """The same dish by another of its recipes. ``extra_recipes`` must already hold it."""
    hits = _offer_hits(recipe, offers or [], profile.omitted())
    facts = {
        "minutes": recipe.minutes,
        "oven_minutes": recipe.oven_minutes,
        "protein": recipe.protein,
    }
    dinners = [
        d.model_copy(update=facts if d.leftover else {**facts, "offers": hits})
        if d.recipe_id == recipe.id
        else d
        for d in plan.dinners
    ]
    extras = [
        e.model_copy(update={"minutes": recipe.minutes, "oven_minutes": recipe.oven_minutes})
        if e.recipe_id == recipe.id
        else e
        for e in plan.extras
    ]
    return _refresh(
        plan.model_copy(update={"dinners": dinners, "extras": extras}),
        profile, extra_recipes, offers,
    )  # fmt: skip


MAX_EXTRAS = 30


def set_extras(
    plan: WeekPlan,
    extras: list[PlannedExtra],
    profile: Profile,
    extra_recipes: list[Recipe] | None = None,
) -> WeekPlan:
    """The plan with these extra dishes. What is left over afterwards changes with them."""
    if len(extras) > MAX_EXTRAS:
        raise ValueError(f"Højst {MAX_EXTRAS} ekstra retter i en plan.")
    extras = sorted(extras, key=lambda e: e.date)
    return _refresh(plan.model_copy(update={"extras": extras}), profile, extra_recipes, None)


def new_extra(recipe: Recipe, on: date, portions: float, profile: Profile) -> PlannedExtra:
    if recipe.kind == "madpakke":
        raise ValueError("Madpakker kan ikke lægges til her.")
    if profile.gluten_free and not is_gluten_free(recipe):
        raise ValueError("Opskriften er ikke glutenfri.")
    refuse_allergens(recipe, profile)
    return PlannedExtra(
        id=uuid.uuid4().hex[:8], date=on, recipe_id=recipe.id, name=recipe.name,
        minutes=recipe.minutes, oven_minutes=recipe.oven_minutes, kind=recipe.kind, portions=portions,
    )  # fmt: skip


def _refresh(
    plan: WeekPlan,
    profile: Profile,
    extra_recipes: list[Recipe] | None,
    offers: list[OfferProduct] | None,
) -> WeekPlan:
    """The kostråd report and the leftover notes again, after a change to the dinners."""
    plan = _settle(plan, profile)
    eaten = [d for d in plan.dinners if not d.skipped]
    recipes = [find_dish(d.recipe_id, extra_recipes, profile) for d in eaten]
    mp = [
        find_dish(m.leftovers_from or m.recipe_id or "", extra_recipes, profile)
        for m in plan.madpakker
        if m.date not in plan.passed_dates()
    ]
    days = len(plan.dinners)
    home = len(eaten) or 1
    fish_n = round(profile.fish_days() * home / 7)
    report = check_week(
        [r for r in recipes if r],
        [r for r in mp if r],
        fish_n,
        days=home,
        ordinary=profile.ordinary,
    )
    new_plan = plan.model_copy(update={"kostraad": report})
    stock = _replay(new_plan, profile, extra_recipes, offers)  # leftovers change with the dish
    return note_freeze(new_plan, profile, extra_recipes).model_copy(update={
        "leftovers": stock.remaining(days),
        "left_after": [CarryItem(**it) for it in stock.items(days)],
    })  # fmt: skip


def goods_arrive(plan: WeekPlan) -> date:
    """The day the food is in the fridge, as early as it can be when we do not know."""
    first = next((d.date for d in plan.dinners if not d.passed), plan.week_start)
    bought = plan.purchase
    if bought is None or (bought.auto and bought.delivery is None):
        return first  # one delivery, at the start
    if bought.delivery:
        return bought.delivery
    # They told us they bought it. Before the plan began: it may have come the day before.
    return first - timedelta(days=1) if bought.at.date() < first else first


def note_freeze(
    plan: WeekPlan, profile: Profile, extra_recipes: list[Recipe] | None = None
) -> WeekPlan:
    """Note on each dinner what to freeze, counted from the day the food arrives."""
    stock = Stock(pantry={p.lower() for p in profile.pantry}, omit=profile.omitted())
    arrive = goods_arrive(plan)
    for d in plan.dinners:
        if d.skipped or d.leftover:
            d.freeze = []
        elif recipe := find_dish(d.recipe_id, extra_recipes, profile):
            d.freeze = stock.to_freeze(to_buy(recipe, plan), (d.date - arrive).days)
    return plan


def _replay(
    plan: WeekPlan,
    profile: Profile,
    extra_recipes: list[Recipe] | None,
    offers: list[OfferProduct] | None,
    until: int | None = None,
) -> Stock:
    """Cook the plan's dinners in order (up to ``until``) and note leftovers on each day."""
    stock = Stock(
        offers=offers or [], pantry={p.lower() for p in profile.pantry}, omit=profile.omitted()
    )
    stock.seed([c.model_dump() for c in usable_leftovers(plan, profile)])
    for n, d in enumerate(plan.dinners):
        if until is not None and n >= until:
            break
        if d.skipped:
            if until is None:
                d.uses_leftovers = []
            continue
        recipe = find_dish(d.recipe_id, extra_recipes, profile)
        if recipe is None:
            continue
        reused, _ = stock.take(to_buy(recipe, plan), n, (d.portions or 1) / recipe.servings)
        if until is None and not d.leftover:
            d.uses_leftovers = reused
        for e in plan.extras:
            if e.date == d.date and (more := find_dish(e.recipe_id, extra_recipes, profile)):
                stock.take(to_buy(more, plan), n, e.portions / more.servings)
    return stock
