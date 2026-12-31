"""The household: who eats, what they like, what they never eat, and where they shop."""

from __future__ import annotations

import math
import secrets
from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator

from .foodwords import MAX_WORD
from .gluten import Approval

STORES = ("nemlig", "bilkatogo", "rema1000")
StoreName = Literal["nemlig", "bilkatogo", "rema1000"]

# The EU's 14 allergens (regulation 1169/2011, annex II).
Allergen = Literal[
    "gluten", "krebsdyr", "æg", "fisk", "jordnødder", "soja", "mælk", "nødder", "selleri",
    "sennep", "sesam", "sulfitter", "lupin", "bløddyr",
]  # fmt: skip

Diet = Literal["pescetar", "vegetar", "vegansk"]
# What the food must not contain: allergens, and what a diet leaves out (see ``diet.py``).
Restriction = Literal[Allergen, Diet]

# What a member can rather be without. Never gluten: that check has no softer version.
Avoidable = Literal[
    "krebsdyr", "æg", "fisk", "jordnødder", "soja", "mælk", "nødder", "selleri", "sennep",
    "sesam", "sulfitter", "lupin", "bløddyr",
]  # fmt: skip

AgeGroup = Literal["voksen", "teenager", "barn", "småbarn", "baby"]

# How much a member eats compared with an adult (used to scale recipes).
PORTIONS: dict[str, float] = {
    "voksen": 1.0, "teenager": 1.0, "barn": 0.6, "småbarn": 0.4, "baby": 0.25,
}  # fmt: skip


MAX_WORDS = 200


def _short(words: Any) -> Any:
    """Cut, never refused: a household saved before there was a limit must still open."""
    if not isinstance(words, list):
        return words
    return [w[:MAX_WORD] if isinstance(w, str) else w for w in words[:MAX_WORDS]]


# What someone likes or does not like, in their own words (see ``foodwords.py``).
Words = Annotated[list[str], BeforeValidator(_short)]


class Member(BaseModel):
    name: str
    age_group: AgeGroup = "voksen"
    age_checked: date | None = Field(
        None,
        description="Kun for baby: da I sidst sagde, at barnet er under 1 år. Så kan appen spørge "
        "igen efter et halvt år. Ikke en fødselsdato.",
    )
    celiac: bool = Field(False, description="Cøliaki: alt skal være glutenfrit.")
    allergies: list[Allergen] = Field(
        default_factory=list,
        description="Allergener, som hele husstandens mad skal undgå. Bliver i husstanden: "
        "sendes aldrig til AI og skrives aldrig i en log.",
    )
    avoids: list[Avoidable] = Field(
        default_factory=list,
        description="Allergener, som maden helst skal undgå. Et ønske, ikke en allergi: en ret "
        "med det kan komme med, når der er for få andre, eller I selv vælger den.",
    )
    diet: Diet | None = Field(
        None,
        description="Pescetar, vegetar eller vegansk: hele husstandens mad følger den strengeste.",
    )
    madpakke: bool = Field(False, description="Skal have madpakke med på hverdage.")
    dislikes: Words = Field(
        default_factory=list, description="Ting kun denne person ikke vil have."
    )

    @model_validator(mode="before")
    @classmethod
    def _without_birth_date(cls, data: Any) -> Any:
        """The app no longer keeps birth dates. A baby that had turned 1 was already counted as a
        toddler, and still is."""
        if not isinstance(data, dict) or "birth_date" not in data:
            return data
        data = dict(data)
        try:
            born = date.fromisoformat(str(data.pop("birth_date")))
        except ValueError:
            return data
        today = date.today()
        if data.get("age_group") == "baby":
            if (today.year - 1, today.month, today.day) >= (born.year, born.month, born.day):
                data["age_group"] = "småbarn"
            else:
                data.setdefault("age_checked", today)
        return data


class ApprovedProduct(BaseModel):
    """A product whose label the household has checked and found gluten-free, and free of the
    allergens in ``checked_for``. Older approvals were for gluten only."""

    store: StoreName
    product_id: str
    name: str
    brand: str | None = None
    note: str | None = None
    known_gluten: str | None = Field(
        None, max_length=40,
        description="Det korn, varedeklarationen nævnte, da I tjekkede en vare mærket glutenfri.",
    )  # fmt: skip
    checked_for: list[Restriction] = Field(
        default_factory=list, description="Allergener, som etiketten også er tjekket for."
    )
    gluten_checked: bool = Field(
        True,
        description="Nej, når I fik almindelige varer, da I godkendte den. Så gælder "
        "godkendelsen ikke for gluten.",
    )
    despite: bool = Field(
        False, description="Markeret glutenfri af jer, selv om varedeklarationen nævner et korn."
    )
    list_seen: str | None = Field(
        None,
        max_length=64,
        description="Aftryk af den varedeklaration, I så. En anden: spørg igen.",
    )


