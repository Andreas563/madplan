"""Use the whole pack: plan so that what is left after one dinner goes into a later one.

Everything is bought in one order at the start of the period. A recipe needs 300 g potatoes,
but they come in 1 kg bags, so 700 g are left. The planner then prefers dishes later in the
period that use potatoes too, as long as they keep that long.

Shelf life counts from the delivery (day 0):

- Fresh fish and meat keep 1-3 days in the fridge (``fridge_days``). Later in the period they are
  frozen on delivery and thawed in the fridge the day before (the plan says so on that dinner).
- Soft vegetables and herbs (spinach, salad, dill) keep a few days, so dishes with them go early.
- Roots, onions, cabbage, citrus and dry goods keep for weeks.
- An opened can or carton (coconut milk, chopped tomatoes, cream) keeps about 3 days.

The numbers are rough guides from Fødevarestyrelsen's advice and typical Danish pack sizes; the
label in the store is what counts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .offers import OfferProduct, offers_for
from .omit import leaves_out
from .recipes import Ingredient, Recipe
from .units import parse_size

# Days a fresh product keeps in the fridge after delivery, by food group.
GROUP_SHELF: dict[str, int] = {
    "grønt": 6, "frugt": 7, "fisk": 2, "fjerkræ": 2, "rødt kød": 2, "mejeri": 7, "æg": 21,
    "stivelse": 90, "fuldkorn": 90, "bælgfrugter": 90, "fedt": 90, "smag": 90,
}  # fmt: skip

# Exceptions by word in the ingredient's name. The first match wins, so specific words first.
SHELF_WORDS: list[tuple[str, int]] = [
    ("leverpostej", 7),  # cold cuts and tins: unopened, they keep longer than fresh meat
    ("spegepølse", 21),
    ("rullepølse", 7),
    ("kogt skinke", 7),
    ("hamburgerryg", 7),
    ("roastbeef", 5),
    ("kyllingepålæg", 7),
    ("røget laks", 7),
    ("makrel i tomat", 90),
    ("torskerogn", 90),
    ("marinerede sild", 30),
    ("forårsløg", 5),
    ("hvidløg", 30),
    ("rødløg", 30),
    ("løg", 30),
    ("babyspinat", 3),
    ("spinat", 3),
    ("salat", 4),
    ("rucola", 3),
    ("krydderurter", 4),
    ("dild", 4),
    ("persille", 5),
    ("koriander", 4),
    ("basilikum", 4),
    ("purløg", 5),
    ("champignon", 5),
    ("svampe", 5),
    ("avocado", 4),
    ("banan", 5),
    ("bær", 3),
    ("kartof", 21),
    ("gulerød", 21),
    ("rødbede", 21),
    ("pastinak", 21),
    ("selleri", 14),
    ("kål", 14),
    ("porre", 10),
    ("citron", 21),
    ("lime", 21),
    ("æble", 21),
    ("appelsin", 21),
    ("klementin", 14),
    ("ingefær", 21),
    ("chili", 10),
    ("kokosmælk", 3),
    ("hakkede tomater", 3),
    ("flåede tomater", 3),
    ("passata", 4),
    ("fløde", 5),
    ("creme fraiche", 7),
    ("skyr", 10),
    ("yoghurt", 10),
    ("mælk", 6),
    ("hytteost", 7),
    ("feta", 7),
    ("mozzarella", 4),
    ("parmesan", 60),
    ("ost", 21),
    ("tofu", 4),
    ("bønner", 3),
    ("kikærter", 3),
    ("makrel", 3),
    ("ris", 180),
    ("pasta", 180),
    ("linser", 180),
    ("quinoa", 180),
    ("havregryn", 180),
]

FREEZABLE = ("fisk", "fjerkræ", "rødt kød")

# Days raw meat and fish keep in the fridge (5 °C): the most days we do not say "freeze it".
# Fish is Fødevarestyrelsen's advice (one day at 5 °C). They give no days for meat, so that is the
# careful end of foodsafety.gov's chart, which is for 4 °C: minced meat, poultry and sausages 1-2
# days, whole cuts 3-5, bacon a week. Meat we do not know counts as minced.
FRIDGE_GROUP: dict[str, int] = {"fisk": 1, "fjerkræ": 2, "rødt kød": 2}
# The first match wins. Beef in strips or cubes is cut up, so it is not a whole cut.
FRIDGE_WORDS: list[tuple[str, int]] = [
    ("hakket", 2),
    ("strimler", 2),
    ("tern", 2),
    ("bacon", 7),
    ("parmaskinke", 7),
    ("flæskesteg", 3),
    ("stegeflæsk", 3),
    ("nakkefilet", 3),
    ("svinemørbrad", 3),
    ("spareribs", 3),
    ("lammekølle", 3),
    ("oksebøf", 3),
]
TINS = ("tun i vand", "ansjoser")  # never frozen. Once opened they keep as long as GROUP_SHELF.

# Typical pack in the recipe's unit, when no offer tells us better.
PACK_WORDS: list[tuple[str, float]] = [
    ("leverpostej", 200),
    ("spegepølse", 100),
    ("rullepølse", 100),
    ("kogt skinke", 100),
    ("hamburgerryg", 100),
    ("roastbeef", 100),
    ("kyllingepålæg", 100),
    ("røget laks", 200),
    ("makrel i tomat", 125),
    ("torskerogn", 200),
    ("marinerede sild", 250),
    ("hummus", 200),
    ("babyspinat", 150),
    ("spinat", 250),
    ("kartof", 1000),
    ("gulerød", 1000),
    ("rødbede", 750),
    ("hakket", 500),
    ("kyllingebryst", 900),
    ("kyllingeinderfilet", 500),
    ("kyllingeoverlår", 600),
    ("laks", 500),
    ("torsk", 400),
    ("sej", 400),
    ("rejer", 250),
    ("basmati", 1000),
    ("ris", 1000),
    ("pasta", 500),
    ("lasagne", 250),
    ("linser", 500),
    ("quinoa", 500),
    ("kikærter", 400),
    ("bønner", 400),
    ("hakkede tomater", 400),
    ("kokosmælk", 400),
    ("passata", 500),
    ("fløde", 250),
    ("creme fraiche", 200),
    ("mælk", 1000),
    ("yoghurt", 1000),
    ("skyr", 450),
    ("hytteost", 250),
    ("feta", 200),
    ("revet", 175),
    ("parmesan", 100),
    ("ost", 450),
    ("champignon", 250),
    ("cherrytomat", 250),
    ("tomat", 500),
    ("æble", 1000),
    ("cashew", 150),
    ("nødder", 150),
    ("frosne ærter", 450),
    ("ærter", 450),
    ("majs", 300),
]
GROUP_PACK: dict[str, float] = {
    "grønt": 500, "frugt": 500, "fisk": 400, "fjerkræ": 500, "rødt kød": 500, "mejeri": 500,
    "æg": 10, "stivelse": 1000, "fuldkorn": 500, "bælgfrugter": 500, "fedt": 500, "smag": 100,
}  # fmt: skip
EGG_PACK = 10


def shelf_days(ing: Ingredient) -> int:
    name = ing.shop_name.lower()
    return next((d for w, d in SHELF_WORDS if w in name), GROUP_SHELF.get(ing.group, 7))


def freezable(ing: Ingredient) -> bool:
    return ing.group in FREEZABLE


def tinned(ing: Ingredient) -> bool:
    return ing.shop_name.lower().startswith(TINS)


def fridge_days(ing: Ingredient) -> int:
    """Days after delivery that raw meat or fish can wait in the fridge."""
    name = ing.shop_name.lower()
    known = next((d for w, d in SHELF_WORDS if w in name), None)  # cold cuts and tins
    if known is not None:
        return known
    if ing.group != "fisk" and (days := next((d for w, d in FRIDGE_WORDS if w in name), None)):
        return days
    return FRIDGE_GROUP.get(ing.group, 2)


def pack_size(ing: Ingredient, offers: list[OfferProduct] | None = None) -> float:
    """One pack in the recipe's unit. From this week's offer when there is one."""
    for product in offers_for(ing, offers or []):
        size = parse_size(product.size, ing.unit)
        if size and size[1] == ing.unit and size[0] > 0:
            return size[0]
    if ing.unit == "stk":
        return EGG_PACK if ing.group == "æg" else 1
    name = ing.shop_name.lower()
    for word, pack in sorted(PACK_WORDS, key=lambda wp: -len(wp[0])):  # most specific first
        if word in name:
            return pack
    return GROUP_PACK.get(ing.group, 500)


def key(ing: Ingredient) -> tuple[str, str]:
    return (ing.shop_name.lower(), ing.unit)


@dataclass
class Left:
    amount: float
    unit: str
    name: str
    first_day: int  # the dinner it is left over from
    shelf: int
    freezable: bool


@dataclass
class Stock:
    """What is left in opened packs, day by day, while the planner picks dinners."""

    offers: list[OfferProduct] = field(default_factory=list)
    pantry: set[str] = field(default_factory=set)
    omit: list[str] = field(default_factory=list)  # never bought, so nothing is left of it
    left: dict[tuple[str, str], Left] = field(default_factory=dict)

    def _skip(self, ing: Ingredient) -> bool:
        return (
            ing.pantry
            or ing.group == "smag"
            or ing.shop_name.lower() in self.pantry
            or leaves_out(ing, self.omit)
        )

    def usable(self, ing: Ingredient, day: int) -> float:
        """How much of the ingredient is left and still good on ``day``."""
        lo = self.left.get(key(ing))
        if lo is None or lo.amount <= 0:
            return 0.0
        if tinned(ing) and lo.freezable and day - lo.first_day > shelf_days(ing):
            return 0.0  # an opened tin, and nobody froze the rest
        return lo.amount if day <= lo.shelf or lo.freezable else 0.0

    def score(self, recipe: Recipe, day: int, scale: float) -> float:
        """Bonus for using what is left; penalty for fresh food that will not keep that long."""
        bonus = 0.0
        for ing in recipe.ingredients:
            if self._skip(ing):
                continue
            need = ing.amount * scale
            have = self.usable(ing, day)
            if have > 0 and need > 0:
                weight = 2.5 if shelf_days(ing) <= 7 else 1.0  # rescuing fresh food counts most
                bonus += weight * min(1.0, have / need)
            elif not freezable(ing) and day > shelf_days(ing):
                bonus -= 1.5  # e.g. spinach on day 9: pick that dish early instead
        return bonus

    def to_freeze(self, recipe: Recipe, day: int) -> list[str]:
        """What must be frozen on delivery to be cooked ``day`` days after it. Also when it is the
        rest of a pack opened earlier: raw mince from day 2 must not lie in the fridge until day 5,
        so the pack is divided first."""
        return [
            ing.name for ing in recipe.ingredients
            if not self._skip(ing) and freezable(ing) and not tinned(ing) and day > fridge_days(ing)
        ]  # fmt: skip

    def take(self, recipe: Recipe, day: int, scale: float) -> tuple[list[str], list[str]]:
        """Cook the recipe: use leftovers first, open new packs for the rest.

        Returns (what came from leftovers, products to freeze on delivery)."""
        reused: list[str] = []
        for ing in recipe.ingredients:
            if self._skip(ing):
                continue
            need = ing.amount * scale
            k = key(ing)
            have = self.usable(ing, day)
            if have > 0:
                lo = self.left[k]
                used = min(have, need)
                lo.amount -= used
                need -= used
                reused.append(ing.name)
            if need <= 1e-6:
                continue
            pack = pack_size(ing, self.offers)
            packs = math.ceil(need / pack - 0.02)  # 2 %: a pinch short is not a new pack
            rest = max(0.0, packs * pack - need)
            old = self.left.get(k)
            if old and old.amount > 0 and self.usable(ing, day) == 0:
                old.amount = 0  # spoiled: gone
            if rest > 0:
                if old and old.amount > 0:
                    old.amount += rest
                else:
                    self.left[k] = Left(
                        amount=rest, unit=ing.unit, name=ing.shop_name, first_day=day,
                        shelf=shelf_days(ing), freezable=freezable(ing),
                    )  # fmt: skip
        return reused, self.to_freeze(recipe, day)

    def seed(self, items: list[dict]) -> None:
        """Start with what is left from the period before (``CarryItem`` as dicts)."""
        for it in items:
            if it["amount"] > 0:
                self.left[(it["name"].lower(), it["unit"])] = Left(
                    amount=it["amount"], unit=it["unit"], name=it["name"], first_day=-1,
                    shelf=it["good_until"], freezable=it["freezable"],
                )  # fmt: skip

    def items(self, days: int) -> list[dict]:
        """What is left after ``days`` days and still good then, for the next period."""
        return [
            {"name": lo.name, "unit": lo.unit, "amount": round(lo.amount, 1),
             "good_until": lo.shelf, "freezable": lo.freezable}
            for lo in self.left.values()
            if lo.amount > (0.5 if lo.unit == "stk" else 20) and (lo.freezable or lo.shelf >= days)
        ]  # fmt: skip

    def remaining(self, days: int) -> list[str]:
        """What is still left after the period, worth mentioning ("ca. 400 g kartofler")."""
        out = []
        for lo in self.left.values():
            if lo.amount <= 0:
                continue
            if not lo.freezable and days - 1 > lo.shelf:
                continue  # would have spoiled anyway: we do not plan with it
            if lo.shelf > 30:
                continue  # rice, pasta, lentils: they just stay in the cupboard
            if lo.unit == "stk":
                if lo.amount >= 1:
                    out.append(f"{int(lo.amount)} stk {lo.name}")
            elif lo.amount >= 100:
                out.append(f"ca. {int(round(lo.amount, -1))} {lo.unit} {lo.name}")
        return sorted(out)
