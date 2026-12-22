"""Check a week plan against the official Danish dietary guidelines (De officielle kostråd, 2021,
Fødevarestyrelsen), the successors of the kostpyramide:

1. Spis planterigt, varieret og ikke for meget
2. Spis flere grøntsager og frugt (600 g om dagen, mest grønt)
3. Spis mindre kød, vælg bælgfrugter og fisk (højst 350 g tilberedt kød om ugen,
   ca. 350 g fisk om ugen, ca. 100 g bælgfrugter om dagen)
4. Spis mad med fuldkorn (75 g om dagen; glutenfrit: brune ris, quinoa, boghvede, hirse,
   glutenfri havre)
5. Vælg planteolier og magre mejeriprodukter
6. Spis mindre af det søde, salte og fede
7. Sluk tørsten i vand

We only see the dinners and madpakker we plan, not breakfast or snacks, so the check looks at
what we control and gives advice for the rest.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .recipes import Recipe
from .units import grams

RAW_TO_COOKED = 0.7  # meat loses about 30 % weight when cooked
MAX_COOKED_MEAT_PER_WEEK = 350
FISH_PER_WEEK = 350
VEG_PER_DINNER = 250  # of the 600 g a day, a good share belongs at dinner


class Check(BaseModel):
    raad: str
    status: Literal["ok", "obs", "info"]
    detail: str


class KostraadReport(BaseModel):
    checks: list[Check]

    @property
    def ok(self) -> bool:
        return all(c.status != "obs" for c in self.checks)


def _per_portion(recipe: Recipe, group: str) -> float:
    return (
        sum(grams(i.name, i.amount, i.unit) for i in recipe.ingredients if i.group == group)
        / recipe.servings
    )


def check_week(
    dinners: list[Recipe],
    madpakker: list[Recipe],
    fish_target: int,
    days: int = 7,
    ordinary: bool = False,
) -> KostraadReport:
    """The week's targets, scaled to the plan's length (10 days: 10/7 of a week)."""
    checks: list[Check] = []
    k = days / 7
    period = "om ugen" if days == 7 else f"på {days} dage"
    meals = [*dinners, *madpakker]

    veg = [(_per_portion(r, "grønt") + _per_portion(r, "frugt")) for r in dinners]
    avg_veg = sum(veg) / len(veg) if veg else 0
    checks.append(Check(
        raad="Spis flere grøntsager og frugt",
        status="ok" if avg_veg >= VEG_PER_DINNER else "obs",
        detail=f"I snit {avg_veg:.0f} g grønt og frugt pr. portion til aftensmad "
        f"(mål: mindst {VEG_PER_DINNER} g af dagens 600 g). Frugt til mellemmåltider hjælper.",
    ))  # fmt: skip

    fish_days = sum(1 for r in dinners if r.protein == "fisk")
    fish_g = sum(_per_portion(r, "fisk") for r in meals)
    checks.append(Check(
        raad="Spis fisk",
        status="ok" if fish_days >= fish_target or fish_g >= FISH_PER_WEEK * k else "obs",
        detail=f"Fisk {fish_days} aftener, ca. {fish_g:.0f} g pr. person "
        f"(kostrådene: ca. {FISH_PER_WEEK * k:.0f} g {period}, gerne noget fed fisk som laks "
        "og makrel).",
    ))  # fmt: skip

    meat_cooked = sum(_per_portion(r, "rødt kød") for r in meals) * RAW_TO_COOKED
    checks.append(Check(
        raad="Spis mindre kød",
        status="ok" if meat_cooked <= MAX_COOKED_MEAT_PER_WEEK * k else "obs",
        detail=f"Ca. {meat_cooked:.0f} g tilberedt rødt kød pr. person "
        f"(højst {MAX_COOKED_MEAT_PER_WEEK * k:.0f} g {period}, inkl. pålæg).",
    ))  # fmt: skip

    legumes = sum(_per_portion(r, "bælgfrugter") for r in meals)
    veg_days = sum(1 for r in dinners if r.vegetarian)
    checks.append(Check(
        raad="Vælg bælgfrugter",
        status="ok" if veg_days >= round(2 * k) or legumes >= 350 * k else "obs",
        detail=f"{veg_days} kødfri aftener, ca. {legumes:.0f} g bælgfrugter pr. person "
        "(kostrådene: ca. 100 g om dagen).",
    ))  # fmt: skip

    wholegrain = [r.name for r in meals if any(i.group == "fuldkorn" for i in r.ingredients)]
    checks.append(Check(
        raad="Spis mad med fuldkorn",
        status="ok" if len(wholegrain) >= round(3 * k) else "obs",
        detail=f"{len(wholegrain)} måltider med fuldkorn. Mål: 75 g om dagen. Fuldkorn er rugbrød, "
        "havregryn, fuldkornspasta og brune ris."
        if ordinary
        else f"{len(wholegrain)} måltider med glutenfri fuldkorn. Mål: 75 g om dagen. "
        "Glutenfri fuldkorn er brune ris, quinoa, boghvede, hirse og glutenfri havregryn "
        "(kun mærket glutenfri) til morgenmad.",
    ))  # fmt: skip

    checks.append(Check(
        raad="Vælg planteolier og magre mejeriprodukter",
        status="info",
        detail="Opskrifterne bruger oliven- og rapsolie. Vælg mælk og yoghurt med højst 1,5 % fedt "
        "og ost med højst 17 % fedt i hverdagen.",
    ))  # fmt: skip
    checks.append(Check(
        raad="Spis mindre af det søde, salte og fede & sluk tørsten i vand",
        status="info",
        detail="Planen har ingen færdigretter. Drik vand til maden.",
    ))  # fmt: skip
    return KostraadReport(checks=checks)