Need = Literal["laktosefri", "økologisk", "uden parfume", "koffeinfri", "sukkerfri", "hele bønner",
               "2-lags", "3-lags", "4-lags", "5-lags"]  # fmt: skip


class Pin(BaseModel):
    """The exact product the household chose in one store."""

    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    anyway: bool = Field(
        False, description="Købes denne gang, selv om appen fraråder den. Aldrig en godkendelse."
    )


class Favourite(BaseModel):
    """What the household wants when it buys something: "mælk" is lactose-free milk from Arla. See
    ``favourites.py``. It never goes around the gluten check or the allergies."""

    id: str = Field(default_factory=lambda: secrets.token_hex(4), max_length=40)
    good: str = Field(min_length=2, max_length=60, description='Det, den gælder for: "mælk".')
    name: str = Field(min_length=1, max_length=100, description="Det, appen viser.")
    brand: str | None = Field(None, max_length=40)
    needs: list[Need] = Field(default_factory=list, max_length=6)
    pins: dict[StoreName, Pin] = Field(default_factory=dict)
    only: bool = Field(False, description="Altid: køb hellere intet end noget andet.")
    exact: bool = Field(
        False,
        description="Valgt på en linje i indkøbet: gælder kun den. Løg er ikke også rødløg.",
    )
    heart: bool = Field(
        False, description="Hjerte på netop den vare: står øverst på listerne under Indkøb."
    )


class PlanRules(BaseModel):
    """Wishes the planner follows. The defaults follow the Danish kostråd."""

    fish_dinners: int = Field(
        2, ge=0, le=7, description="Så mange aftener om ugen med fisk. 0: ingen."
    )
    vegetarian_dinners: int = Field(
        2, ge=0, le=7, description="Kødfri aftener med bælgfrugter, æg eller ost."
    )
    max_red_meat_dinners: int = Field(2, ge=0, le=7, description="Højst så mange med rødt kød.")
    max_cook_minutes: int | None = Field(
        None, description="Hverdagsretter højst så mange minutter."
    )
    weekend_max_cook_minutes: int | None = None
    budget_per_week: Decimal = Field(Decimal(1000), ge=0, description="Madbudget i kr. pr. uge.")
    plan_days: int = Field(
        7, ge=1, le=14, description="Dage i madplanen. Flere dage: mere kan genbruges."
    )
    offers_only: bool = Field(
        True,
        description=(
            "Byg ugen op om tilbud: hovedingrediensen (kød, fisk eller bælgfrugter) skal være på "
            "tilbud. Slå fra for at vælge frit."
        ),
    )
    seasonal: bool = Field(
        True,
        description="Vælg helst retter, der passer til årstiden. Ingen ret bliver udelukket.",
    )
    pack_tolerance: float = Field(
        0.15,
        ge=0,
        le=0.5,
        description=(
            "Køb ikke en ekstra pakke, hvis der kun mangler så stor en andel (0.15 = 15 %). "
            "Så spiser vi bare lidt mindre."
        ),
    )
    leftovers_for_madpakke: bool = Field(
        True, description="Lav ekstra af aftensmaden, så resterne kan bruges i madpakken."
    )
    repeat_after_days: int = Field(
        30,
        ge=0,
        le=90,
        description=(
            "Foreslå ikke en ret igen, før der er gået så mange dage, siden den blev købt og "
            "spist. 0: ingen grænse."
        ),
    )
    leftover_dinners: int = Field(
        0,
        ge=0,
        le=7,
        description=(
            "Så mange gange i planen laves der dobbelt, så næste dags aftensmad er rester. "
            "Kun retter der kan holde sig."
        ),
    )
    rye_dinners: int = Field(
        0, ge=0, le=14,
        description="Så mange aftener i planen er rugbrød med pålæg i stedet for en varm ret.",
    )  # fmt: skip
    ready_dinners: int = Field(
        0, ge=0, le=14, description="Så mange aftener i planen er en færdigret fra butikken."
    )
    no_soup: bool = Field(False, description="Foreslå aldrig suppe. Den kan stadig vælges selv.")
    own_recipes: bool = Field(
        False,
        description="Appens egne opskrifter (uden kendt kilde, også de nemme udgaver) må komme i "
        "forslag. Uden dem kan de stadig vælges selv.",
    )
    easy: bool | None = Field(
        None, description="Nem mad som fast valg i nye planer. Tom: ikke besvaret."
    )


