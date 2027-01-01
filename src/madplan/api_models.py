"""What the phone sends to the API, and what it gets back. The calls are in ``api.py``."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field, SecretStr

from . import (
    basket,
    drink_words,
    groceries,
    planner,
)
from .gluten import GlutenVerdict
from .profile import ApprovedProduct, Favourite, Need, Profile, StoreName

MAX_DAYS = 14  # the longest plan


class ProfileChange(BaseModel):
    before: Profile = Field(description="Profilen, som appen fik den.")
    after: Profile = Field(description="Den samme med brugerens ændringer.")


class StoreLoginRequest(BaseModel):
    email: str
    password: SecretStr = Field(description="Bruges kun til dette ene login. Gemmes aldrig.")


class PickupRequest(BaseModel):
    id: int


class PlanRequest(BaseModel):
    week_start: date | None = Field(None, description="Mandag i ugen. Standard: næste mandag.")
    madpakke: bool | None = Field(
        None, description="True: madpakker til de voksne. Standard: dem der har madpakke slået til."
    )
    seed: int | None = Field(None, description="Samme tal giver samme plan (til test).")
    keep: dict[int, str] = Field(
        default_factory=dict, description="Retter der skal blive: {dag (0 = mandag): opskrift-id}."
    )
    avoid: list[str] = Field(
        default_factory=list, description="Opskrift-id'er der helst ikke skal med (fx sidste plan)."
    )
    days: int | None = Field(
        None, ge=1, le=MAX_DAYS, description="Antal dage. Standard: profilens plan_days (7)."
    )
    leftover_dinners: int | None = Field(
        None, ge=0, le=7,
        description="Lav dobbelt så mange gange, så næste dag er rester. Standard: profilens.",
    )  # fmt: skip
    rye_dinners: int | None = Field(
        None, ge=0, le=MAX_DAYS,
        description="Så mange aftener med rugbrød og pålæg. Standard: profilens.",
    )  # fmt: skip
    ready_dinners: int | None = Field(
        None,
        ge=0,
        le=MAX_DAYS,
        description="Så mange aftener med en færdigret. Standard: profilens.",
    )
    easy: bool = Field(
        False, description="Nem mad: køb mere færdigt, hvor retten har en nem udgave."
    )
    store: StoreName | None = Field(
        None, description="Butikken, planen skal passe til. Standard: den foretrukne."
    )
    replaces: str | None = Field(
        None,
        description="Planen, telefonen viser for perioden, eller null for ingen. Er der kommet en "
        "anden imens, bliver den ikke overskrevet.",
    )


class StoreChoice(BaseModel):
    store: StoreName


class SentRequest(BaseModel):
    store: StoreName | None = Field(None, description="Butikken, de er på vej til for at betale.")
    later: bool = Field(False, description="Svaret på, om de har købt: ikke endnu.")


class CookingAnswer(BaseModel):
    """A dish as it is cooked: what each step uses, and the products that were bought."""

    steps: list[list[str]]
    store: str | None = None
    lines: list[basket.LineChoice] = Field(default_factory=list)


class EmptiedAnswer(BaseModel):
    plan: planner.WeekPlan
    goods: list[str] = Field(
        description="Daglivarerne, der blev fjernet: send dem for at fortryde."
    )


class CartBackRequest(BaseModel):
    goods: list[str] = Field(
        default_factory=list, max_length=groceries.MAX_ITEMS, description="Fra ``EmptiedAnswer``."
    )


class HouseholdNow(BaseModel):
    """Small marks that change when somebody in the household changes something."""

    plans: dict[date, str] = Field(
        description="{periodens første dag: mærke} for planerne, der stadig gælder, og den viste."
    )
    goods: str
    orders: str
    prices: str
    profile: str


class PurchaseRequest(BaseModel):
    store: str | None = Field(None, description="Butikken. Standard: den kurven blev fyldt i.")
    all_days: bool = Field(
        False, description="Også dagene, der er gået: de havde købt, men ikke sagt det."
    )


class PhoneRequest(BaseModel):
    endpoint: str = Field(max_length=1000)


class TicksRequest(BaseModel):
    changes: dict[Annotated[str, Field(min_length=1, max_length=300)], bool] = Field(
        max_length=500, description="Kun de linjer, der lige er ændret: {linje: krydset af}."
    )


class Ticks(BaseModel):
    items: list[str] = Field(description="Linjer, der er krydset af i husstanden.")
    goods: str = Field(description="Skifter, når nogen ændrer daglivarerne.")


class EmptyCartRequest(BaseModel):
    confirm: bool = Field(False, description="Skal være true. Alt i kurven bliver fjernet.")
    only_if_empty: bool = Field(
        False, description="Glem kun, at kurven er fyldt. Fjern intet, hvis der ligger varer."
    )


class ExtraRequest(BaseModel):
    recipe_id: str = Field(max_length=100)
    day: int = Field(ge=0, le=13, description="Dag i planen, 0 er den første.")
    portions: int | None = Field(None, ge=1, le=50, description="Standard: som aftensmaden.")


WAS = "Retten, telefonen viser den dag. Er den skiftet imens, ændres intet."


class PortionsRequest(BaseModel):
    portions: int = Field(ge=1, le=50, description="Hele portioner til den dag.")
    was: str | None = Field(None, description=WAS)


class IngredientRequest(BaseModel):
    recipe_id: str = Field(max_length=200)
    name: str = Field(max_length=200, description="Ingrediensen, som den hedder i retten.")
    on: bool = Field(description="true: køb den. false: den er hjemme, så køb den ikke.")


class CountRequest(BaseModel):
    line: str = Field(max_length=300, description="Linjen på indkøbslisten.")
    store: StoreName
    quantity: int = Field(ge=1, le=20)


class LeftoversRequest(BaseModel):
    on: bool = Field(description="true: lav dobbelt, så næste dag er rester. false: ny ret.")
    was: str | None = Field(None, description=WAS)


class SkipRequest(BaseModel):
    skipped: bool = Field(description="true: ingen aftensmad den dag. false: dagen er med igen.")
    was: str | None = Field(None, description=WAS)


class SkipAnswer(BaseModel):
    plan: planner.WeekPlan
    notes: list[str] = Field(description="Det andet, der ændrede sig, fx rester dagen efter.")


class ReadyChoice(BaseModel):
    store: StoreName
    id: str = Field(min_length=1, max_length=80)


class SwapRequest(BaseModel):
    recipe_id: str | None = Field(None, description="Ønsket ret. Tom: vi vælger en lignende.")
    rye: bool | None = Field(
        None, description="True: rugbrød med pålæg den dag. False: varm mad igen. Tom: som før."
    )
    ready: ReadyChoice | None = Field(None, description="Denne færdigret fra butikken i stedet.")
    was: str | None = Field(None, description=WAS)


class ChoiceRequest(BaseModel):
    key: str = Field(max_length=40, description="Opskriftens nøgle, fra ``options``.")
    plan_id: str | None = Field(None, description="Planen, der vises. Skifter også der.")


class ChoiceAnswer(BaseModel):
    recipe_choices: dict[str, str]
    plan: planner.WeekPlan | None = Field(None, description="Planen, når den er ændret.")


class CheckoutRequest(BaseModel):
    store: str | None = Field(None, description="Butik. Standard: den anbefalede.")
    confirm: bool = Field(False, description="Skal være true: lægger varer i jeres kurv.")
    include_checked: list[str] = Field(
        default_factory=list,
        description="Vare-id'er med status 'tjek', hvor I har tjekket etiketten. Varer, I har godkendt, er altid med.",
    )
    swaps: dict[str, str] = Field(default_factory=dict, description="{linje: alternativ vare-id}")
    remove: dict[Annotated[str, Field(max_length=80)], Annotated[int, Field(ge=1, le=999)]] = Field(
        default_factory=dict, max_length=300,
        description="Varer i kurven, der ikke er planens, og som I vil have ud: {vare-id: antal}.",
    )  # fmt: skip


class ChosenGood(BaseModel):
    store: StoreName
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    size: str | None = Field(None, max_length=200, description="Kan sige glutenfri.")
    brand: str | None = Field(None, max_length=200)
    category: str | None = Field(None, max_length=200, description="Butikkens afdeling.")


class GroceryRequest(BaseModel):
    plan_id: str | None = Field(None, description="Planen, appen viser.")
    name: str = Field(min_length=1, max_length=200, description='Fx "kaffe".')
    query: str | None = Field(
        None, min_length=1, max_length=60, description="Det, vi leder efter i de andre butikker."
    )
    quantity: int = Field(1, ge=1, le=groceries.MAX_QUANTITY, description="Pakker.")
    product: ChosenGood | None = Field(None, description="Den præcise vare i én butik.")
    with_gluten: bool = Field(False, description="Vi ved, at øllen har gluten, og vil have den.")
    drink: drink_words.Look | None = Field(None, description="Slags drikkevare. Kun til ikonet.")
    apart: bool = Field(
        False, description="Netop den vare: to varer med samme navn er to linjer på listen."
    )


class GroceryChange(BaseModel):
    plan_id: str | None = None
    quantity: int | None = Field(None, ge=1, le=groceries.MAX_QUANTITY)
    was: int | None = Field(
        None, ge=1, le=groceries.MAX_QUANTITY,
        description="Antallet, telefonen viste. Så tæller begge med, når to trykker plus.",
    )  # fmt: skip
    product: ChosenGood | None = None
    double_ok: bool | None = Field(None, description="Køb den, selv om madplanen også gør.")
    drink: drink_words.Look | None = Field(None, description="Slags drikkevare. Kun til ikonet.")


class RegularChange(BaseModel):
    weekly: bool | None = Field(None, description="Kommer på listen i hver ny madplan.")
    later: bool = Field(False, description="Ikke nu: mind om den igen om en uge.")


class FavouriteProduct(ChosenGood):
    brand: str | None = Field(None, max_length=100)
    size: str | None = Field(None, max_length=200)


class FavouriteRequest(BaseModel):
    """A favourite product, or what a good must always be."""

    good: str = Field(min_length=2, max_length=60, description='Det, den gælder for: "mælk".')
    product: FavouriteProduct | None = Field(None, description="Varen, I har valgt.")
    brand: str | None = Field(None, max_length=40, description="Uden vare: mærket.")
    needs: list[Need] = Field(default_factory=list, max_length=6, description="Uden vare: kravene.")
    only: bool = Field(False, description="Altid: køb hellere intet end noget andet.")
    heart: bool = Field(False, description="Kun netop den vare: øverst på listerne.")


class ProductPage(groceries.Found):
    declaration: str | None = Field(None, description="Butikkens varedeklaration.")


ProductId = Annotated[str, PathParam(pattern=r"^\d{1,12}$")]


class Approve(ApprovedProduct):
    declaration: str | None = Field(
        None, max_length=20000, description="Varedeklarationen, I så. Kun et aftryk gemmes."
    )


class GlutenRefusal(HTTPException):
    """The product may have gluten or an allergen. The app shows why, and they decide."""

    def __init__(self, refused: basket.Refused) -> None:
        super().__init__(422, f"{refused.name}: {refused.reason}")
        self.refused = refused


class PickRequest(BaseModel):
    """Another product for one line of the shopping, in one store."""

    plan_id: str | None = None
    line: str | None = Field(None, max_length=200, description="Linjen fra madplanen.")
    grocery: str | None = Field(None, max_length=40, description="Eller daglivarens id.")
    store: StoreName
    product: FavouriteProduct | None = Field(None, description="Tom: lad appen vælge igen.")
    remember: bool = Field(False, description="Også næste gang. Ellers kun i dette indkøb.")
    anyway: bool = Field(
        False, description="Køb den, selv om appen fraråder den. Kun i dette indkøb."
    )


class PlanLine(BaseModel):
    name: str
    line: str
    used_in: list[str]


class GroceryView(groceries.Grocery):
    gluten: GlutenVerdict | None = Field(None, description="Ud fra navnet. Tom: det er ikke mad.")
    in_plan: PlanLine | None = Field(None, description="Madplanen køber den også.")


MenuKey = Literal["drikkevarer", "dagligvarer", "faerdigretter", "soedtogsalt", "boern"]


class GroceriesAnswer(BaseModel):
    plan_id: str | None = Field(None, description="Planen, varerne hører til. Tom: den næste.")
    week_start: date | None = None
    items: list[GroceryView]
    regulars: list[groceries.Regular]
    cart_outdated: bool = Field(False, description="Ændret, siden kurven blev fyldt.")


class OrganicRequest(BaseModel):
    store: StoreName
    organic: bool = Field(description="Skift alt til øko. Nej: tilbage til almindelige varer.")


class PickAnswer(BaseModel):
    comparison: basket.Comparison | None = None
    favourite_products: list[Favourite]
    groceries: GroceriesAnswer


class RegisterOptionsRequest(BaseModel):
    name: str = Field(description='Navn på passkeyen, fx "Andreas\' iPhone".')
    invite: str | None = Field(
        None, description="Invitationskode, når telefonen ikke er logget ind."
    )
    setup: bool = Field(False, description="Første passkey, mens der endnu ingen er.")
    recovery: str | None = Field(None, description="Genoprettelseskoden, hvis I har mistet adgang.")


class RegisterRequest(BaseModel):
    challenge_id: str
    credential: dict[str, Any]
    name: str
    invite: str | None = None
    setup: bool = False
    recovery: str | None = None


class LoginRequest(BaseModel):
    challenge_id: str
    credential: dict[str, Any]


class SessionAnswer(BaseModel):
    session: str = Field(description="Send som 'Authorization: Bearer ...' fremover.")
    recovery_code: str | None = Field(
        None, description="Ny genoprettelseskode. Vises kun denne ene gang: skriv den ned."
    )


class LockedKey(BaseModel):
    passkey_id: str = Field(max_length=1400)
    locked_key: str = Field(max_length=200, description="Nøglen, låst af telefonens passkey.")


class VaultInfo(BaseModel):
    keys: dict[str, str]
    stores: list[str] = Field(description="Butikker med et (låst) login.")


class InviteRequest(BaseModel):
    new_household: bool = Field(
        False, description="Bruges ikke mere. En gammel app må ikke få et link til jer selv."
    )


class Me(BaseModel):
    main: bool = Field(description="Den husstand, der ejer serveren.")
    store_login: bool = Field(description="Butikslogin ligger på serveren (kun ejeren).")
    sealed_login: bool = Field(description="Kan logge ind på butikker, låst med passkey.")
    admin: bool = Field(description="Kan åbne administratorsiden. Tjekkes igen ved hvert kald.")
    recovery: bool = Field(description="Husstanden har en genoprettelseskode.")
    ai: bool = Field(description="Kan få forslag fra en AI (kun ejeren, som betaler).")
    consent: bool = Field(True, description="Har sagt ja til, at allergier og kost gemmes.")
    passkey_id: str | None = Field(None, description="Passkeyen, denne telefon er logget ind med.")
    guide: Literal["own", "done"] | None = Field(
        None, description="own: er kommet med i husstanden og mangler at fortælle om sig selv."
    )


class NeverBuy(BaseModel):
    word: str
    hits: list[str] = Field(description="Ingredienser i appens retter, som ordet udelader.")


class TasteWord(BaseModel):
    word: str
    dishes: int = Field(description="Så mange af appens retter rammer ordet.")
    examples: list[str] = Field(description="Navnet på nogle af dem.")


class TasteAnswer(BaseModel):
    likes: list[TasteWord]
    dislikes: list[TasteWord] = Field(description="Hele husstandens, uden at sige hvis.")
    hidden: list[str] = Field(description="Retter (id'er) med noget, nogen ikke kan lide.")


class NeverBuyAnswer(BaseModel):
    words: list[NeverBuy]
    known: list[str] = Field(description="Alle ingredienser i appens retter, til at vælge fra.")


class AiStatus(BaseModel):
    used_percent: int = Field(description="Hvor meget af månedens loft der er brugt.")


class WishRequest(BaseModel):
    wish: str = Field(min_length=3, max_length=300, pattern=r"\S", description="Et frit ønske.")


class InviteAnswer(BaseModel):
    code: str
    url: str
    expires: str


class GlutenCheckRequest(BaseModel):
    names: list[str]


class GlutenCheckAnswer(BaseModel):
    name: str
    verdict: GlutenVerdict


class Tonight(BaseModel):
    """Tonight's dinner, for Home Assistant. No names and nothing about health."""

    date: date
    dinner: str | None = None
    minutes: int | None = None
    leftover: bool = False
    text: str = Field(description="Kort tekst til en skærm eller en sensor.")
