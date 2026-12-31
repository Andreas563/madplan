"""Our own gluten-free recipe library.

Every recipe is written gluten-free from the start: no wheat, rye, barley, spelt or ordinary
oats, and anything that is often made with wheat (sauces, broth, tortillas, bread, pasta) is
bought as the "glutenfri" variant. ``tests/test_recipes.py`` checks that no ingredient is
classified as containing gluten.

Amounts are for ``servings`` people (4 adults). The planner scales them to the household.
Each ingredient has a food group, which the kostråd check uses.

The household can add its own recipes through the API (stored with the profile data).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from . import oven
from .desserts import DESSERTS_DATA
from .gluten import GlutenStatus, classify
from .guides import GUIDES, LEFTOVERS, LEFTOVERS_DEFAULT
from .known import KNOWN_DATA
from .more_dinners import MORE_DINNERS
from .variants import ALREADY_EASY, EASY, EASY_DATA, VARIANTS_DATA
from .variants.shortcuts import swaps_for
from .vegan_dinners import VEGAN_DINNERS
from .world import COUNTRIES, WORLD_DATA, _ingredient

FoodGroup = Literal[
    "grønt", "frugt", "fuldkorn", "stivelse", "fisk", "bælgfrugter", "fjerkræ", "rødt kød",
    "mejeri", "æg", "fedt", "smag",
]  # fmt: skip
Protein = Literal["fisk", "bælgfrugter", "fjerkræ", "rødt kød", "æg og mejeri"]
Unit = Literal["g", "ml", "stk"]


CUISINES = {
    "asiatisk", "dansk", "fransk", "græsk", "indisk", "italiensk", "japansk", "kinesisk",
    "mellemøstlig", "mexicansk", "middelhav", "spansk", "thai", "ungarsk",
    *(c.cuisine for c in COUNTRIES),
}  # fmt: skip


_STAPLE = re.compile(
    r"(?:glutenfri )?(?:\w*bouillon(?:terninger?)?|bagepulver)|sukker|brun farin|flormelis"
    r"|vaniljesukker|natron|dijonsennep|ketchup|honning",
    re.IGNORECASE,
)


class Ingredient(BaseModel):
    name: str
    amount: float
    unit: Unit
    group: FoodGroup
    shop_as: str | None = Field(None, description="Søgeord i butikken, hvis det ikke er navnet.")
    pantry: bool = Field(False, description="Har de fleste hjemme (krydderier o.l.).")
    to_taste: bool = Field(False, description="Uden mængde i opskriften: efter smag.")

    @model_validator(mode="after")
    def _at_home(self) -> Ingredient:
        """A jar or a box that lasts for many dinners is not bought for each of them."""
        if _STAPLE.fullmatch(self.shop_name):
            self.pantry = True
        return self

    @property
    def shop_name(self) -> str:
        return self.shop_as or self.name


class OwnDraft(BaseModel):
    """A recipe as the household wrote it (see ``own_recipes.py``). Kept, so it can be edited."""

    name: str = Field(min_length=2, max_length=100, pattern=r"\S")
    kind: Literal["aftensmad", "dessert"] = "aftensmad"
    minutes: int = Field(30, ge=1, le=1440)
    servings: int = Field(4, ge=1, le=50)
    ingredients: str = Field(max_length=6000, description="En ingrediens pr. linje.")
    steps: str = Field("", max_length=12000, description="Et trin pr. linje.")


class RecipeSource(BaseModel):
    """The page a recipe comes from."""

    name: str = Field(max_length=60)
    url: str = Field(max_length=300, pattern=r"^https://[^\s\"'<>]+$")
    changes: str = Field("", max_length=600, description="Det, vi har byttet eller skønnet.")


class ReadyMeal(BaseModel):
    """A ready meal from one store that is a dinner by itself, see ``ready.py``."""

    store: str = Field(max_length=20)
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=100)
    brand: str | None = None
    size: str | None = None
    price: str
    offer_text: str | None = None
    protein: Protein
    needs: str | None = Field(
        None, max_length=40, description="Ris, pasta eller kartofler, som retten er uden."
    )


class Recipe(BaseModel):
    id: str
    name: str
    minutes: int
    oven_minutes: int = Field(0, description="Tid i ovnen, oven i arbejdstiden. 0: står ikke.")
    servings: int = 4
    protein: Protein
    tags: list[str] = Field(default_factory=list)
    leftovers_ok: bool = Field(False, description="Rester egner sig til madpakken dagen efter.")
    ingredients: list[Ingredient]
    steps: list[str] = Field(default_factory=list)
    guides: list[str] = Field(
        default_factory=list,
        description="Udvidet vejledning til hvert trin, i samme rækkefølge. Vises når et trin åbnes.",
    )
    leftovers_guide: str | None = Field(
        None, description="Sådan gemmes og varmes resterne, når der laves dobbelt."
    )
    kind: Literal["aftensmad", "madpakke", "dessert", "tilbehør"] = "aftensmad"
    own: OwnDraft | None = Field(None, description="Husstandens egen opskrift, som den er skrevet.")
    cuisine: str | None = Field(
        None, description="Madområde, fx mexicansk. Uden: det første madområde i tags."
    )
    dish: str | None = Field(None, description="Type, fx gryderet eller wok.")
    base: str | None = Field(None, description="Det mættende til, fx ris eller kartofler.")

    about: str | None = Field(None, description="Hvad retten er, med få ord.")
    country: str | None = Field(None, description="Landekode, for retter fra samlingen.")
    normally_gluten: bool = Field(
        False, description="Retten laves normalt med gluten, men denne udgave er uden."
    )
    source: RecipeSource | None = Field(None, description="Siden, opskriften kommer fra.")
    variant: str | None = Field(
        None, description="Hvilken af rettens opskrifter det er. Tom: appens egen."
    )
    easy: str | None = Field(None, description="Nem udgave: det, der købes færdigt eller skåret.")
    ready: ReadyMeal | None = Field(None, description="Retten er en færdigret fra butikken.")

    @property
    def world(self) -> bool:
        """From the big collection: only planned when the household asks for it."""
        return self.country is not None

    @property
    def kitchen(self) -> str | None:
        return self.cuisine or next((t.lower() for t in self.tags if t.lower() in CUISINES), None)

    @property
    def vegetarian(self) -> bool:
        return self.protein in ("bælgfrugter", "æg og mejeri")


@lru_cache(maxsize=4096)
def _with_gluten(shop_name: str) -> bool:
    return classify(shop_name).status == GlutenStatus.CONTAINS


def is_gluten_free(recipe: Recipe) -> bool:
    return not any(_with_gluten(i.shop_name) for i in recipe.ingredients)


def _i(name: str, amount: float, unit: Unit, group: FoodGroup, shop_as: str | None = None,
       pantry: bool = False, to_taste: bool = False) -> Ingredient:  # fmt: skip
    return Ingredient(
        name=name, amount=amount, unit=unit, group=group, shop_as=shop_as, pantry=pantry,
        to_taste=to_taste,
    )  # fmt: skip


SPICE = "smag"

DINNERS: list[Recipe] = [
    Recipe(
        id="ovnlaks-kartofler-broccoli",
        name="Ovnbagt laks med kartofler, broccoli og citron",
        minutes=35,
        protein="fisk",
        tags=["fisk", "børnevenlig", "nem"],
        leftovers_ok=True,
        ingredients=[
            _i("laksefilet", 500, "g", "fisk"),
            _i("kartofler", 1000, "g", "stivelse"),
            _i("broccoli", 2, "stk", "grønt"),
            _i("gulerødder", 400, "g", "grønt"),
            _i("citron", 1, "stk", "frugt"),
            _i("dild", 1, "stk", "smag", shop_as="dild"),
            _i("olivenolie", 30, "ml", "fedt", pantry=True),
        ],
        steps=[
            "Tænd ovnen på 200 °C. Skær kartofler i både og bag dem 15 min med olie og salt.",
            "Læg laks og broccoli i fadet, pres citron over og bag 15 min mere.",
            "Drys med dild. Server med rå gulerodsstave.",
        ],
    ),
    Recipe(
        id="torsk-tomat-oliven-ris",
        name="Torsk i fad med tomat, oliven og brune ris",
        minutes=40,
        protein="fisk",
        tags=["fisk", "middelhav"],
        ingredients=[
            _i("torskefilet", 600, "g", "fisk"),
            _i("brune ris", 300, "g", "fuldkorn"),
            _i("hakkede tomater", 800, "g", "grønt", shop_as="hakkede tomater"),
            _i("løg", 2, "stk", "grønt"),
            _i("hvidløg", 2, "stk", "smag", shop_as="hvidløg"),
            _i("squash", 1, "stk", "grønt"),
            _i("sorte oliven", 100, "g", "fedt", shop_as="sorte oliven"),
            _i("spinat", 150, "g", "grønt", shop_as="babyspinat"),
        ],
        steps=[
            "Kog risene. Svits løg, hvidløg og squash, tilsæt tomater og oliven.",
            "Hæld i et fad, læg torsken ovenpå og bag 20 min ved 200 °C.",
            "Vend spinat i lige før servering.",
        ],
    ),
    Recipe(
        id="rejewok-risnudler",
        name="Rejewok med risnudler og masser af grønt",
        minutes=20,
        protein="fisk",
        tags=["fisk", "asiatisk", "hurtig"],
        ingredients=[
            _i("rejer", 400, "g", "fisk", shop_as="rejer"),
            _i("risnudler", 250, "g", "stivelse"),
            _i("peberfrugt", 2, "stk", "grønt"),
            _i("sugarsnaps", 200, "g", "grønt", shop_as="sukkerærter"),
            _i("gulerødder", 300, "g", "grønt"),
            _i("forårsløg", 1, "stk", "grønt", shop_as="forårsløg"),
            _i("tamari (glutenfri soja)", 60, "ml", "smag", shop_as="tamari glutenfri"),
            _i("ingefær", 30, "g", "smag", shop_as="ingefær"),
            _i("lime", 1, "stk", "frugt"),
        ],
        steps=[
            "Læg risnudlerne i blød. Skær grøntsagerne i strimler.",
            "Wok grøntsager og ingefær 3-4 min, tilsæt rejer, nudler og tamari.",
            "Server med limebåde.",
        ],
    ),
    Recipe(
        id="fisketacos-majstortilla",
        name="Fisketacos med sej i majstortillas og kålsalat",
        minutes=30,
        protein="fisk",
        tags=["fisk", "mexicansk", "børnevenlig"],
        ingredients=[
            _i("sejfilet", 500, "g", "fisk"),
            _i("majstortillas", 12, "stk", "stivelse", shop_as="majstortillas glutenfri"),
            _i("spidskål", 1, "stk", "grønt"),
            _i("avocado", 2, "stk", "fedt"),
            _i("tomater", 4, "stk", "grønt"),
            _i("lime", 2, "stk", "frugt"),
            _i("creme fraiche 9%", 200, "ml", "mejeri", shop_as="creme fraiche 9%"),
            _i("røget paprika", 5, "g", SPICE, pantry=True),
        ],
        steps=[
            "Krydr fisken med paprika og salt og steg den på panden.",
            "Snit kålen fint og vend med lime. Mos avocadoen.",
            "Varm tortillas og fyld dem selv ved bordet.",
        ],
    ),
    Recipe(
        id="sej-rodfrugter",
        name="Ovnbagt sej med rodfrugter og persillesovs uden mel",
        minutes=45,
        protein="fisk",
        tags=["fisk", "dansk"],
        ingredients=[
            _i("sejfilet", 600, "g", "fisk"),
            _i("kartofler", 800, "g", "stivelse"),
            _i("pastinak", 300, "g", "grønt"),
            _i("rødbeder", 400, "g", "grønt"),
            _i("persille", 1, "stk", "smag", shop_as="persille"),
            _i("creme fraiche 9%", 200, "ml", "mejeri", shop_as="creme fraiche 9%"),
            _i("citron", 1, "stk", "frugt"),
        ],
        steps=[
            "Bag rodfrugter og kartofler i ovnen 30 min ved 200 °C.",
            "Læg fisken på de sidste 15 min.",
            "Rør creme fraiche med hakket persille og citron til en kold sovs.",
        ],
    ),
    Recipe(
        id="chili-sin-carne",
        name="Chili sin carne med bønner og ris",
        minutes=35,
        protein="bælgfrugter",
        tags=["vegetar", "mexicansk", "billig"],
        leftovers_ok=True,
        ingredients=[
            _i("kidneybønner", 480, "g", "bælgfrugter", shop_as="kidneybønner"),
            _i("sorte bønner", 480, "g", "bælgfrugter", shop_as="sorte bønner"),
            _i("hakkede tomater", 800, "g", "grønt", shop_as="hakkede tomater"),
            _i("løg", 2, "stk", "grønt"),
            _i("peberfrugt", 2, "stk", "grønt"),
            _i("majs", 300, "g", "grønt", shop_as="majs"),
            _i("ris", 300, "g", "stivelse", shop_as="ris"),
            _i("spidskommen", 5, "g", SPICE, pantry=True),
            _i("chili", 1, "stk", SPICE, shop_as="chili"),
            _i("yoghurt naturel", 200, "ml", "mejeri"),
        ],
        steps=[
            "Svits løg, peberfrugt, chili og spidskommen.",
            "Tilsæt tomater, bønner og majs og lad det simre 20 min. Kog risene imens.",
            "Server med en klat yoghurt.",
        ],
    ),
    Recipe(
        id="dal-roede-linser",
        name="Dal med røde linser, kokosmælk og ris",
        minutes=30,
        protein="bælgfrugter",
        tags=["vegetar", "indisk", "billig"],
        leftovers_ok=True,
        ingredients=[
            _i("røde linser", 300, "g", "bælgfrugter"),
            _i("kokosmælk", 400, "ml", "fedt"),
            _i("hakkede tomater", 400, "g", "grønt", shop_as="hakkede tomater"),
            _i("løg", 1, "stk", "grønt"),
            _i("gulerødder", 300, "g", "grønt"),
            _i("spinat", 150, "g", "grønt", shop_as="babyspinat"),
            _i("ingefær", 30, "g", "smag", shop_as="ingefær"),
            _i("ris", 300, "g", "stivelse", shop_as="basmati ris"),
            _i("gurkemeje", 5, "g", SPICE, pantry=True),
            _i("spidskommen", 5, "g", SPICE, pantry=True),
        ],
        steps=[
            "Svits løg, ingefær og krydderier. Tilsæt linser, revne gulerødder, tomat og kokosmælk.",
            "Kog 20 min til linserne er møre. Vend spinat i.",
            "Server med ris.",
        ],
    ),
    Recipe(
        id="kikaertecurry-spinat",
        name="Kikærtecurry med spinat og brune ris",
        minutes=30,
        protein="bælgfrugter",
        tags=["vegetar", "indisk"],
        ingredients=[
            _i("kikærter", 480, "g", "bælgfrugter", shop_as="kikærter"),
            _i("kokosmælk", 400, "ml", "fedt"),
            _i("spinat", 200, "g", "grønt", shop_as="babyspinat"),
            _i("blomkål", 1, "stk", "grønt"),
            _i("løg", 1, "stk", "grønt"),
            _i("brune ris", 300, "g", "fuldkorn"),
            _i("garam masala", 5, "g", SPICE, pantry=True),
        ],
        steps=[
            "Svits løg og krydderi, tilsæt blomkål, kikærter og kokosmælk og kog 15 min.",
            "Vend spinat i og server med brune ris.",
        ],
    ),
    Recipe(
        id="tortilla-espanola",
        name="Spansk kartoffelomelet med stor salat",
        minutes=35,
        protein="æg og mejeri",
        tags=["vegetar", "spansk", "billig"],
        leftovers_ok=True,
        ingredients=[
            _i("æg", 8, "stk", "æg", shop_as="æg"),
            _i("kartofler", 700, "g", "stivelse"),
            _i("løg", 2, "stk", "grønt"),
            _i("peberfrugt", 1, "stk", "grønt"),
            _i("salat", 1, "stk", "grønt", shop_as="hjertesalat"),
            _i("agurk", 1, "stk", "grønt"),
            _i("tomater", 4, "stk", "grønt"),
            _i("olivenolie", 40, "ml", "fedt", pantry=True),
        ],
        steps=[
            "Steg tynde kartoffelskiver og løg møre i olie.",
            "Hæld sammenpiskede æg over og bag ved lav varme. Vend og steg færdig.",
            "Server med salat. Kold omelet er god i madpakken.",
        ],
    ),
    Recipe(
        id="shakshuka",
        name="Shakshuka med kikærter og glutenfrit brød",
        minutes=25,
        protein="æg og mejeri",
        tags=["vegetar", "hurtig"],
        ingredients=[
            _i("æg", 8, "stk", "æg", shop_as="æg"),
            _i("hakkede tomater", 800, "g", "grønt", shop_as="hakkede tomater"),
            _i("kikærter", 240, "g", "bælgfrugter", shop_as="kikærter"),
            _i("peberfrugt", 2, "stk", "grønt"),
            _i("løg", 1, "stk", "grønt"),
            _i("feta", 150, "g", "mejeri"),
            _i("glutenfrit brød", 300, "g", "stivelse", shop_as="glutenfrit brød"),
            _i("spidskommen", 5, "g", SPICE, pantry=True),
        ],
        steps=[
            "Svits løg og peberfrugt, tilsæt tomater, kikærter og spidskommen.",
            "Lav huller og slå æggene ud i sovsen. Læg låg på i 8 min.",
            "Smuldr feta over. Rist det glutenfri brød for sig (egen brødrister eller pose).",
        ],
    ),
    Recipe(
        id="groentsagslasagne-linser",
        name="Grøntsagslasagne med linser og glutenfri plader",
        minutes=60,
        protein="bælgfrugter",
        tags=["vegetar", "børnevenlig", "weekend"],
        leftovers_ok=True,
        ingredients=[
            _i("glutenfri lasagneplader", 250, "g", "stivelse", shop_as="glutenfri lasagneplader"),
            _i("røde linser", 200, "g", "bælgfrugter"),
            _i("hakkede tomater", 800, "g", "grønt", shop_as="hakkede tomater"),
            _i("squash", 1, "stk", "grønt"),
            _i("gulerødder", 300, "g", "grønt"),
            _i("løg", 1, "stk", "grønt"),
            _i("hytteost", 400, "g", "mejeri"),
            _i("revet mozzarella", 150, "g", "mejeri", shop_as="mozzarella"),
        ],
        steps=[
            "Lav en sovs af løg, revne grøntsager, linser og tomater. Kog 15 min.",
            "Læg lag af sovs, plader og hytteost i et fad. Slut med mozzarella.",
            "Bag 40 min ved 200 °C.",
        ],
    ),
    Recipe(
        id="kyllingelaar-soede-kartofler",
        name="Kyllingelår i ovn med søde kartofler og grøn salat",
        minutes=50,
        protein="fjerkræ",
        tags=["kylling", "børnevenlig", "nem"],
        ingredients=[
            _i("kyllingeoverlår", 800, "g", "fjerkræ", shop_as="kyllingeoverlår"),
            _i("søde kartofler", 800, "g", "stivelse"),
            _i("rødløg", 2, "stk", "grønt"),
            _i("salat", 1, "stk", "grønt", shop_as="hjertesalat"),
            _i("agurk", 1, "stk", "grønt"),
            _i("æbler", 2, "stk", "frugt", shop_as="æbler"),
            _i("paprika", 5, "g", SPICE, pantry=True),
        ],
        steps=[
            "Læg kylling, søde kartofler og rødløg i et fad med olie, paprika og salt.",
            "Bag 40 min ved 200 °C.",
            "Server med salat med agurk og æble.",
        ],
    ),
    Recipe(
        id="kylling-karry-ris",
        name="Kylling i karry med ris og grønt",
        minutes=35,
        protein="fjerkræ",
        tags=["kylling", "dansk", "børnevenlig"],
        leftovers_ok=True,
        ingredients=[
            _i("kyllingebryst", 600, "g", "fjerkræ"),
            _i("ris", 300, "g", "stivelse", shop_as="ris"),
            _i("porrer", 2, "stk", "grønt"),
            _i("æble", 1, "stk", "frugt", shop_as="æbler"),
            _i("madlavningsfløde 9%", 250, "ml", "mejeri", shop_as="madlavningsfløde 9%"),
            _i("karry (ren krydderiblanding)", 10, "g", SPICE, shop_as="karry", pantry=True),
            _i("ærter", 300, "g", "grønt", shop_as="ærter"),
        ],
        steps=[
            "Steg kyllingen og tag den af panden. Svits porrer, æble og karry.",
            "Tilsæt fløde og kylling og kog 10 min. Jævn ikke med mel: lad sovsen koge ind.",
            "Server med ris og ærter. Tjek at karryen ikke har hvedemel.",
        ],
    ),
    Recipe(
        id="kyllingewok-ris",
        name="Kyllingewok med cashewnødder og ris",
        minutes=25,
        protein="fjerkræ",
        tags=["kylling", "asiatisk", "hurtig"],
        ingredients=[
            _i("kyllingebryst", 500, "g", "fjerkræ"),
            _i("ris", 300, "g", "stivelse", shop_as="jasmin ris"),
            _i("broccoli", 1, "stk", "grønt"),
            _i("peberfrugt", 2, "stk", "grønt"),
            _i("gulerødder", 300, "g", "grønt"),
            _i("cashewnødder", 75, "g", "fedt", shop_as="cashewnødder"),
            _i("tamari (glutenfri soja)", 60, "ml", "smag", shop_as="tamari glutenfri"),
            _i("ingefær", 30, "g", "smag", shop_as="ingefær"),
        ],
        steps=[
            "Kog risene. Wok kyllingen i strimler, tag den op.",
            "Wok grøntsager og ingefær, kom kyllingen tilbage med tamari og nødder.",
        ],
    ),
    Recipe(
        id="kyllingesuppe-ris",
        name="Kyllingesuppe med ris og grøntsager",
        minutes=40,
        protein="fjerkræ",
        tags=["kylling", "suppe", "billig"],
        leftovers_ok=True,
        ingredients=[
            _i("kyllingebryst", 400, "g", "fjerkræ"),
            _i("ris", 150, "g", "stivelse", shop_as="ris"),
            _i("gulerødder", 400, "g", "grønt"),
            _i("porrer", 1, "stk", "grønt"),
            _i("bladselleri", 1, "stk", "grønt"),
            _i("glutenfri bouillon", 1, "stk", SPICE, shop_as="glutenfri bouillon"),
            _i("persille", 1, "stk", "smag", shop_as="persille"),
        ],
        steps=[
            "Kog grøntsager og kylling i 1,5 l vand med bouillon i 20 min.",
            "Tag kyllingen op, riv den og kom den tilbage med risene. Kog 15 min.",
            "Drys med persille, og smag til med salt og peber.",
        ],
    ),
    Recipe(
        id="pasta-koedsovs",
        name="Glutenfri pasta med kødsovs og grønt",
        minutes=35,
        protein="rødt kød",
        tags=["oksekød", "børnevenlig", "klassiker"],
        leftovers_ok=True,
        ingredients=[
            _i("hakket oksekød 8-12%", 400, "g", "rødt kød", shop_as="hakket oksekød 8-12%"),
            _i("glutenfri pasta", 400, "g", "stivelse", shop_as="glutenfri pasta"),
            _i("hakkede tomater", 800, "g", "grønt", shop_as="hakkede tomater"),
            _i("gulerødder", 300, "g", "grønt"),
            _i("squash", 1, "stk", "grønt"),
            _i("løg", 1, "stk", "grønt"),
            _i("røde linser", 100, "g", "bælgfrugter"),
            _i("parmesan", 50, "g", "mejeri"),
        ],
        steps=[
            "Brun kødet med løg. Tilsæt revne grøntsager, linser og tomater og simr 20 min.",
            "Kog den glutenfri pasta i en ren gryde (kog ikke almindelig pasta i samme vand).",
            "Server med parmesan.",
        ],
    ),
    Recipe(
        id="hakkeboef-bloede-loeg",
        name="Hakkebøf med bløde løg, kartofler og ærter",
        minutes=35,
        protein="rødt kød",
        tags=["oksekød", "dansk", "klassiker"],
        ingredients=[
            _i("hakket oksekød 8-12%", 500, "g", "rødt kød", shop_as="hakket oksekød 8-12%"),
            _i("kartofler", 1000, "g", "stivelse"),
            _i("løg", 3, "stk", "grønt"),
            _i("ærter", 400, "g", "grønt", shop_as="ærter"),
            _i("gulerødder", 300, "g", "grønt"),
            _i("smør", 25, "g", "fedt", pantry=True),
        ],
        steps=[
            "Form bøffer og steg dem. Steg løgene bløde på panden bagefter.",
            "Kog kartofler, ærter og gulerødder.",
            "Sovs: kog stegeskyen op med vand og lidt fløde. Jævn med maizena, ikke hvedemel.",
        ],
    ),
    Recipe(
        id="tacos-okse-boenner",
        name="Tacos med oksekød og bønner i majstortillas",
        minutes=30,
        protein="rødt kød",
        tags=["oksekød", "mexicansk", "fredag", "børnevenlig"],
        ingredients=[
            _i("hakket oksekød 8-12%", 300, "g", "rødt kød", shop_as="hakket oksekød 8-12%"),
            _i("sorte bønner", 480, "g", "bælgfrugter", shop_as="sorte bønner"),
            _i("majstortillas", 12, "stk", "stivelse", shop_as="majstortillas glutenfri"),
            _i("tomater", 4, "stk", "grønt"),
            _i("salat", 1, "stk", "grønt", shop_as="icebergsalat"),
            _i("majs", 300, "g", "grønt", shop_as="majs"),
            _i("avocado", 2, "stk", "fedt"),
            _i("revet ost", 150, "g", "mejeri", shop_as="mozzarella"),
            _i("spidskommen", 5, "g", SPICE, pantry=True),
            _i("paprika", 5, "g", SPICE, pantry=True),
        ],
        steps=[
            "Brun kødet med spidskommen og paprika, vend bønnerne i.",
            "Krydr selv med spidskommen og paprika i stedet for færdig tacokrydderi.",
            "Server med grønt, avocado og ost i varme majstortillas.",
        ],
    ),
    Recipe(
        id="moerbrad-ovngroent",
        name="Svinemørbrad med ovnkartofler og ovngrønt",
        minutes=45,
        protein="rødt kød",
        tags=["svinekød", "weekend"],
        ingredients=[
            _i("svinemørbrad", 600, "g", "rødt kød"),
            _i("kartofler", 1000, "g", "stivelse"),
            _i("rødløg", 2, "stk", "grønt"),
            _i("peberfrugt", 2, "stk", "grønt"),
            _i("squash", 1, "stk", "grønt"),
            _i("broccoli", 1, "stk", "grønt"),
            _i("rosmarin", 1, "stk", "smag", shop_as="rosmarin"),
        ],
        steps=[
            "Bag kartofler og grøntsager i ovnen ved 200 °C i 35 min.",
            "Brun mørbraden og læg den i ovnen de sidste 15-20 min (65 °C i midten).",
        ],
    ),
    Recipe(
        id="risotto-svampe-aerter",
        name="Risotto med svampe, ærter og parmesan",
        minutes=35,
        protein="æg og mejeri",
        tags=["vegetar", "italiensk"],
        ingredients=[
            _i("risottoris", 300, "g", "stivelse", shop_as="risottoris"),
            _i("champignon", 400, "g", "grønt"),
            _i("ærter", 300, "g", "grønt", shop_as="ærter"),
            _i("løg", 1, "stk", "grønt"),
            _i("parmesan", 80, "g", "mejeri"),
            _i("glutenfri bouillon", 1, "stk", SPICE, shop_as="glutenfri bouillon"),
            _i("bønner, hvide", 240, "g", "bælgfrugter", shop_as="hvide bønner"),
            _i("smør", 25, "g", "fedt", pantry=True),
        ],
        steps=[
            "Svits løg og ris, tilsæt bouillon lidt ad gangen under omrøring i 20 min.",
            "Steg svampene for sig. Vend svampe, ærter, bønner og parmesan i til sidst.",
        ],
    ),
    Recipe(
        id="bagt-kartoffel-hytteost",
        name="Bagte kartofler med hytteost, bønner og råkost",
        minutes=60,
        protein="bælgfrugter",
        tags=["vegetar", "billig", "nem"],
        ingredients=[
            _i("bagekartofler", 1200, "g", "stivelse", shop_as="bagekartofler"),
            _i("hytteost", 400, "g", "mejeri"),
            _i("kidneybønner", 480, "g", "bælgfrugter", shop_as="kidneybønner"),
            _i("gulerødder", 400, "g", "grønt"),
            _i("spidskål", 1, "stk", "grønt"),
            _i("æbler", 2, "stk", "frugt", shop_as="æbler"),
            _i("purløg", 1, "stk", "smag", shop_as="purløg"),
        ],
        steps=[
            "Bag kartoflerne ved 200 °C i 50-60 min.",
            "Lav råkost af revne gulerødder, kål og æble.",
            "Fyld kartoflerne med hytteost, bønner og purløg.",
        ],
    ),
    Recipe(
        id="frikadeller-kartoffelmel",
        name="Frikadeller (med kartoffelmel) med kartofler og rødkålssalat",
        minutes=45,
        protein="rødt kød",
        tags=["svinekød", "dansk", "klassiker"],
        leftovers_ok=True,
        ingredients=[
            _i("hakket svinekød 8-12%", 500, "g", "rødt kød", shop_as="hakket svinekød 8-12%"),
            _i("kartoffelmel", 30, "g", "stivelse", pantry=True),
            _i("æg", 1, "stk", "æg", shop_as="æg"),
            _i("løg", 1, "stk", "grønt"),
            _i("mælk", 100, "ml", "mejeri", shop_as="letmælk"),
            _i("kartofler", 1000, "g", "stivelse"),
            _i("rødkål", 1, "stk", "grønt", shop_as="rødkål"),
            _i("appelsiner", 2, "stk", "frugt", shop_as="appelsiner"),
        ],
        steps=[
            "Rør farsen med revet løg, æg, mælk og kartoffelmel (i stedet for hvedemel og rasp).",
            "Steg frikadellerne. Kog kartoflerne.",
            "Lav salat af fintsnittet rødkål og appelsin. Kolde frikadeller er gode i madpakken.",
        ],
    ),
]

MADPAKKER: list[Recipe] = [
    Recipe(
        id="mp-aeg-agurk",
        name="Glutenfrit rugbrød med æg og agurk, gulerod og æble",
        minutes=5,
        servings=1,
        protein="æg og mejeri",
        kind="madpakke",
        ingredients=[
            _i("glutenfrit rugbrød", 100, "g", "fuldkorn", shop_as="glutenfrit rugbrød"),
            _i("æg", 1, "stk", "æg", shop_as="æg"),
            _i("agurk", 0.25, "stk", "grønt"),
            _i("gulerødder", 100, "g", "grønt"),
            _i("æble", 1, "stk", "frugt", shop_as="æbler"),
        ],
    ),
    Recipe(
        id="mp-hummus-peberfrugt",
        name="Glutenfrit rugbrød med hummus og peberfrugt, pære",
        minutes=5,
        servings=1,
        protein="bælgfrugter",
        kind="madpakke",
        ingredients=[
            _i("glutenfrit rugbrød", 100, "g", "fuldkorn", shop_as="glutenfrit rugbrød"),
            _i("hummus", 50, "g", "bælgfrugter"),
            _i("peberfrugt", 0.5, "stk", "grønt"),
            _i("pære", 1, "stk", "frugt", shop_as="pærer"),
        ],
    ),
    Recipe(
        id="mp-ost-tomat",
        name="Glutenfrit rugbrød med ost og tomat, gulerod og banan",
        minutes=5,
        servings=1,
        protein="æg og mejeri",
        kind="madpakke",
        ingredients=[
            _i("glutenfrit rugbrød", 100, "g", "fuldkorn", shop_as="glutenfrit rugbrød"),
            _i("skiveost 17+", 30, "g", "mejeri", shop_as="ost 17% skiver"),
            _i("tomater", 1, "stk", "grønt"),
            _i("gulerødder", 100, "g", "grønt"),
            _i("banan", 1, "stk", "frugt", shop_as="bananer"),
        ],
    ),
    Recipe(
        id="mp-quinoasalat",
        name="Quinoasalat med kikærter, feta og grønt",
        minutes=10,
        servings=1,
        protein="bælgfrugter",
        kind="madpakke",
        ingredients=[
            _i("quinoa", 60, "g", "fuldkorn"),
            _i("kikærter", 80, "g", "bælgfrugter", shop_as="kikærter"),
            _i("feta", 30, "g", "mejeri"),
            _i("agurk", 0.25, "stk", "grønt"),
            _i("cherrytomater", 80, "g", "grønt"),
            _i("æble", 1, "stk", "frugt", shop_as="æbler"),
        ],
    ),
    Recipe(
        id="mp-makrel",
        name="Glutenfrit rugbrød med makrel i tomat, radiser og klementin",
        minutes=5,
        servings=1,
        protein="fisk",
        kind="madpakke",
        ingredients=[
            _i("glutenfrit rugbrød", 100, "g", "fuldkorn", shop_as="glutenfrit rugbrød"),
            _i("makrel i tomat", 50, "g", "fisk", shop_as="makrel i tomat"),
            _i("radiser", 50, "g", "grønt"),
            _i("klementin", 2, "stk", "frugt", shop_as="klementiner"),
        ],
    ),
]


for _recipe in DINNERS:
    _recipe.guides = GUIDES.get(_recipe.id, [])
    _recipe.leftovers_guide = LEFTOVERS.get(_recipe.id, LEFTOVERS_DEFAULT)


# What makes two dinners feel alike, so the planner can spread them: (cuisine, dish, base).
_KINDS: dict[str, tuple[str | None, str, str]] = {
    "ovnlaks-kartofler-broccoli": ("dansk", "ovnret", "kartofler"),
    "torsk-tomat-oliven-ris": ("middelhav", "ovnret", "ris"),
    "rejewok-risnudler": ("asiatisk", "wok", "nudler"),
    "fisketacos-majstortilla": ("mexicansk", "tacos", "tortilla"),
    "sej-rodfrugter": ("dansk", "ovnret", "kartofler"),
    "chili-sin-carne": ("mexicansk", "gryderet", "ris"),
    "dal-roede-linser": ("indisk", "gryderet", "ris"),
    "kikaertecurry-spinat": ("indisk", "gryderet", "ris"),
    "tortilla-espanola": ("spansk", "æggeret", "kartofler"),
    "shakshuka": ("mellemøstlig", "æggeret", "brød"),
    "groentsagslasagne-linser": ("italiensk", "ovnret", "pasta"),
    "kyllingelaar-soede-kartofler": (None, "ovnret", "kartofler"),
    "kylling-karry-ris": ("indisk", "gryderet", "ris"),  # a curry, also when it is a Danish one
    "kyllingewok-ris": ("asiatisk", "wok", "ris"),
    "kyllingesuppe-ris": (None, "suppe", "ris"),
    "pasta-koedsovs": ("italiensk", "pastaret", "pasta"),
    "hakkeboef-bloede-loeg": ("dansk", "panderet", "kartofler"),
    "tacos-okse-boenner": ("mexicansk", "tacos", "tortilla"),
    "moerbrad-ovngroent": ("dansk", "ovnret", "kartofler"),
    "risotto-svampe-aerter": ("italiensk", "risotto", "ris"),
    "bagt-kartoffel-hytteost": (None, "ovnret", "kartofler"),
    "frikadeller-kartoffelmel": ("dansk", "panderet", "kartofler"),
}
for _r in DINNERS:
    _r.cuisine, _r.dish, _r.base = _KINDS[_r.id]


def _valdemarsro(url: str, changes: str) -> RecipeSource:
    return RecipeSource(name="Valdemarsro", url=url, changes=changes)


def _from_data(d: dict[str, Any]) -> Recipe:
    cuisine, dish, base = d["kind"]
    ingredients = _ingredients(d)
    return Recipe(
        id=d["id"], name=d["name"], minutes=d["minutes"], protein=d["protein"], tags=d["tags"],
        leftovers_ok=d.get("leftovers_ok", False), ingredients=ingredients,
        steps=[step for step, _ in d["steps"]], guides=[guide for _, guide in d["steps"]],
        leftovers_guide=LEFTOVERS_DEFAULT, cuisine=cuisine, dish=dish, base=base,
        source=_valdemarsro(*d["source"]) if "source" in d else None,
    )  # fmt: skip


def _ingredients(d: dict[str, Any]) -> list[Ingredient]:
    return [
        _i(name, amount, unit, group, shop_as=shop[0] if shop else None, pantry=shop == [None])
        for name, amount, unit, group, *shop in d["ingredients"]
    ]


def _dessert(d: dict[str, Any]) -> Recipe:
    return Recipe(
        id=d["id"], name=d["name"], minutes=d["minutes"], servings=d.get("servings", 4),
        protein="æg og mejeri", tags=d["tags"], ingredients=_ingredients(d), steps=d["steps"],
        kind="dessert",
    )  # fmt: skip


DESSERTS: list[Recipe] = [_dessert(d) for d in DESSERTS_DATA]
DINNERS += [_from_data(d) for d in [*MORE_DINNERS, *VEGAN_DINNERS]]


def _from_world(d: dict[str, Any]) -> Recipe:
    ingredients = [_i(*i) for i in d["ingredients"]]
    return Recipe(**{**d, "ingredients": ingredients}, leftovers_guide=LEFTOVERS_DEFAULT)


# The big collection for the recipes tab. Some of these hold gluten and can only be seen.
WORLD: list[Recipe] = [_from_world(d) for d in WORLD_DATA]


def _from_known(d: dict[str, Any]) -> Recipe:
    ingredients = [_i(*i) for i in d["ingredients"]]
    source = RecipeSource(**d["source"])
    recipe = Recipe(
        **{**d, "ingredients": ingredients, "source": source}, leftovers_guide=LEFTOVERS_DEFAULT
    )
    if not is_gluten_free(recipe):
        raise ValueError(f"{recipe.id} har gluten")
    return recipe


# Dinners from known sites that the app has no recipe of its own for. All gluten-free.
KNOWN: list[Recipe] = [_from_known(d) for d in KNOWN_DATA]
_BUILT_IN = {r.id: r for r in [*DINNERS, *MADPAKKER, *DESSERTS, *WORLD, *KNOWN]}


def _from_variant(dish: str, key: str, d: dict[str, Any]) -> Recipe:
    """The same dish by another recipe. Checked here, so one with gluten can never be served."""
    base = _BUILT_IN[dish]
    ingredients = [_i(*i) for i in d["ingredients"]]
    recipe = base.model_copy(update={
        **d, "ingredients": ingredients, "guides": [],
        "source": RecipeSource(**d["source"]) if d["source"] else None,
        "servings": 4, "variant": key,
    })  # fmt: skip
    if not is_gluten_free(recipe):
        raise ValueError(f"{dish}: {key} har gluten")
    return recipe


# {dish: {key: recipe}}, see ``choices.py`` for which one a household gets.
VARIANTS: dict[str, dict[str, Recipe]] = {
    dish: {key: _from_variant(dish, key, d) for key, d in found.items()}
    for dish, found in VARIANTS_DATA.items()
}
for _dish_id, _data in EASY_DATA.items():
    VARIANTS.setdefault(_dish_id, {})[EASY] = _from_variant(_dish_id, EASY, _data)


def _shortcut(recipe: Recipe) -> Recipe | None:
    """The same recipe with what is peeled or cut bought that way, or None when nothing fits."""
    swaps = {s.name: s for s in swaps_for({i.name: i.amount for i in recipe.ingredients},
                                         recipe.steps)}  # fmt: skip
    if not swaps:
        return None
    ingredients = []
    for i in recipe.ingredients:
        if s := swaps.get(i.name):
            name, _, unit, group, shop, pantry, _ = _ingredient(f"1 {s.ready}")
            amount = i.amount * (s.grams if i.unit == "stk" else 1)
            i = _i(name, amount, unit, group, shop, pantry)
        ingredients.append(i)
    bought = ", ".join(name for name in swaps)
    return recipe.model_copy(update={
        "ingredients": ingredients, "variant": EASY, "source": None, "guides": [],
        "easy": f"Samme opskrift, men købt skåret eller skrællet: {bought}.",
    })  # fmt: skip


# Every other dinner gets a shortcut where one fits, so "nem mad" helps there too.
for _r in [*DINNERS, *WORLD]:  # KNOWN keeps its source's own goods
    if _r.kind != "aftensmad" or _r.id in EASY_DATA or _r.id in ALREADY_EASY:
        continue
    if is_gluten_free(_r) and (_easy := _shortcut(_r)):
        VARIANTS.setdefault(_r.id, {})[EASY] = _easy


# From here on "minutes" is the work: the time in the oven is told for itself.
for _r in [*_BUILT_IN.values(), *(r for found in VARIANTS.values() for r in found.values())]:
    _r.minutes, _r.oven_minutes = oven.split(_r.minutes + _r.oven_minutes, _r.steps)


def with_variants(recipes: list[Recipe], extra: list[Recipe] | None) -> list[Recipe]:
    """``recipes`` where the variants in ``extra`` take the place of the app's own."""
    chosen = {r.id: r for r in extra or [] if r.variant}
    return [chosen.get(r.id, r) for r in recipes]


def not_variants(extra: list[Recipe] | None) -> list[Recipe]:
    return [r for r in extra or [] if not r.variant]


def base_recipe(recipe_id: str) -> Recipe | None:
    """The app's own recipe for a dish."""
    return _BUILT_IN.get(recipe_id)


def all_recipes(extra: list[Recipe] | None = None) -> list[Recipe]:
    return [*with_variants(list(_BUILT_IN.values()), extra), *not_variants(extra)]


def find(recipe_id: str, extra: list[Recipe] | None = None) -> Recipe | None:
    own = [r for r in extra or [] if r.id == recipe_id]
    chosen = next((r for r in own if r.variant), None)
    return chosen or _BUILT_IN.get(recipe_id) or next(iter(own), None) or _rye(recipe_id)


def _rye(recipe_id: str) -> Recipe | None:
    """Rye bread with pålæg is made from its id. Imported here, as ``rye`` needs this module."""
    from . import rye

    return rye.find(recipe_id)