class Profile(BaseModel):
    household_name: str = "Vores husstand"
    members: list[Member] = Field(
        default_factory=lambda: [
            Member(name="Voksen 1"),
            Member(name="Voksen 2", celiac=True),
            Member(name="Baby", age_group="baby"),
        ]
    )
    ordinary_goods: bool = Field(
        False,
        description="Husstanden har svaret, at ingen skal undgå gluten, og vil have almindelige "
        "varer. Alt er glutenfrit, til den har svaret. Skal én undgå gluten, gælder svaret ikke.",
    )
    hide_treats: bool = Field(
        False,
        description='Menuen "Sødt og salt" er skjult, og slik, is, chips og kager foreslås ikke. '
        "De kan stadig søges frem.",
    )
    organic: bool = Field(
        False,
        description="Vælg øko, når butikken har det, undtagen når den almindelige er på tilbud. "
        "Ellers vælges altid den billigste.",
    )
    likes: Words = Field(default_factory=list, description='Fx "kylling", "mexicansk", "laks".')
    dislikes: Words = Field(default_factory=list, description='Fx "rosenkål", "lever".')
    never_buy: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list, max_length=100,
        description='Ingredienser, der aldrig købes, fx "koriander". Retten kan stadig komme, men '
        "laves uden. Ikke til allergier: de udelukker hele retten.",
    )  # fmt: skip
    favourite_recipes: list[str] = Field(
        default_factory=list, description="Tilvalgte retter (id'er): dem vil vi gerne have."
    )
    excluded_recipes: list[str] = Field(
        default_factory=list, description="Fravalgte retter (id'er): kommer aldrig i en madplan."
    )
    recipe_source: str = Field(
        "valdemarsro", max_length=40, pattern=r"^[a-z0-9]+$",
        description="Foretrukken opskriftskilde, se GET /recipes/sources.",
    )  # fmt: skip
    recipe_choices: dict[
        Annotated[str, Field(max_length=100)], Annotated[str, Field(max_length=40)]
    ] = Field(
        default_factory=dict, max_length=2000,
        description="Valgt opskrift til en ret: {rettens id: opskriftens nøgle}.",
    )  # fmt: skip
    wishes: Words = Field(
        default_factory=list,
        description='Ønsker, fx "tacos fredag". Kommer på madplanen mindst hver 14. dag, til de fjernes.',
    )
    rules: PlanRules = Field(default_factory=PlanRules)
    stores: list[StoreName] = Field(
        default_factory=lambda: ["nemlig", "bilkatogo"],
        description=(
            "Butikker vi vil sammenligne. nemlig.com og BilkaToGo leverer til os. "
            "REMA 1000 er kun Køb & Hent (afhentning) og kan tilføjes."
        ),
    )
    home_store: StoreName | None = Field(
        "nemlig", description="Vores foretrukne butik, når priserne er næsten ens."
    )
    pantry: list[str] = Field(
        default_factory=lambda: ["salt", "peber", "olivenolie", "rapsolie", "eddike", "sukker"],
        description="Ting vi altid har hjemme: kommer ikke på indkøbslisten.",
    )
    approved_products: list[ApprovedProduct] = Field(
        default_factory=list, description="Varer hvor vi har tjekket etiketten: glutenfri."
    )
    blocked_products: list[str] = Field(
        default_factory=list, description='Varer vi aldrig vil have, som "butik:id".'
    )

    favourite_products: list[Favourite] = Field(
        default_factory=list, description="Faste valg: mælk er laktosefri fra Arla."
    )
    picks: dict[str, dict[StoreName, Pin]] = Field(
        default_factory=dict, exclude=True,
        description="Kun mens en plan prissættes: varer valgt til netop den (WeekPlan.picks).",
    )  # fmt: skip
    guide_step: int | None = Field(
        None, ge=0, le=20,
        description="Så langt er husstanden i opstartsguiden. Tom: den er færdig.",
    )  # fmt: skip

    @field_validator("ordinary_goods", mode="before")
    @classmethod
    def _only_a_clear_yes(cls, value: Any) -> bool:
        """Whatever cannot be read as that answer means gluten-free."""
        return value is True

    @model_validator(mode="after")
    def _the_strictest_wins(self) -> Profile:
        """The answer goes when someone must avoid gluten. So it has to be given again before
        they get ordinary goods, also when that person or that choice is removed later."""
        if self._avoids_gluten():
            self.ordinary_goods = False
        return self

    def _avoids_gluten(self) -> bool:
        return any(m.celiac or "gluten" in m.allergies for m in self.members)

    @property
    def ordinary(self) -> bool:
        """Ordinary goods and dishes with gluten. Never for a household where one avoids it."""
        return self.ordinary_goods is True and not self._avoids_gluten()

    @property
    def gluten_free(self) -> bool:
        return not self.ordinary

    def allergies(self) -> list[str]:
        """What the food must not contain, for everyone together: kitchen and pots are shared.
        Never says who it is for."""
        chosen: set[str] = {a for m in self.members for a in m.allergies}
        found = [a for a in get_args(Allergen) if a in chosen]
        diet = self.diet()
        return [*found, diet] if diet else found

    def fish_days(self) -> int:
        """Evenings with fish a week. None for those who do not eat it."""
        return 0 if self.diet() in ("vegetar", "vegansk") else self.rules.fish_dinners

    def diet(self) -> str | None:
        """The strictest diet in the household, as for gluten: kitchen and pots are shared."""
        chosen = {m.diet for m in self.members}
        return next((d for d in ("vegansk", "vegetar", "pescetar") if d in chosen), None)

    def avoids(self) -> list[str]:
        """What the food should rather not contain. An allergy to the same goes before it."""
        chosen = {a for m in self.members for a in m.avoids} - set(self.allergies())
        return [a for a in get_args(Allergen) if a in chosen]

    def checked_for(self, key: str) -> set[str]:
        """The allergens the household has checked a product's label for."""
        return {
            a
            for p in self.approved_products
            if f"{p.store}:{p.product_id}" == key
            for a in p.checked_for
        }

    def portions(self) -> float:
        """How many adult portions the household eats at dinner. Always whole ones, rounded up."""
        return float(math.ceil(round(sum(PORTIONS[m.age_group] for m in self.members), 2)) or 1)

    def all_dislikes(self) -> list[str]:
        words = [*self.dislikes, *(d for m in self.members for d in m.dislikes)]
        return sorted({w.strip().lower() for w in words if w.strip()})

    def omitted(self) -> list[str]:
        """What is never bought (see ``omit.py``)."""
        return sorted({" ".join(w.lower().split()) for w in self.never_buy if w.strip()})

    def approved_keys(self) -> set[str]:
        return set(self.approvals())

    def approvals(self) -> dict[str, Approval]:
        """Products approved as gluten-free, with what they had seen in the ingredient list."""
        return {
            f"{p.store}:{p.product_id}": Approval(p.known_gluten, p.despite, p.list_seen)
            for p in self.approved_products
            if p.gluten_checked
        }

    def madpakke_members(self) -> list[Member]:
        return [m for m in self.members if m.madpakke]


