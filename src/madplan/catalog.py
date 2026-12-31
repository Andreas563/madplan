"""All recipes by country, as short cards for the app's lists. A phone gets the ingredients and
steps of one dish when it is opened, so the lists stay small and fast."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field

from .allergens import Allergens, of
from .ordinary import dish
from .profile import Profile
from .recipes import DESSERTS, DINNERS, KNOWN, VARIANTS, WORLD, Recipe, is_gluten_free
from .world import COUNTRIES, Country

# Food that normally is wheat, barley or rye. Stock and curry paste are bought gluten-free too, but
# nobody thinks of those dishes as dishes with gluten.
_SWAP = re.compile(
    r"^glutenfri(?:t|e)? (?:pasta|lasagne|gnocchi|mel|brød|rugbrød|burger|rasp|butterdej|kiks|pizza|"
    r"øl|østers|hoisin|miso|gochujang)|tamari\b"
)


class Card(BaseModel):
    id: str
    name: str
    about: str | None = None
    kind: str
    minutes: int
    oven_minutes: int = 0
    protein: str
    cuisine: str | None = None
    tags: list[str]
    own: bool = False
    world: bool = Field(False, description="Fra samlingen: kun i planen, når den er tilvalgt.")
    gluten: Literal["free", "swapped", "only_view", "ordinary"] = Field(
        description="free: ingen. swapped: vores udgave er byttet til glutenfri varer. "
        "only_view: har gluten, og kan kun ses. ordinary: almindelige varer, ikke tjekket."
    )
    allergens: Allergens
    words: str = Field(description="Ingredienserne, til søgning.")
    options: int = Field(1, description="Så mange opskrifter kan retten laves efter.")


class CountryCards(BaseModel):
    code: str | None = Field(description="Landekode til flaget. Tom: ikke ét land.")
    name: str
    area: str | None = Field(None, description="Fx Europa eller Asien. Tom: ikke ét land.")
    dishes: list[str] = Field(description="Id'er, de mest kendte først.")


class Catalog(BaseModel):
    recipes: list[Card]
    countries: list[CountryCards]


def card(recipe: Recipe, profile: Profile) -> Card:
    if profile.ordinary:
        gluten = "ordinary"
        recipe = dish(recipe, profile)
    elif not is_gluten_free(recipe):
        gluten = "only_view"
    elif recipe.normally_gluten or any(_SWAP.search(i.shop_name) for i in recipe.ingredients):
        gluten = "swapped"
    else:
        gluten = "free"
    return Card(
        id=recipe.id, name=recipe.name, about=recipe.about, kind=recipe.kind,
        minutes=recipe.minutes, oven_minutes=recipe.oven_minutes, protein=recipe.protein, cuisine=recipe.kitchen, tags=recipe.tags,
        own=recipe.own is not None, world=recipe.world, gluten=gluten, allergens=of(recipe),
        words=", ".join(i.name for i in recipe.ingredients),
        options=1 + len(VARIANTS.get(recipe.id, ())),
    )  # fmt: skip


def _by_name(country: Country) -> tuple[int, bool, str]:
    """Areas in their own order, Denmark first in its area, then a to å."""
    areas = list(dict.fromkeys(c.area for c in COUNTRIES))
    # Å, æ and ø sort wrongly by themselves: in Danish the alphabet ends with æ, ø, å.
    name = country.name.lower().translate(str.maketrans("æøå", "{|}"))
    return areas.index(country.area), country.code != "DK", name


@lru_cache(maxsize=2)
def _built_in(ordinary: bool) -> Catalog:
    profile = Profile(members=[], ordinary_goods=ordinary)
    recipes = [*DINNERS, *KNOWN, *DESSERTS, *WORLD]
    placed = {rid for c in COUNTRIES for rid in c.ids}
    left = [r for r in recipes if r.id not in placed]
    countries = []
    for c in sorted(COUNTRIES, key=_by_name):
        # The app's other dishes come last in the country with that cuisine.
        more = [r.id for r in left if r.kitchen == c.cuisine]
        left = [r for r in left if r.kitchen != c.cuisine]
        countries.append(
            CountryCards(code=c.code, name=c.name, area=c.area, dishes=[*c.ids, *more])
        )
    countries.append(
        CountryCards(code=None, name="Flere hverdagsretter", dishes=[r.id for r in left])
    )
    return Catalog(recipes=[card(r, profile) for r in recipes], countries=countries)


def catalog(own: list[Recipe], profile: Profile) -> Catalog:
    """``own``: the household's own recipes, and the ones it gets for the app's dishes."""
    built_in = _built_in(profile.ordinary)
    chosen = {r.id: card(r, profile) for r in own if r.variant}
    if chosen:
        cards = [chosen.get(c.id, c) for c in built_in.recipes]
        built_in = built_in.model_copy(update={"recipes": cards})
    mine = [r for r in own if r.kind != "madpakke" and not r.variant]
    if not mine:
        return built_in
    first = CountryCards(code=None, name="Jeres egne", dishes=[r.id for r in mine])
    return Catalog(
        recipes=[*[card(r, profile) for r in mine], *built_in.recipes],
        countries=[first, *built_in.countries],
    )