def health_facts(profile: Profile) -> Counter[str]:
    """What the members have told about what they cannot or will not eat: data about health."""
    told: Counter[str] = Counter()
    for m in profile.members:
        told.update(["cøliaki"] * m.celiac)
        told.update(f"allergi {a}" for a in m.allergies)
        told.update(f"undgår {a}" for a in m.avoids)
        told.update(f"kost {d}" for d in [m.diet] if d)
    return told


def new_household() -> Profile:
    """Where a new household starts. All food is gluten-free until they have said that they do not
    need it, so a plan made before the guide is finished is never the unsafe one."""
    return Profile(members=[Member(name="Voksen 1")], guide_step=0)


def _merge(before: Any, after: Any, now: Any) -> Any:
    if before == after:
        return now
    if now == before:
        return after
    if isinstance(after, dict):
        added = {k: v for k, v in now.items() if k not in before and k not in after}
        return added | {k: _merge(before.get(k), v, now.get(k)) for k, v in after.items()}
    if isinstance(after, list):
        kept = [x for x in now if x in after or x not in before]
        return kept + [x for x in after if x not in before and x not in kept]
    return after


def _merge_members(before: list[Any], after: list[Any], now: list[Any]) -> list[Any]:
    """People have no id, so they are told apart by their place. That is safe when the others only
    changed something about a person or added one, and then no allergy is lost when two phones save
    at once. Else the last one wins, as a person's allergies must never end up on another."""
    if before == after:
        return now
    size = len(before)
    same = [m["name"] for m in before] == [m["name"] for m in now[:size]]
    if not same or len(after) < size:
        return after
    changed = [_merge(b, a, n) for b, a, n in zip(before, after, now, strict=False)]
    return changed + now[size:] + [m for m in after[size:] if m not in now[size:]]


def merge_profile(before: Profile, after: Profile, now: Profile) -> Profile:
    """``now`` with the change from ``before`` to ``after``. When two phones changed the same
    field, lists keep what both added, and for the rest the last one wins."""
    b, a, n = before.model_dump(), after.model_dump(), now.model_dump()
    merged = {k: _merge(b[k], a[k], n[k]) for k in a if k != "members"}
    merged["members"] = _merge_members(b["members"], a["members"], n["members"])
    merged["stores"] = merged["stores"] or a["stores"]
    if merged["home_store"] not in merged["stores"]:
        merged["home_store"] = next(iter(merged["stores"]), None)
    return Profile.model_validate(merged)
