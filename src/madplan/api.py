"""The HTTP API the phone app (iPhone and Android) and web page will use.

All answers are JSON. Open ``/docs`` for the interactive documentation FastAPI generates.
Send ``Authorization: Bearer <MADPLAN_API_TOKEN>`` on every call when a token is set.

Typical flow in the app:

1. ``GET/PUT /profile``                      who eats, likes, dislikes, budget, stores
2. ``POST /plans``                           make next week's plan (uses this week's offers)
3. ``POST /plans/{id}/dinners/{day}/swap``   don't like Wednesday? swap it
4. ``GET  /plans/{id}/shopping-list``        the list, with gluten status per line
5. ``POST /plans/{id}/compare``              price it in every store, get a recommendation
6. ``POST /plans/{id}/checkout``             fill the chosen store's cart, get the link to pay
"""

from __future__ import annotations

import asyncio
import functools
import gzip
import hashlib
import logging
import os
import re
import time
import uuid
from collections import defaultdict
from collections.abc import Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import (
    ai,
    allergy,
    basket,
    choices,
    drink_words,
    easy,
    favourites,
    fields,
    groceries,
    menus,
    night,
    night_prices,
    nutrition,
    offers_tab,
    omit,
    organic,
    own_recipes,
    pictures,
    planner,
    prices,
    push,
    ready,
    rye,
    shelves,
    shopping,
    substitutes,
)
from . import offers as offers_mod
from . import steps as cooking_steps
from . import stores as st
from .admin import delete_everything, make_router
from .auth import MAIN, AuthError, InviteInfo, PasskeyAuth, PasskeyInfo, same
from .catalog import Catalog, catalog
from .catalogue import FRESH, Catalogue
from .config import Settings
from .declarations import Declarations, DeclarationSource, add_to
from .demo import DemoGateway
from .gluten import GlutenVerdict, classify, list_mark
from .ordinary import dish, find_dish
from .profile import ApprovedProduct, Favourite, Need, Pin, Profile, StoreName, merge_profile
from .recipes import OwnDraft, ReadyMeal, Recipe, all_recipes, find
from .stock import StockMemory
from .storage import (
    PlanInfo,
    Storage,
    forget_birth_dates,
    household_dir,
    household_dirs,
    remove_household,
    tidy,
)
from .store_login import LoginRefused, StoreLogin
from .vault import SEALED_STORES, GuestStores, Locked, Vault, parse_key

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).parent / "web"


def make_gateway(settings: Settings) -> st.StoreGateway:
    if settings.store_mode == "demo":
        return DemoGateway()
    if settings.store_mode == "url":
        if not settings.handle_mcp_url:
            raise RuntimeError("HANDLE_MCP_URL mangler.")
        return st.McpStoreGateway(url=settings.handle_mcp_url, token=settings.handle_mcp_token)
    if settings.store_mode == "stdio":
        return st.McpStoreGateway(command=settings.handle_mcp_command)
    raise RuntimeError(f"Ukendt MADPLAN_STORE_MODE: {settings.store_mode}")


# The stores that work without a login. The other households also get those they log in to.
GUEST_STORES = ("nemlig", "rema1000")
# Questions the stores can answer at once. Few, to be gentle with them.
CONNECTIONS = 3
TIDY_EVERY = 24 * 3600
MAX_DAYS = 14  # the longest plan


@dataclass
class Home:
    """What one request may touch: its own household's files, and a way to the stores.

    Every endpoint takes its storage and gateway from here, so it cannot reach another household.
    ``gw`` and ``offers`` have the store logins only for the main household."""

    id: str
    storage: Storage
    gw: st.StoreGateway
    offers: offers_mod.OfferCache
    goods: Catalogue | None = None

    @property
    def is_main(self) -> bool:
        return self.id == MAIN

    @property
    def vault(self) -> Vault:
        """The other households' own logins, locked. Ours are in the handle-mcp container."""
        return Vault(self.storage.root, self.id)

    def allowed(self, profile: Profile) -> Profile:
        if self.is_main:
            return profile
        return only_stores(profile, {*GUEST_STORES, *self.vault.load().logins})

    def load_profile(self) -> Profile:
        return self.allowed(self.storage.load_profile())

    def recipes(
        self, plan: planner.WeekPlan | None = None, easy_food: bool = False
    ) -> list[Recipe]:
        """The household's own recipes, and the ones it gets for the app's dishes. For something
        about a plan: with that plan, so it keeps the recipes it was made with."""
        profile = self.load_profile()
        wants = plan.easy if plan else easy_food
        ready = easy.available(self.goods, profile) if wants else None
        return choices.for_household(profile, self.storage.load_recipes(), plan, ready)

    def offer_profile(self) -> Profile:
        """Offers are shared and fetched without a login, so only from the stores that allow it."""
        profile = self.load_profile()
        return profile if self.is_main else only_stores(profile, set(GUEST_STORES))


MAX_BODY = 1_000_000  # bytes in one request. The largest real one, a profile, is far below it.


class Guard:
    """Safe headers on every answer, and a limit on what anyone can send us, also before login.

    Not ``@app.middleware("http")``: that runs each request in a task group of its own, and the
    connection to the stores, opened inside it, is torn down when it ends."""

    def __init__(self, app: ASGIApp, https: bool = False) -> None:
        self.app = app
        self.headers = {
            "X-Robots-Tag": "noindex, nofollow",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
            # The answers hold allergies and plans: never left in a browser's or proxy's cache.
            "Cache-Control": "no-store",
        }
        if https:
            self.headers["Strict-Transport-Security"] = "max-age=31536000"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body") or b"")
            if size > MAX_BODY:  # also when it did not say how much would come
                raise HTTPException(413, "For meget data.")
            return message

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self.headers.items():
                    headers.setdefault(name, value)
            await send(message)

        length = Headers(scope=scope).get("content-length", "")
        if length.isdigit() and int(length) > MAX_BODY:
            refused = JSONResponse({"detail": "For meget data."}, 413)
            return await refused(scope, receive, with_headers)
        await self.app(scope, limited, with_headers)


class Attempts:
    """Wrong codes from one address: at most ``MOST`` in ``WINDOW`` seconds."""

    MOST, WINDOW = 10, 900

    def __init__(self) -> None:
        self._wrong: dict[str, list[float]] = {}

    def check(self, ip: str) -> None:
        now = time.monotonic()
        recent = {k: [t for t in v if now - t < self.WINDOW] for k, v in self._wrong.items()}
        self._wrong = {k: v for k, v in recent.items() if v}
        if len(self._wrong.get(ip, [])) >= self.MOST:
            raise HTTPException(429, "For mange forkerte forsøg. Vent et kvarter.")

    def wrong(self, ip: str) -> None:
        self._wrong.setdefault(ip, []).append(time.monotonic())


class WebFiles(StaticFiles):
    """The app's own files. The browser must ask each time whether they are changed (a short 304):
    without this it keeps some of them for hours, and old scripts then run beside new ones.

    Scripts and styles are sent packed, to a quarter of the size. They are the same for everyone,
    so their size tells nobody anything."""

    def file_response(
        self, full_path: Any, stat_result: os.stat_result, scope: Scope, status_code: int = 200
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = "no-cache"
        if str(full_path).endswith((".js", ".css")):
            response.headers["Vary"] = "Accept-Encoding"
            asked = Headers(scope=scope).get("accept-encoding", "")
            if (
                response.status_code == 200
                and "gzip" in asked
                and "range" not in Headers(scope=scope)
            ):
                headers = {k: v for k, v in response.headers.items() if k != "content-length"}
                headers["Content-Encoding"] = "gzip"
                return Response(packed(str(full_path), stat_result.st_mtime_ns), 200, headers)
        return response


@functools.lru_cache(maxsize=64)
def packed(path: str, changed: int) -> bytes:
    """A file packed once for each time it is ``changed``."""
    return gzip.compress(Path(path).read_bytes(), 9)


@functools.cache
def web_version() -> str:
    """Changes when any of the app's files change. It is part of their addresses, so one page never
    gets scripts from two releases, also in a browser that has old files saved."""
    digest = hashlib.sha256()
    for path in sorted(WEB_DIR.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(WEB_DIR).as_posix().encode() + b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def auth(request: Request, authorization: Annotated[str | None, Header()] = None) -> Home:
    return request.app.state.open_home(authorization)


InHome = Annotated[Home, Depends(auth)]


def main_only(home: InHome) -> Home:
    """For everything that uses a store login: only the household that owns it."""
    if not home.is_main:
        raise HTTPException(403, "Det kan kun den husstand, der ejer serveren.")
    return home


InMain = Annotated[Home, Depends(main_only)]


StoreKey = Annotated[
    str | None, Header(alias="X-Store-Key", description="Husstandens nøgle. Gemmes aldrig.")
]


def only_stores(profile: Profile, allowed: set[str]) -> Profile:
    stores = [s for s in profile.stores if s in allowed] or list(GUEST_STORES)
    home_store = profile.home_store if profile.home_store in stores else stores[0]
    return profile.model_copy(update={"stores": stores, "home_store": home_store})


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


MenuKey = Literal["drikkevarer", "dagligvarer", "faerdigretter", "soedtogsalt"]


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


def _when(text: object) -> datetime | None:
    """An ISO time as local time without a zone, like ``datetime.now()``."""
    try:
        when = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return when.astimezone().replace(tzinfo=None) if when.tzinfo else when


def danish_day(iso: str) -> date:
    when = datetime.fromisoformat(iso)
    return when.astimezone(offers_mod.DENMARK).date()


def make_guest_gateway(settings: Settings) -> st.StoreGateway | None:
    """The stores for the other households. Never the main one: that has our logins."""
    if settings.guest_mcp_url:
        return st.PooledGateway(
            [st.McpStoreGateway(url=settings.guest_mcp_url) for _ in range(CONNECTIONS)]
        )
    return DemoGateway() if settings.store_mode == "demo" else None


def make_readers(settings: Settings) -> tuple[st.StoreGateway, st.StoreGateway] | None:
    """Two more ways to our own stores, for looking only: one for fetching offers, so a price
    comparison never waits behind hundreds of them, and one for prices and searches. Carts keep
    the main connection, where one thing happens at a time. None: use the main one for all."""
    if settings.store_mode != "url":  # stdio would start a handle-mcp for each
        return None
    return make_gateway(settings), st.PooledGateway(
        [make_gateway(settings) for _ in range(CONNECTIONS)]
    )


async def keep_tidy(data_dir: Path) -> None:
    """Now and once a day. Never stops the app."""
    while True:
        try:
            if freed := await asyncio.to_thread(tidy, data_dir):
                log.info("tidied up: %d kB freed", freed // 1000)
        except Exception:
            log.warning("tidying up failed", exc_info=True)
        await asyncio.sleep(TIDY_EVERY)


def create_app(
    settings: Settings | None = None,
    gateway: st.StoreGateway | None = None,
    guest_gateway: st.StoreGateway | None = None,
    declarations: DeclarationSource | None = None,
    asker: ai.Asker | None = None,
    sender: push.Sender | None = None,
    goods: Catalogue | None = None,
    picture_transport: Any = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    Storage(settings.data_dir)  # makes the folders, also for auth.json
    forget_birth_dates(settings.data_dir)
    main_gw = gateway or make_gateway(settings)
    readers = None if gateway else make_readers(settings)
    offers_gw, reads_gw = readers or (main_gw, main_gw)
    # Two caches that never share: ours are fetched with our store logins. Demo offers are not saved.
    offers_dir = settings.data_dir if settings.store_mode != "demo" else None
    main_prices = prices.PriceHistory(offers_dir and offers_dir / "prices.json.gz")
    guest_prices = prices.PriceHistory(offers_dir and offers_dir / "prices-guests.json.gz")

    def note_in(history: prices.PriceHistory) -> offers_mod.OnNew:
        return lambda store, found: history.note(store, found, offers_mod.today_here())

    # Every product, fetched at night. Public facts, so all households share it. Not in demo mode.
    if goods is None and settings.store_mode != "demo":
        goods = Catalogue(settings.data_dir / "catalogue.sqlite")
    table = nutrition.Table(goods)
    main_offers = offers_mod.OfferCache(
        offers_gw, offers_dir and offers_dir / "offers.json.gz", note_in(main_prices), goods
    )
    guest_gw = guest_gateway or make_guest_gateway(settings)
    guest_offers = (
        offers_mod.OfferCache(
            guest_gw,
            offers_dir and offers_dir / "offers-guests.json.gz",
            note_in(guest_prices),
            goods,
        )
        if guest_gw
        else None
    )

    def offers_to_fetch() -> list[tuple[offers_mod.OfferCache, Profile]]:
        """What the morning fetch asks for: the stores in use, once for all the other households."""
        found = [(main_offers, Storage(settings.data_dir).load_profile())]
        others = [Storage(d).load_profile() for d in household_dirs(settings.data_dir)[1:]]
        if guest_offers and others:
            wanted = {s for p in others for s in only_stores(p, set(GUEST_STORES)).stores}
            found.append((guest_offers, Profile(stores=sorted(wanted), home_store=None)))
        return found

    # Demo products have no ingredient lists, and the tests must not ask the stores.
    own_declarations = (
        Declarations(settings.data_dir / "declarations.json", settings.store_proxy, night=goods)
        if declarations is None and settings.store_mode != "demo"
        else None
    )
    declarations = declarations or own_declarations
    photos = (
        pictures.Pictures(
            settings.data_dir / "pictures", goods, settings.store_proxy, picture_transport
        )
        if goods
        else None
    )

    def read_first() -> dict[str, list[str]]:
        """The products whose ingredient lists matter most: those the households have chosen, and
        then those the app has been about to choose."""
        found: dict[str, list[str]] = {}
        for folder in household_dirs(settings.data_dir):
            home = Storage(folder)
            profile, book = home.load_profile(), home.load_groceries()
            chosen = [*profile.favourite_products, *book.regulars, *book.waiting]
            chosen += [g for week in book.weeks.values() for g in week]
            keys = [*profile.approved_keys()]
            keys += [f"{store}:{pin.id}" for c in chosen for store, pin in c.pins.items()]
            for key in keys:
                store, _, pid = key.partition(":")
                found.setdefault(store, []).append(pid)
        for key in night.first_to_read(settings.data_dir / "declarations.json"):
            store, _, pid = key.partition(":")
            found.setdefault(store, []).append(pid)
        return {s: list(dict.fromkeys(ids)) for s, ids in found.items()}

    night_fetch = (
        night.NightFetch(goods, settings.store_proxy, read_first)
        if goods and settings.store_mode != "demo" and gateway is None  # not from the tests
        else None
    )
    guest_stores = GuestStores(settings.guest_store_url) if settings.guest_store_url else None
    store_login = (
        StoreLogin(settings.store_login_url, settings.handle_mcp_token, settings.handle_mcp_url)
        if settings.store_login_url
        else None
    )

    asker = asker or (ai.Claude(settings.ai_key) if settings.ai_key else None)
    suggester = (
        ai.Suggester(
            asker, settings.ai_model or ai.DEFAULT_MODEL,
            ai.Budget(settings.data_dir / "ai_usage.json", settings.ai_monthly_usd),
        )
        if asker
        else None
    )  # fmt: skip

    # The phones only allow them over https, and the address is who we say we are.
    if sender is None and (settings.public_url or "").startswith("https://"):
        sender = push.Sender(settings.data_dir / "push-key.pem", settings.public_url)

    def phones_of() -> list[tuple[Storage, set[str], bool]]:
        homes = [(MAIN, settings.data_dir)]
        homes += [(d.name, d) for d in household_dirs(settings.data_dir)[1:]]
        return [
            (Storage(folder), {p.id for p in passkeys.passkeys(home)}, home == MAIN)
            for home, folder in homes
            if (folder / "push.json").exists()
        ]

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        tidying = asyncio.create_task(keep_tidy(settings.data_dir))
        jobs = [tidying]
        if sender:
            jobs.append(asyncio.create_task(push.remind_forever(sender, phones_of, goods)))
        if settings.store_mode != "demo":
            jobs.append(asyncio.create_task(offers_mod.fetch_every_morning(offers_to_fetch)))
        if night_fetch and goods and photos:
            jobs.append(asyncio.create_task(night.every_night(night_fetch, goods, photos.tidy)))
        yield
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await main_offers.aclose()
        for gw in {main_gw, offers_gw, reads_gw}:
            await gw.aclose()
        if guest_offers and guest_gw:
            await guest_offers.aclose()
            await guest_gw.aclose()
        if own_declarations:
            await own_declarations.aclose()
        if night_fetch:
            await night_fetch.aclose()
        if photos:
            await photos.aclose()
        if asker:
            await asker.aclose()
        if sender:
            await sender.aclose()
        if store_login:
            await store_login.aclose()
        if guest_stores:
            await guest_stores.aclose()

    app = FastAPI(
        title="Madplan API",
        version="0.1.0",
        description="Glutenfri madplan efter kostrådene, med tilbud og prissammenligning.",
        lifespan=lifespan,
        # A map of every call is a help to us on our own machine, and to a burglar on the server.
        openapi_url="/openapi.json" if not settings.public_url else None,
    )

    @app.exception_handler(GlutenRefusal)
    async def refusal(_: Request, exc: GlutenRefusal) -> JSONResponse:
        body = {"detail": exc.detail, "refused": exc.refused.model_dump(mode="json")}
        return JSONResponse(body, status_code=exc.status_code)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
            allow_headers=["*"],
        )  # fmt: skip

    app.add_middleware(Guard, https=(settings.public_url or "").startswith("https://"))

    passkeys = PasskeyAuth(settings.data_dir)

    def bearer(authorization: str | None) -> str:
        if authorization and authorization.startswith("Bearer "):
            return authorization.removeprefix("Bearer ").strip()
        return ""

    def household_of(authorization: str | None) -> str:
        """The household a session from a passkey login opens. The token from .env opens the main
        one. Open only on a local test setup with neither a token nor any passkey."""
        if not settings.api_token and not passkeys.has_passkeys():
            return MAIN
        token = bearer(authorization)
        if same(token, settings.api_token):
            return MAIN
        household = passkeys.check_session(token) if token else None
        if household is None:
            raise HTTPException(401, "Forkert eller manglende token.")
        return household

    def open_home(authorization: str | None) -> Home:
        household = household_of(authorization)
        if household == MAIN:
            return Home(MAIN, Storage(settings.data_dir), main_gw, main_offers, goods)
        if guest_gw is None or guest_offers is None:
            raise HTTPException(503, "Andre husstande er ikke slået til på serveren lige nu.")
        home = Home(
            household, Storage(household_dir(settings.data_dir, household)),
            guest_gw, guest_offers, goods,
        )  # fmt: skip
        if not passkeys.exists(household):  # deleted just now, so the folder must not come back
            remove_household(settings.data_dir, household)
            raise HTTPException(401, "Husstanden er slettet.")
        return home

    app.state.open_home = open_home

    def new_offers(home: Home) -> None:
        """After a login or another store: fetch again at once, so they are ready."""
        home.offers.clear()
        home.offers.warm(home.offer_profile())

    def public_url(request: Request) -> str:
        if settings.public_url:
            return settings.public_url.rstrip("/")
        proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0]
        # Not X-Forwarded-Host: the proxy keeps the address in Host, and a visitor can make it up.
        return f"{proto.strip()}://{request.headers.get('host', '')}"

    def auth_call(fn: Any, *args: Any) -> Any:
        try:
            return fn(*args)
        except AuthError as exc:
            raise HTTPException(400, str(exc)) from exc

    def get_plan(home: Home, plan_id: str) -> planner.WeekPlan:
        plan = home.storage.load_plan(plan_id)
        if plan is None:
            raise HTTPException(404, "Planen findes ikke.")
        return as_now(home, plan)

    def as_now(home: Home, plan: planner.WeekPlan) -> planner.WeekPlan:
        """The plan as it is today: days that passed before anything was bought are out. With a
        cart filled for it, only those before that day, as it was probably ordered then. What to
        freeze follows the day the food arrives."""
        if plan.week_start + timedelta(days=len(plan.dinners)) <= planner.today():
            return plan
        plan = planner.note_freeze(plan, home.load_profile(), home.recipes(plan))
        if not is_open(plan) or plan.week_start >= planner.today():
            return plan
        orders = home.storage.load_orders(plan.week_start.isoformat()).values()
        filled = [danish_day(o.filled_at) for o in orders if o.plan_id == plan.id]
        if plan.sent and plan.sent.later is None:  # a cart the app cannot fill
            filled.append(danish_day(plan.sent.at.isoformat()))
        return without_passed(home, plan, min(planner.today(), max(filled, default=date.max)))

    def without_passed(home: Home, plan: planner.WeekPlan, as_of: date) -> planner.WeekPlan:
        """The very same plan when no day has to go."""
        if not any(d.date < as_of and not d.passed for d in plan.dinners):
            return plan
        recipes = home.recipes(plan)
        new = planner.drop_passed(plan, as_of, home.load_profile(), recipes)
        return plan if new is plan else choices.remember(new, recipes)

    def plan_to_change(
        home: Home, plan_id: str, day: int | None = None, was: str | None = None
    ) -> planner.WeekPlan:
        """The plan as it is now, unless another phone has made a new one for the same days or
        changed the dish that this phone still shows: nobody's change is lost without a word."""
        plan = get_plan(home, plan_id)
        newest = newest_from(home, plan.week_start)
        if newest and newest.id != plan.id:
            raise HTTPException(409, "Der er lavet en ny madplan på en anden telefon. Prøv igen.")
        if day is None:
            return plan
        if not 0 <= day < len(plan.dinners):
            raise HTTPException(422, f"day skal være 0-{len(plan.dinners) - 1}.")
        if was is not None and plan.dinners[day].recipe_id != was:
            raise HTTPException(
                409, f"Dagen er lige skiftet til {plan.dinners[day].name} på en anden telefon."
            )
        return plan

    def refuse_skipped(dinner: planner.PlannedDinner) -> None:
        if dinner.passed:
            raise HTTPException(422, "Dagen er gået.")
        if dinner.skipped:
            raise HTTPException(422, "Dagen er fravalgt. Vælg den til først.")

    async def store_call(coro: Any) -> Any:
        try:
            return await coro
        except st.StoreError as exc:
            raise HTTPException(502, st.for_the_app(str(exc))) from exc

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "store_mode": settings.store_mode}

    # Store logins ----------------------------------------------------------------------------

    async def login_call(work: Any) -> Any:
        if store_login is None:
            raise HTTPException(404, "Login til butikker er ikke slået til her.")
        try:
            return await work(store_login)
        except LoginRefused as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    def sealed_stores(home: Home, store: str | None = None) -> GuestStores:
        if guest_stores is None:
            raise HTTPException(404, "Login til butikker er ikke slået til her.")
        if store is not None and store not in SEALED_STORES:
            raise HTTPException(422, "Den butik kan ikke bruges med login her.")
        return guest_stores

    @asynccontextmanager
    async def stores_for(home: Home, key: str | None, need: str | None = None) -> Any:
        """The stores with this household's own logins, and no one else's. Ours for the main
        household. For the others their locked logins are opened with the phone's key, only while
        this runs. ``need``: a store that must be logged in, for its cart. Without it: only looking."""
        logins = {} if home.is_main else home.vault.load().logins
        if home.is_main:
            yield home.gw if need else reads_gw
            return
        if need is not None and need not in logins:
            raise HTTPException(409, "Log ind på butikken under Indstillinger → Butikker først.")
        if not logins:
            yield home.gw
            return
        service = sealed_stores(home)
        try:
            async with service.opened(home.vault, parse_key(key)) as gw:
                yield gw
        except Locked as exc:
            raise HTTPException(423, str(exc)) from exc
        except LoginRefused as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @app.get("/store-logins")
    async def store_logins(home: InHome) -> dict[str, Any]:
        """Which stores are logged in, and for the main household with which e-mail. Never a
        password or session."""
        if not home.is_main:
            sealed_stores(home)
            have = home.vault.load().logins
            return {s: {"logged_in": s in have, "email": None} for s in SEALED_STORES}
        return await login_call(lambda s: s.logins())

    @app.post("/store-logins/{store}")
    async def log_in_to_store(
        home: InHome, store: str, req: StoreLoginRequest, key: StoreKey = None
    ) -> dict[str, Any]:
        """Log in to a store. Only the store's session is saved, never the password. For the other
        households it is locked with their key first."""
        email, password = req.email.strip(), req.password.get_secret_value()
        if not home.is_main:
            service = sealed_stores(home, store)
            try:
                opened = parse_key(key)
                home.vault.open_all(opened)  # one key for all logins, so check it before
                home.vault.seal(opened, store, await service.login(store, email, password))
            except Locked as exc:
                raise HTTPException(423, str(exc)) from exc
            except LoginRefused as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            return {"ok": True}
        answer = await login_call(lambda s: s.login(store, email, password))
        new_offers(home)
        return answer

    @app.delete("/store-logins/{store}")
    async def log_out_of_store(home: InHome, store: str) -> dict[str, Any]:
        """Delete the saved session."""
        if not home.is_main:
            sealed_stores(home, store)
            home.vault.forget(store)
            return {"ok": True}
        answer = await login_call(lambda s: s.logout(store))
        new_offers(home)
        return answer

    @app.get("/vault")
    async def read_vault(home: InHome) -> VaultInfo:
        """The locked copies of the household's key. Each opens only with its own passkey."""
        data = home.vault.load()
        return VaultInfo(keys=data.keys, stores=sorted(data.logins))

    @app.put("/vault/key")
    async def add_vault_key(home: InHome, req: LockedKey) -> dict[str, bool]:
        sealed_stores(home)
        if home.is_main or req.passkey_id not in {p.id for p in passkeys.passkeys(home.id)}:
            raise HTTPException(404, "Passkeyen findes ikke.")
        home.vault.add_key(req.passkey_id, req.locked_key)
        return {"ok": True}

    @app.delete("/vault")
    async def clear_vault(home: InHome) -> dict[str, bool]:
        """Start over when no phone has the key any more: deletes the logins too."""
        home.vault.clear()
        return {"ok": True}

    @app.get("/rema-stores")
    async def rema_stores(home: InMain, q: str) -> list[dict[str, Any]]:
        """REMA 1000 stores with Køb & Hent, by postcode, city or name."""
        return await login_call(lambda s: s.rema_stores(q))

    @app.put("/rema-store")
    async def choose_rema_store(home: InMain, req: PickupRequest) -> dict[str, Any]:
        answer = await login_call(lambda s: s.choose_rema(req.id))
        new_offers(home)
        return answer

    # Passkeys --------------------------------------------------------------------------------

    @app.get("/auth/status")
    async def auth_status() -> dict[str, bool]:
        """Public: is the app set up (any passkey yet)? Before that, the first visitor sets it up."""
        has = passkeys.has_passkeys()
        return {"passkeys": has, "setup": not has}

    recoveries, invitations = Attempts(), Attempts()

    def client_ip(request: Request) -> str:
        """The proxy adds the address it was called from last. Anything before it can be made up."""
        seen = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        return seen or (request.client.host if request.client else "")

    def check_invite(code: str, request: Request) -> None:
        invitations.check(ip := client_ip(request))
        if not passkeys.invite_valid(code):
            invitations.wrong(ip)
            raise HTTPException(400, "Invitationen er udløbet eller brugt. Bed om en ny.")

    def check_register_right(
        request: Request, invite: str | None, setup: bool, recovery: str | None,
        authorization: str | None,
    ) -> str | None:  # fmt: skip
        """Who may add a passkey: the first visitor (setup), someone with an invitation or the
        recovery code, or a phone that is logged in. Then its household is returned."""
        if setup:
            if not passkeys.setup_open():
                raise HTTPException(
                    409, "Madplanen er allerede sat op. Log ind, eller bed om et link."
                )
        elif recovery is not None:
            recoveries.check(ip := client_ip(request))
            if not (
                same(recovery.strip(), settings.api_token) or passkeys.recovery_valid(recovery)
            ):
                recoveries.wrong(ip)
                raise HTTPException(400, "Genoprettelseskoden passer ikke.")
        elif invite is not None:
            check_invite(invite, request)
            auth_call(passkeys.check_room, None, invite)
        else:
            household = household_of(authorization)
            auth_call(passkeys.check_room, household)
            return household
        return None

    @app.post("/auth/register/options")
    async def register_options(
        req: RegisterOptionsRequest,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        """Start creating a passkey (see ``check_register_right`` for who may)."""
        household = check_register_right(
            request, req.invite, req.setup, req.recovery, authorization
        )
        return auth_call(passkeys.registration_options, public_url(request), req.name, household)

    @app.post("/auth/register")
    async def register(
        req: RegisterRequest,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> SessionAnswer:
        household = check_register_right(
            request, req.invite, req.setup, req.recovery, authorization
        )
        try:
            token, code = passkeys.register(
                public_url(request), req.challenge_id, req.credential, req.name, req.invite,
                setup=req.setup, recovery=req.recovery, recovery_token=settings.api_token,
                household=household or MAIN,
            )  # fmt: skip
        except AuthError as exc:
            raise HTTPException(400, str(exc)) from exc
        return SessionAnswer(session=token, recovery_code=code)

    @app.post("/auth/recovery-code")
    async def new_recovery_code(home: InHome) -> dict[str, str]:
        """Make a new recovery code (the old one stops working). Shown only this once."""
        return {"recovery_code": passkeys.new_recovery_code(home.id)}

    @app.post("/auth/login/options")
    async def login_options(request: Request) -> dict[str, Any]:
        return auth_call(passkeys.login_options, public_url(request))

    @app.post("/auth/login")
    async def login(req: LoginRequest, request: Request) -> SessionAnswer:
        token = auth_call(passkeys.login, public_url(request), req.challenge_id, req.credential)
        return SessionAnswer(session=token)

    @app.post("/auth/logout", dependencies=[Depends(auth)])
    async def logout(authorization: Annotated[str | None, Header()] = None) -> dict[str, bool]:
        passkeys.end_session(bearer(authorization))
        return {"ok": True}

    @app.get("/auth/passkeys")
    async def list_passkeys(home: InHome) -> list[PasskeyInfo]:
        return passkeys.passkeys(home.id)

    @app.delete("/auth/passkeys/{passkey_id}")
    async def delete_passkey(home: InHome, passkey_id: str) -> dict[str, bool]:
        if not auth_call(passkeys.delete_passkey, passkey_id, home.id):
            raise HTTPException(404, "Passkeyen findes ikke.")
        home.vault.remove_key(passkey_id)
        return {"ok": True}

    @app.post("/auth/invites")
    async def create_invite(
        home: InHome, request: Request, req: InviteRequest | None = None
    ) -> InviteAnswer:
        """A link for one more person in this household. It works once, for 30 minutes. Only the
        administrator can start a new household (admin.py)."""
        if req and req.new_household:
            raise HTTPException(403, "Det kan kun administratoren. Genindlæs appen.")
        code, expires = auth_call(passkeys.new_invite, home.id)
        return InviteAnswer(
            code=code, url=f"{public_url(request)}/#tilmeld={code}", expires=expires.isoformat()
        )

    @app.get("/auth/invites")
    async def list_invites(home: InHome) -> list[InviteInfo]:
        """Links from this household that nobody has used yet."""
        return passkeys.invites(home.id)

    @app.delete("/auth/invites/{invite_id}")
    async def cancel_invite(home: InHome, invite_id: str) -> dict[str, bool]:
        if not passkeys.cancel_invite(invite_id, home.id):
            raise HTTPException(404, "Linket er brugt eller udløbet.")
        return {"ok": True}

    # Households ------------------------------------------------------------------------------

    @app.get("/me")
    async def me(home: InHome, authorization: Annotated[str | None, Header()] = None) -> Me:
        passkey = passkeys.passkey_of(bearer(authorization))
        return Me(
            passkey_id=passkey.id if passkey else None, guide=passkey.guide if passkey else None,
            main=home.is_main, store_login=home.is_main,
            sealed_login=not home.is_main and guest_stores is not None,
            admin=bool(passkey and passkey.admin and home.is_main),
            recovery=passkeys.has_recovery(home.id),
            ai=home.is_main and suggester is not None,
        )  # fmt: skip

    @app.post("/me/guide-done", dependencies=[Depends(auth)])
    async def guide_done(authorization: Annotated[str | None, Header()] = None) -> dict[str, bool]:
        """The person who joined has told about themselves, or did not want to."""
        if passkey := passkeys.passkey_of(bearer(authorization)):
            passkeys.finish_guide(passkey.id)
        return {"ok": True}

    # Reminders -------------------------------------------------------------------------------

    def push_sender() -> push.Sender:
        if sender is None:
            raise HTTPException(404, "Påmindelser er ikke slået til på serveren.")
        return sender

    @app.get("/push")
    async def push_key(home: InHome) -> dict[str, str]:
        """The server's public key. The phone needs it to turn reminders on."""
        return {"key": push_sender().public_key}

    @app.post("/push/mine")
    async def my_push(home: InHome, req: PhoneRequest) -> push.Phone | None:
        """What this phone chose. Null: off. Its address is a secret, so never in a URL."""
        phone = push.PhoneBook(home.storage).find(req.endpoint)
        return (
            push.Phone(**phone.model_dump(include=set(push.Phone.model_fields))) if phone else None
        )

    @app.put("/push")
    async def save_push(
        home: InHome, phone: push.Phone, authorization: Annotated[str | None, Header()] = None
    ) -> dict[str, bool]:
        push_sender()
        passkey = passkeys.passkey_of(bearer(authorization))
        book = push.PhoneBook(home.storage)
        before = book.find(phone.endpoint)
        book.put(
            push.SavedPhone(
                **phone.model_dump(), passkey_id=passkey.id if passkey else None,
                # A new time later today counts today.
                done=before.done if before and before.hour == phone.hour else None,
            )
        )  # fmt: skip
        return {"ok": True}

    @app.post("/push/off")
    async def push_off(home: InHome, req: PhoneRequest) -> dict[str, bool]:
        push.PhoneBook(home.storage).remove(req.endpoint)
        return {"ok": True}

    @app.post("/push/test")
    async def push_test(home: InHome, req: PhoneRequest) -> dict[str, bool]:
        """One to this phone now, so they can see that it works."""
        book = push.PhoneBook(home.storage)
        phone = book.find(req.endpoint)
        if phone is None:
            raise HTTPException(404, "Slå påmindelser til på telefonen først.")
        try:
            there = await push_sender().send(phone, "Sådan ser en påmindelse ud.")
        except httpx.HTTPError as exc:
            raise HTTPException(502, "Beskeden kunne ikke sendes. Prøv igen om lidt.") from exc
        if not there:
            book.remove(phone.endpoint)
            raise HTTPException(404, "Telefonen har slået dem fra. Slå dem til igen.")
        return {"ok": True}

    @app.delete("/households/me")
    async def delete_own_household(home: InHome) -> dict[str, bool]:
        """Delete our own plan, profile and passkeys. Not for the household that owns the server."""
        if home.is_main:
            raise HTTPException(400, "Den første husstand kan ikke slettes her.")
        delete_everything(passkeys, settings.data_dir, home.id)
        return {"ok": True}

    app.include_router(
        make_router(
            passkeys,
            settings.data_dir,
            household_of,
            public_url,
            guest_gw is not None,
            lambda: night.report(goods) if goods else [],
        )
    )

    # Profile ---------------------------------------------------------------------------------

    @app.get("/profile")
    async def read_profile(home: InHome) -> Profile:
        profile = home.load_profile()
        home.offers.warm(home.offer_profile())  # the app reads the profile first when it opens
        return profile

    @app.put("/profile")
    async def write_profile(home: InHome, profile: Profile) -> Profile:
        if not home.is_main:
            profile = home.allowed(profile)
        home.storage.save_profile(profile)
        return profile

    @app.patch("/profile")
    async def change_profile(home: InHome, change: ProfileChange) -> Profile:
        """Save only what changed, in the newest profile, so two phones can edit at once."""
        profile = merge_profile(change.before, change.after, home.load_profile())
        if not home.is_main:
            profile = home.allowed(profile)
        home.storage.save_profile(profile)
        return profile

    @app.get("/profile/never-buy")
    async def never_buy(home: InHome) -> NeverBuyAnswer:
        """What each word under "Undgå" leaves out, so a misspelled one is seen."""
        words = home.load_profile().never_buy
        return NeverBuyAnswer(
            words=[NeverBuy(word=w, hits=omit.hits(w)) for w in words], known=omit.known()
        )

    @app.get("/profile/taste")
    async def taste(home: InHome) -> TasteAnswer:
        """Which dishes the words under "Kan lide" and "Kan ikke lide" are about."""
        profile = home.load_profile()
        recipes = [dish(r, profile) for r in all_recipes(home.recipes())]

        def look(words: list[str]) -> tuple[list[TasteWord], set[str]]:
            found, ids = [], set()
            for word in words:
                fits = [r for r in recipes if planner.about(r, word)]
                ids |= {r.id for r in fits}
                found.append(
                    TasteWord(word=word, dishes=len(fits), examples=[r.name for r in fits[:2]])
                )
            return found, ids

        likes, _ = look(profile.likes)
        dislikes, hidden = look(profile.all_dislikes())
        return TasteAnswer(likes=likes, dislikes=dislikes, hidden=sorted(hidden))

    @app.post("/profile/approved-products")
    async def approve_product(home: InHome, product: Approve) -> Profile:
        """We checked the label: this product is gluten-free. It counts as safe from now on, until
        the store writes other ingredients than ``declaration``, which they saw."""
        profile = home.load_profile()
        # Approved while they get ordinary goods, it says nothing about gluten.
        product.gluten_checked = profile.gluten_free
        key = f"{product.store}:{product.product_id}"
        saved = ApprovedProduct(**product.model_dump(exclude={"declaration", "list_seen"}),
                                list_seen=list_mark(product.declaration))  # fmt: skip
        profile.approved_products = [
            p for p in profile.approved_products if f"{p.store}:{p.product_id}" != key
        ] + [saved]
        profile.blocked_products = [b for b in profile.blocked_products if b != key]
        home.storage.save_profile(profile)
        return profile

    @app.post("/profile/blocked-products/{store}/{product_id}")
    async def block_product(home: InHome, store: str, product_id: str) -> Profile:
        """Never use this product (e.g. gluten in the ingredients)."""
        profile = home.load_profile()
        key = f"{store}:{product_id}"
        profile.blocked_products = sorted({*profile.blocked_products, key})
        profile.approved_products = [
            p for p in profile.approved_products if f"{p.store}:{p.product_id}" != key
        ]
        home.storage.save_profile(profile)
        return profile

    @app.delete("/profile/blocked-products/{store}/{product_id}")
    async def unblock_product(home: InHome, store: str, product_id: str) -> Profile:
        """Take the no back. It is not approved by that: the app asks about it again."""
        profile = home.load_profile()
        key = f"{store}:{product_id}"
        profile.blocked_products = [b for b in profile.blocked_products if b != key]
        home.storage.save_profile(profile)
        return profile

    @app.post("/profile/favourite-products")
    async def add_favourite(home: InHome, req: FavouriteRequest) -> Profile:
        """From now on this is what they mean by the good. Changes nothing else in the profile."""
        profile = home.load_profile()
        if req.product and req.heart:
            refuse_gluten(home, req.product)
            product = req.product.model_dump()
            new = favourites.heart(req.good, req.product.store, product)
            refuse_against_rule(profile, new.good, req.product.store, product)
            liked = [
                f for f in profile.favourite_products
                if not (f.heart and f.pins.get(req.product.store) == new.pins[req.product.store])
            ]  # fmt: skip
            profile.favourite_products = not_too_many([*liked, new])
            home.storage.save_profile(profile)
            return profile
        if req.product:
            refuse_gluten(home, req.product)
            product = req.product.model_dump()
            if favourites.is_paper(req.product.name) and favourites.layers(product) is None:
                await add_to(declarations, req.product.store, [product])
            new = favourites.make(req.good, req.product.store, product)
            refuse_against_rule(profile, new.good, req.product.store, product)
        elif req.brand or req.needs:
            good = " ".join(req.good.lower().split())
            name = " ".join(filter(None, [req.brand, *req.needs, good]))
            new = Favourite(
                good=good, name=name[:1].upper() + name[1:], brand=req.brand, needs=req.needs,
                only=req.only,
            )  # fmt: skip
        else:
            raise HTTPException(422, "Vælg en vare, et mærke eller et krav.")
        profile.favourite_products = not_too_many(favourites.put(profile.favourite_products, new))
        home.storage.save_profile(profile)
        clear_older_pins(home, new)
        return profile

    def refuse_against_rule(
        profile: Profile, good: str, store: str, product: dict[str, Any]
    ) -> None:
        wish = favourites.wish_for(good, profile)
        if wish and favourites.standing(wish, store, product) == favourites.Standing.AGAINST:
            raise HTTPException(
                422, f"I har valgt, at {good} altid er {favourites.rule_text(wish)}."
            )

    def not_too_many(kept: list[Favourite]) -> list[Favourite]:
        hearts = sum(f.heart for f in kept)
        if hearts > favourites.MOST_HEARTS or len(kept) - hearts > favourites.MOST:
            raise HTTPException(422, "I har for mange favoritter. Fjern en først.")
        return kept

    def clear_older_pins(home: Home, new: Favourite) -> None:
        """An older choice for the same good must not go before the favourite."""
        book = home.storage.load_groceries()
        for item in [*book.waiting, *book.regulars, *(g for w in book.weeks.values() for g in w)]:
            if favourites.stands_for(new, item.query) and not getattr(item, "with_gluten", False):
                item.pins = {}
        home.storage.save_groceries(book)

    @app.post("/picks")
    async def pick_product(home: InHome, req: PickRequest, key: StoreKey = None) -> PickAnswer:
        """Buy this product instead of the one the app chose, now or from now on. It is looked up
        in the store and checked like any other, and nothing is saved when it cannot be bought."""
        if bool(req.line) == bool(req.grocery):
            raise HTTPException(422, "Vælg én linje i indkøbet.")
        if req.anyway:
            req.remember = False  # never more than this once
        elif req.product:
            refuse_gluten(home, req.product)
        if req.grocery:
            _, item, plan = one_grocery(home, req.grocery, req.plan_id)
            if item.with_gluten:
                raise HTTPException(422, "Fjern øllen, og vælg en anden under Drikkevarer.")
            name = item.query
        else:
            plan = get_plan(home, req.plan_id or "")
            name = basket.item_name(req.line or "")
        if plan and plan.purchase:
            raise HTTPException(422, "Indkøbet er allerede købt.")
        comparison = current_comparison(home, plan) if plan else None
        if req.line:  # from an open dish there may be no prices yet: then the next look checks it
            listed = (comparison.lines or []) if comparison else shopping.build(
                plan, home.load_profile(), home.recipes(plan)
            ).lines  # fmt: skip
            changed = req.line not in listed
        if req.line and changed:
            raise HTTPException(409, "Indkøbslisten er ændret. Hent priserne igen først.")
        product = req.product.model_dump() if req.product else None
        if product:
            if favourites.is_paper(product["name"]) and favourites.layers(product) is None:
                await add_to(declarations, req.store, [product])
            refuse_against_rule(home.load_profile(), name, req.store, product)
        pin = Pin(id=product["id"], name=product["name"], anyway=req.anyway) if product else None

        def change_plan(plan: planner.WeekPlan) -> planner.WeekPlan:
            picks = {n: dict(pins) for n, pins in plan.picks.items()}
            mine = picks.setdefault(name.lower(), {})
            mine.pop(req.store, None)
            if pin and not req.remember:
                mine[req.store] = pin
            return plan.model_copy(update={"picks": {n: p for n, p in picks.items() if p}})

        def change_profile(profile: Profile, had_pick: bool) -> Profile:
            wished = profile.favourite_products
            if product and req.remember:
                wished = not_too_many(favourites.remember(wished, name, req.store, product))
            elif not product and not had_pick:
                wished = favourites.forget(wished, name, profile)
            return profile.model_copy(update={"favourite_products": wished})

        def had_pick() -> bool:
            if req.grocery:
                return req.store in one_grocery(home, req.grocery, req.plan_id)[1].pins
            return bool(plan and req.store in plan.picks.get(name.lower(), {}))

        picked = had_pick()
        if plan and comparison and comparison.lines:
            days = len(plan.dinners)
            planned = change_plan(plan) if req.line else plan
            profile = priced_for(change_profile(home.load_profile(), picked), planned)
            async with stores_for(home, key) as gw:
                comparison = await store_call(
                    basket.reprice(
                        gw, comparison, profile, req.store, days, declarations, again=req.line
                    )
                )
            if req.line and pin:
                quote = next(q for q in comparison.stores if q.store == req.store)
                line = next(ln for ln in quote.lines if ln.item == req.line)
                if line.product is None or line.product.id != pin.id:
                    if line.refused:
                        raise GlutenRefusal(line.refused)
                    why = line.favourite_note or line.note or "Varen kan ikke købes lige nu."
                    raise HTTPException(422, f"{why} Vælg en anden.")
        # The stores took a while, so the change goes into what is saved now.
        profile = change_profile(home.load_profile(), picked)
        home.storage.save_profile(profile)
        if req.line and (saved := home.storage.load_plan(plan.id)):
            home.storage.save_plan(change_plan(saved))
        if product and req.remember:
            clear_older_pins(home, profile.favourite_products[-1])
        elif req.grocery:
            book, item, _ = one_grocery(home, req.grocery, req.plan_id)
            item.pins.pop(req.store, None)
            if pin:
                item.pins[req.store] = pin
            elif known := book.regular(item.name):
                known.pins.pop(req.store, None)
            home.storage.save_groceries(book)
        if plan and comparison:
            if req.grocery:  # also when it is the same product, as they just approved it
                for quote in comparison.stores:
                    if quote.store == req.store:
                        quote.lines = [ln for ln in quote.lines if ln.grocery != req.grocery]
            async with stores_for(home, key) as gw, grocery_locks[home.id]:
                comparison = await price_groceries(home, plan, comparison, gw)
        return PickAnswer(
            comparison=comparison, favourite_products=profile.favourite_products,
            groceries=groceries_answer(home, plan),
        )  # fmt: skip

    @app.delete("/profile/favourite-products/{favourite_id}")
    async def remove_favourite(home: InHome, favourite_id: str) -> Profile:
        profile = home.load_profile()
        profile.favourite_products = [f for f in profile.favourite_products if f.id != favourite_id]
        home.storage.save_profile(profile)
        return profile

    async def with_layers(
        home: Home, offers: list[offers_mod.OfferProduct]
    ) -> list[offers_mod.OfferProduct]:
        """The offers with the number of layers, when a rule needs it."""
        profile = home.load_profile()
        products = [(o.store, o.label()) for o in offers]
        await favourites.read_pages(declarations, profile, products)
        return [
            o.model_copy(update={"layers": favourites.layers(p)})
            if favourites.is_paper(o.name) else o
            for o, (_, p) in zip(offers, products, strict=True)
        ]  # fmt: skip

    # Recipes ---------------------------------------------------------------------------------

    @app.get("/recipes")
    async def list_recipes(home: InHome) -> list[Recipe]:
        profile = home.load_profile()
        return [dish(r, profile) for r in all_recipes(home.recipes())]

    @app.get("/recipes/index", response_model=Catalog)
    async def recipe_index(home: InHome, request: Request) -> Response:
        """Every dish as a short card, by country. ``/recipes/{id}`` has the whole recipe.

        Packed, because it is big for a phone. It holds nothing secret and nothing from the
        request, so its size tells nobody anything."""
        body = catalog(home.recipes(), home.load_profile()).model_dump_json().encode()
        headers = {"Vary": "Accept-Encoding", "Cache-Control": "no-store"}
        if "gzip" in request.headers.get("accept-encoding", ""):
            body = gzip.compress(body, 6)
            headers["Content-Encoding"] = "gzip"
        return Response(body, media_type="application/json", headers=headers)

    @app.get("/recipes/sources", dependencies=[Depends(auth)])
    async def recipe_sources() -> list[choices.Source]:
        """What the household can prefer its recipes from."""
        return choices.sources()

    @app.get("/recipes/{recipe_id}")
    async def read_recipe(
        home: InHome, recipe_id: str, plan_id: str | None = None
    ) -> choices.RecipeView:
        """The household's recipe for a dish, and the others it can choose. ``plan_id``: the one
        that plan was made with."""
        plan = get_plan(home, plan_id) if plan_id else None
        recipe = find_dish(recipe_id, home.recipes(plan), home.load_profile())
        if recipe is None:
            raise HTTPException(404, "Opskriften findes ikke.")
        view = choices.view(recipe, home.load_profile())
        view.nutrition = await asyncio.to_thread(table.of, view, view.left_out)
        return view

    def keep_bought(home: Home, plan: planner.WeekPlan) -> basket.Comparison | None:
        """Put the bought products aside: the prices may be found again, and then others win."""
        comparison = home.storage.load_comparison(plan.id)
        if plan.purchase is None or comparison is None:
            return None
        store = plan.purchase.store
        quote = next((q for q in comparison.stores if q.store == store and q.ok), None)
        if quote is None:
            return None
        order = home.storage.load_orders(plan.week_start.isoformat()).get(store)
        added = order.ours() if order and order.plan_id == plan.id else None
        lines = []
        for line in quote.lines:
            found = [p for p in (line.product, *line.alternatives) if p]
            if added is not None:  # the app filled the cart: only what went in, also a swap
                found = [p for p in found if added.get(p.id)]
            if found:
                lines.append(basket.as_bought(line, found[0]))
        kept = comparison.model_copy(
            update={"stores": [quote.model_copy(update={"lines": lines})], "lines": None}
        )
        home.storage.save_bought(kept)
        return kept

    @app.get("/plans/{plan_id}/cooking/{recipe_id}")
    async def cooking(home: InHome, plan_id: str, recipe_id: str) -> CookingAnswer:
        plan, profile = get_plan(home, plan_id), home.load_profile()
        recipe = find_dish(recipe_id, home.recipes(plan), profile)
        if recipe is None:
            raise HTTPException(404, "Opskriften findes ikke.")
        view = choices.view(recipe, profile)
        answer = CookingAnswer(steps=cooking_steps.by_step(view.steps, view.ingredients))
        if plan.purchase:
            bought = home.storage.load_bought(plan.id) or keep_bought(home, plan)
            if bought and bought.stores[0].store == plan.purchase.store:
                answer.store, answer.lines = plan.purchase.store, bought.stores[0].lines
        return answer

    @app.get("/nutrition")
    async def read_nutrition(
        home: InHome, ids: str = Query("", max_length=2000), plan_id: str | None = None
    ) -> dict[str, nutrition.Nutrition]:
        """Calories per person for the dishes on the screen, at most 40."""
        plan = get_plan(home, plan_id) if plan_id else None
        profile, recipes = home.load_profile(), home.recipes(plan)
        wanted = [
            choices.view(r, profile)
            for i in list(dict.fromkeys(ids.split(",")))[:40]
            if (r := find_dish(i, recipes, profile))
        ]
        return await asyncio.to_thread(lambda: {r.id: table.of(r, r.left_out) for r in wanted})

    @app.put("/recipes/{recipe_id}/choice")
    async def choose_recipe(home: InHome, recipe_id: str, req: ChoiceRequest) -> ChoiceAnswer:
        """Another recipe for a dish. Kept for next time, and used in the plan if it is not
        bought yet."""
        recipe = choices.recipes_of(recipe_id).get(req.key)
        if recipe is None:
            raise HTTPException(404, "Opskriften findes ikke.")
        profile = home.storage.load_profile()
        try:
            planner.refuse_allergens(dish(recipe, profile), profile)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        plan = get_plan(home, req.plan_id) if req.plan_id else None
        profile.recipe_choices[recipe_id] = req.key
        home.storage.save_profile(profile)
        dishes = {d.recipe_id for d in [*plan.dinners, *plan.extras]} if plan else set()
        if plan is None or recipe_id not in dishes or not is_open(plan):
            return ChoiceAnswer(recipe_choices=profile.recipe_choices)
        plan = plan.model_copy(update={"variants": {**plan.variants, recipe_id: req.key}})
        recipes = home.recipes(plan)
        recipe = dish(recipe, home.load_profile())
        plan = planner.change_recipe(plan, recipe, home.load_profile(), extra_recipes=recipes)
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return ChoiceAnswer(recipe_choices=profile.recipe_choices, plan=plan)

    @app.post("/recipes")
    async def add_recipe(home: InHome, recipe: Recipe) -> Recipe:
        """Add our own recipe. Refused if an ingredient contains gluten."""
        bad = [
            i.shop_name for i in recipe.ingredients if classify(i.shop_name).status == "contains"
        ]
        if bad and home.load_profile().gluten_free:
            raise HTTPException(
                422, f"Indeholder gluten: {', '.join(bad)}. Brug glutenfri varianter."
            )
        if find(recipe.id) is not None:
            raise HTTPException(409, "Id'et bruges allerede af en indbygget opskrift.")
        recipe = recipe.model_copy(update={"variant": None})  # only the app's own files make those
        own = [r for r in home.storage.load_recipes() if r.id != recipe.id] + [recipe]
        home.storage.save_recipes(own)
        return recipe

    MAX_OWN = 300

    @app.post("/recipes/own/check")
    async def check_own_recipe(home: InHome, draft: OwnDraft) -> own_recipes.Checked:
        """Read a recipe written as text and check it for gluten. Saves nothing."""
        return own_recipes.check(draft, "egen-ny", home.load_profile().ordinary)

    def save_own(home: Home, draft: OwnDraft, recipe_id: str) -> Recipe:
        checked = own_recipes.check(draft, recipe_id, home.load_profile().ordinary)
        if checked.recipe is None:
            raise HTTPException(422, " ".join(checked.problems))
        others = [r for r in home.storage.load_recipes() if r.id != recipe_id]
        if len(others) >= MAX_OWN:
            raise HTTPException(422, f"Der kan højst gemmes {MAX_OWN} egne opskrifter.")
        home.storage.save_recipes([*others, checked.recipe])
        return checked.recipe

    def own_recipe(home: Home, recipe_id: str) -> Recipe:
        found = next((r for r in home.storage.load_recipes() if r.id == recipe_id), None)
        if found is None:
            raise HTTPException(404, "Opskriften findes ikke.")
        return found

    @app.post("/recipes/own")
    async def add_own_recipe(home: InHome, draft: OwnDraft) -> Recipe:
        return save_own(home, draft, f"egen-{uuid.uuid4().hex[:10]}")

    @app.put("/recipes/own/{recipe_id}")
    async def edit_own_recipe(home: InHome, recipe_id: str, draft: OwnDraft) -> Recipe:
        own_recipe(home, recipe_id)
        return save_own(home, draft, recipe_id)

    @app.delete("/recipes/own/{recipe_id}", status_code=204)
    async def delete_own_recipe(home: InHome, recipe_id: str) -> None:
        own_recipe(home, recipe_id)
        today = planner.today()
        for plan in home.storage.list_plans(lambda i: i.last_day >= today):
            used = [*plan.dinners, *plan.extras]
            if any(d.recipe_id == recipe_id and d.date >= today for d in used):
                raise HTTPException(
                    409, "Opskriften er i en madplan. Byt eller fjern den dér først."
                )
        home.storage.remove_recipe(recipe_id)

    # AI suggestions (optional) ---------------------------------------------------------------

    def the_suggester() -> ai.Suggester:
        if suggester is None:
            raise HTTPException(404, "AI er ikke slået til på serveren.")
        return suggester

    @app.get("/ai")
    async def ai_status(home: InMain) -> AiStatus:
        try:
            return AiStatus(used_percent=the_suggester().budget.used_percent())
        except ai.AiError as exc:
            raise HTTPException(503, str(exc)) from None

    @app.post("/ai/suggestions")
    async def ai_suggestions(home: InMain, request: WishRequest) -> ai.Suggestions:
        """Dishes for a free wish. Costs a little each time, so only for the household that owns
        the server. Saves nothing: the app saves a chosen recipe with ``POST /recipes/own``."""
        profile = home.load_profile()
        known = [r for r in all_recipes() if r.id not in profile.excluded_recipes]
        try:
            return await the_suggester().suggest(request.wish, profile, known)
        except ai.BudgetSpent as exc:
            raise HTTPException(429, str(exc)) from None
        except ai.AiError as exc:
            raise HTTPException(503, str(exc)) from None

    # Offers and gluten -----------------------------------------------------------------------

    @app.get("/offers")
    async def list_offers(
        home: InHome,
        category: str | None = None,
        only_gluten_free: bool = True,
        refresh: bool = False,
    ) -> dict[str, Any]:
        """This week's offers in our stores, each with a gluten verdict. They are kept for some
        hours; ``refresh`` asks the stores again, unless we just did."""
        profile = home.offer_profile()
        cats = [category] if category else None
        products, errors = await home.offers.get(profile, cats, refresh)
        if only_gluten_free:
            products = [p for p in products if p.gluten.status != "contains"]
        return {"offers": [p.model_dump(mode="json") for p in products], "errors": errors}

    def offer_status(home: Home) -> dict[str, Any]:
        stores, marks = home.offers.status(home.offer_profile())
        return {
            "stores": {s: v.model_dump(mode="json") for s, v in stores.items()}, "marks": marks,
        }  # fmt: skip

    @app.get("/offers/status")
    async def offers_status(home: InHome) -> dict[str, Any]:
        """When each store's offers were updated, and whether new ones are on their way. Asks no
        store. A mark changes when there are new offers in its group."""
        return offer_status(home)

    def with_history(home: Home, offers: list[offers_tab.TabOffer]) -> list[offers_tab.TabOffer]:
        history = main_prices if home.is_main else guest_prices
        return history.mark(offers, offers_mod.today_here())

    @app.get("/spending")
    async def spending(home: InHome) -> list[prices.Month]:
        """What they paid, or about, for the plans they marked as bought, month by month."""
        return prices.spending(home.storage, home.load_profile())

    @app.get("/offers/tab")
    async def offers_for_tab(
        home: InHome, plan_id: str | None = None, refresh: bool = False, wait: bool = True
    ) -> dict[str, Any]:
        """The food offers in the order the app shows them: what the plan needs first, then the
        largest saving. Products with gluten are left out. ``wait=false``: what we have now, while
        new ones are fetched in the background."""
        profile = home.offer_profile()
        if wait:
            products, errors = await home.offers.get(profile, refresh=refresh)
            status = offer_status(home)
        else:
            # The status goes with the offers we send: some that come while we sort these are
            # still "updating", so the app looks for them. Nothing is awaited between the lines.
            home.offers.warm(profile, asked=refresh)
            status = offer_status(home)
            products, errors = await home.offers.ready(profile)
        products = [p for p in products if p.gluten.status != "contains"]
        products += await asyncio.to_thread(offers_tab.more_for_table, goods, products, profile)
        treats = (
            await asyncio.to_thread(menus.treats, goods, products) if profile.hide_treats else set()
        )
        plan = home.storage.load_plan(plan_id) if plan_id else None
        plan = as_now(home, plan) if plan else None
        items = shopping.build(plan, home.load_profile(), home.recipes(plan)).items if plan else []
        shown = [
            o for o in with_history(home, offers_tab.food(products, items, profile))
            if (o.store, o.id) not in treats or o.section in offers_tab.ALWAYS
        ]  # fmt: skip
        offers = [p.model_dump(mode="json") for p in shown]
        return {"offers": offers, "errors": errors, **status}

    @app.get("/offers/household")
    async def household_offers(
        home: InHome, refresh: bool = False, wait: bool = True
    ) -> dict[str, Any]:
        """Soap, toilet paper and the like. On its own, so the food never waits for it."""
        ask = home.offers.get if wait else home.offers.ready
        products, errors = await ask(home.offer_profile(), offers_mod.HOME_CATEGORIES, refresh)
        products = await with_layers(home, [p for p in products if p.gluten.status != "contains"])
        shown = with_history(home, offers_tab.household(products, home.load_profile()))
        return {"offers": [p.model_dump(mode="json") for p in shown], "errors": errors}

    @app.post("/gluten/check", dependencies=[Depends(auth)])
    async def gluten_check(req: GlutenCheckRequest) -> list[GlutenCheckAnswer]:
        return [GlutenCheckAnswer(name=n, verdict=classify(n)) for n in req.names]

    # Plans -----------------------------------------------------------------------------------

    def refuse_unseen(home: Home, req: PlanRequest, start: date) -> None:
        """Another phone made a plan for these days, and this one has not shown it yet."""
        if "replaces" not in req.model_fields_set:
            return
        now = newest_from(home, start)
        if now and now.id != req.replaces:
            raise HTTPException(
                409, "Der er lige lavet en madplan for de dage på en anden telefon. Se den først."
            )

    @app.post("/plans")
    async def create_plan(home: InHome, req: PlanRequest) -> planner.WeekPlan:
        profile = home.load_profile()
        products: list[offers_mod.OfferProduct] = []
        errors: list[str] = []
        start, days, keep = req.week_start or planner.next_monday(), req.days, req.keep
        if req.store and req.store not in profile.stores:
            raise HTTPException(422, "Butikken er ikke en af jeres.")
        store = req.store or shop_store(home, newest_from(home, start))
        if profile.rules.offers_only:
            products, errors = await home.offers.get(offers_from(home, store))
        refuse_unseen(home, req, start)
        old = newest_from(home, start)
        # Begun already: only the days that are left are made. A period that is over stays whole.
        gone = max(0, (planner.today() - start).days)
        if gone:
            days = days or profile.rules.plan_days
            old_days = len(old.dinners) if old else 0
            if gone >= max(days, old_days):
                gone = 0
            else:
                days, keep = max(1, days - gone), {n - gone: r for n, r in keep.items()}
                if old_days < gone:  # no plan for the days that passed: it starts today
                    start, gone = planner.today(), 0
                    old = newest_from(home, start)
        begin = start + timedelta(days=gone)
        passed = [d for d in old.dinners if d.date < begin] if old and gone else []
        had = [d for d in passed if d.had or (old.purchase is not None and not d.skipped)]
        previous = latest_before(home, start)
        carried = planner.carry_over(previous, start, home.load_profile().gluten_free)
        right_before = previous is not None and planner.follows(previous, start)
        if right_before and previous.purchase is None and previous.left_after:
            errors = [
                *errors,
                (
                    "Indkøbet til perioden før er ikke markeret som købt, så rester derfra er ikke "
                    "regnet med."
                ),
            ]
        recipes = home.recipes(easy_food=req.easy)
        eaten = eaten_near(home, profile, start) | {d.recipe_id: d.date for d in had}
        eaten_before = planner.last_dinners(previous, begin)
        eaten_before |= {(d.date - begin).days: d.recipe_id for d in had}
        left = [  # what still keeps today. With days they had, it went with them.
            c.model_copy(update={"good_until": c.good_until - gone})
            for c in carried if c.good_until >= gone and not had
        ]  # fmt: skip
        bread = profile.rules.rye_dinners if req.rye_dinners is None else req.rye_dinners
        bread = max(0, bread - sum(rye.is_rye(d.recipe_id) for d in had))
        heat = profile.rules.ready_dinners if req.ready_dinners is None else req.ready_dinners
        heat = max(0, heat - sum(ready.is_ready(d.recipe_id) for d in had))
        meals = []
        if heat and goods and store:
            meals = await asyncio.to_thread(menus.meals, goods, profile, store)
        cold, failed = await topping_offers(home, store, products) if bread else (None, [])
        if bread and old:  # changed while the stores answered? Then what they added is kept
            refuse_unseen(home, req, req.week_start or planner.next_monday())
            old = newest_from(home, old.week_start)
        errors = list(dict.fromkeys([*errors, *failed]))
        off = old.skipped_dates() if old else set()  # they are still out that evening
        served = []
        if profile.wishes:  # so many plans that short ones also reach two weeks back
            served = planner.served_dinners(
                home.storage.periods(10, before=start), begin, planner.today()
            )
            served += [planner.Served(d.date, d.recipe_id, True) for d in had if not d.leftover]
        try:
            plan = planner.make_plan(
                profile, products, week_start=begin, madpakke=req.madpakke, carried=left,
                extra_recipes=recipes, seed=req.seed, offer_errors=errors,
                keep=keep, avoid=req.avoid, days=days,
                leftover_dinners=req.leftover_dinners,
                eaten_before=eaten_before, eaten=eaten,
                rye_dinners=bread, rye_offers=cold, usual=usual_toppings(home) if bread else None,
                served=served, away=off, ready_dinners=heat, meals=meals,
            )  # fmt: skip
            recipes += [ready.recipe_of(m) for m in [*meals, *(old.ready.values() if old else [])]]
            plan = plan.model_copy(update={"easy": req.easy})
            if passed:
                plan = planner.join_passed(old, plan, carried, profile, products, recipes)
            # Made again: what they added themselves stays.
            last = start + timedelta(days=plan.days - 1)
            kept = [e for e in old.extras if start <= e.date <= last] if old else []
            for e in list(kept):
                extra = find_dish(e.recipe_id, recipes, profile)
                if extra and (found := planner.unsuited(extra, profile)):
                    kept.remove(e)
                    plan.warnings.append(
                        f"{e.name} er taget af planen: retten har {allergy.words(found)}."
                    )
            if kept:
                plan = planner.set_extras(plan, kept, profile, recipes)
            for n, d in enumerate(plan.dinners):
                if d.date in off:
                    plan, _ = planner.set_skipped(plan, n, True, profile, recipes)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        week = start.isoformat()
        bought = any(i.bought for i in home.storage.plan_infos() if i.week_start == start)
        plan = choices.remember(plan, recipes)
        plan.store = req.store or (old.store if old else None)
        plan.offers_store = store if products else None
        home.storage.save_plan(plan)
        book = home.storage.load_groceries()
        book.begin(week, len(plan.dinners), bought)
        home.storage.save_groceries(book)
        return plan

    def shop_store(home: Home, plan: planner.WeekPlan | None) -> str | None:
        """The one store a plan is shopped in: the one they chose for it, else their preferred."""
        profile = home.load_profile()
        wanted = (plan.store if plan else None, profile.home_store)
        return next((s for s in wanted if s in profile.stores), next(iter(profile.stores), None))

    def offers_from(home: Home, store: str | None) -> Profile:
        """For the offers a plan is made from: they must be in the store they shop in."""
        profile = home.offer_profile()
        return profile.model_copy(update={"stores": [s for s in profile.stores if s == store]})

    async def topping_offers(
        home: Home, store: str | None, had: Sequence[offers_mod.OfferProduct] = ()
    ) -> tuple[list[offers_mod.OfferProduct], list[str]]:
        """What pålæg can be chosen from, with the ingredient lists read. ``had``: the plan's own
        offers, when they are at hand."""
        asked = offers_from(home, store)
        found = list(had)
        errors: list[str] = []
        for cats in (rye.CATEGORIES,) if had else (offers_mod.PLAN_CATEGORIES, rye.CATEGORIES):
            products, failed = await home.offers.get(asked, cats)
            found += products
            errors += failed
        return await rye.read_offers(declarations, found, home.load_profile()), errors

    def usual_toppings(home: Home) -> set[str]:
        goods = home.storage.load_groceries().regulars
        favourite = home.load_profile().favourite_products
        return rye.usual([*(g.query for g in goods), *(f.good for f in favourite)])

    def latest_before(home: Home, start: date) -> planner.WeekPlan | None:
        """The newest plan for the period that starts last before ``start``."""
        plan = next(iter(home.storage.periods(1, before=start)), None)
        return as_now(home, plan) if plan else None

    def newest_from(home: Home, start: date) -> planner.WeekPlan | None:
        """The plan that counts for the period from ``start``."""
        return next(iter(home.storage.list_plans(lambda i: i.week_start == start)), None)

    def eaten_near(home: Home, profile: Profile, start: date) -> dict[str, date]:
        """What they ate near ``start``. Only the plans the rule about repeats can reach."""
        reach = timedelta(days=profile.rules.repeat_after_days + MAX_DAYS)

        def near(i: PlanInfo) -> bool:
            return i.bought and start - reach <= i.last_day and i.week_start <= start + reach

        return planner.eaten_dishes(home.storage.list_plans(near), start)

    @app.get("/plans")
    async def list_plans(
        home: InHome,
        periods: Annotated[int | None, Query(ge=1, le=100)] = None,
        before: date | None = None,
    ) -> list[planner.WeekPlan]:
        """Every plan, newest first. For one period, the newest plan is the one that counts.
        ``periods``: only the plans that count, for so many periods, the latest first, and with
        ``before`` only those that start before that day. After years, all is a lot for a phone."""
        if periods is None:
            plans = home.storage.list_plans()
        else:
            plans = home.storage.periods(periods, before)
        return [as_now(home, p) for p in plans]

    @app.put("/plans/{plan_id}/purchase")
    async def mark_bought(home: InHome, plan_id: str, req: PurchaseRequest) -> planner.WeekPlan:
        """We bought it (e.g. paid at nemlig.com). Then the next plan uses what is left."""
        plan = get_plan(home, plan_id)
        if req.all_days and plan.purchase is None:
            recipes = home.recipes(plan)
            plan = planner.take_back_passed(plan, home.load_profile(), recipes)
            plan = choices.remember(plan, recipes)
        orders = home.storage.load_orders(plan.week_start.isoformat())
        store = req.store or next(iter(orders), None) or home.load_profile().home_store
        order = orders.get(store or "")
        ours = order is not None and order.plan_id == plan.id
        planner.note_goods(
            plan, order.ordinary if ours else plan.ordinary or home.load_profile().ordinary
        )
        plan.purchase = planner.Purchase(
            store=store or "ukendt", at=datetime.now().replace(microsecond=0)
        )
        home.storage.save_plan(plan)
        keep_bought(home, plan)
        remember_goods(home, plan)
        return as_now(home, plan)

    def remember_goods(home: Home, plan: planner.WeekPlan) -> None:
        """Paid for: remember when each everyday good was bought, to say when it is time again."""
        if plan.purchase is None:
            return
        week = plan.week_start.isoformat()
        book = home.storage.load_groceries()
        order = home.storage.load_orders(week).get(plan.purchase.store)
        left_out: set[str] = set()
        if order and order.plan_id == plan.id:  # the app filled the cart, so it knows what came in
            left_out = {
                g.id for g in book.items(week)
                if g.id not in order.groceries or f"{g.name} {g.quantity} stk" in order.skipped
            }  # fmt: skip
        book.note_bought(week, plan.id, plan.purchase.at.date(), left_out)
        home.storage.save_groceries(book)

    @app.delete("/plans/{plan_id}/purchase")
    async def unmark_bought(home: InHome, plan_id: str) -> planner.WeekPlan:
        plan = get_plan(home, plan_id)
        if plan.purchase is not None and plan.purchase.auto and plan.purchase.order_id:
            # Not this order, they say: the next look must not find it again.
            orders = home.storage.load_orders(plan.week_start.isoformat())
            if order := orders.get(plan.purchase.store):
                known = [*(order.known_orders or []), plan.purchase.order_id]
                home.storage.save_order(order.model_copy(update={"known_orders": known}))
        plan.purchase = None
        home.storage.forget_bought(plan.id)
        if plan.sent:  # they have just answered, so do not ask at once
            plan.sent = plan.sent.model_copy(update={"later": datetime.now(UTC)})
        home.storage.save_plan(plan)
        book = home.storage.load_groceries()
        book.forget_bought(plan.id)
        home.storage.save_groceries(book)
        return as_now(home, plan)

    @app.post("/plans/{plan_id}/purchase/check")
    async def check_bought(home: InMain, plan_id: str) -> planner.WeekPlan:
        """Look in the store's order history (read only) for an order placed after the app filled
        the cart. Found: the week counts as bought. Never places or changes an order."""
        plan = get_plan(home, plan_id)
        if plan.purchase is not None:
            return plan
        for order in home.storage.load_orders(plan.week_start.isoformat()).values():
            if order.plan_id == plan.id and await note_purchase(home, plan, order):
                break
        return as_now(home, plan)

    async def note_purchase(
        home: Home, plan: planner.WeekPlan, order: basket.CartOrder
    ) -> planner.Purchase | None:
        if order.store not in ("nemlig", "bilkatogo"):
            return None
        if not any(order.added.values()):  # all of it left the cart before a later order
            return None
        found = await find_order(home, order)
        if found:
            plan.purchase = found
            fresh = get_plan(home, plan.id)  # it may have been changed while the store answered
            fresh.purchase = found
            planner.note_goods(plan, order.ordinary)
            planner.note_goods(fresh, order.ordinary)
            home.storage.save_plan(fresh)
            keep_bought(home, fresh)
            remember_goods(home, fresh)
        return found

    async def note_purchases(home: Home, store: str, but: str | None = None) -> None:
        """Already paid? Note it before what we know about the store's cart changes."""
        if not home.is_main:
            return
        filled = home.storage.filled_plans(store)
        for plan in home.storage.list_plans(lambda i: not i.bought and i.id in filled):
            if plan.id == but:  # they chose to fill this one again
                continue
            order = home.storage.load_orders(plan.week_start.isoformat()).get(store)
            if plan.purchase is None and order is not None and order.plan_id == plan.id:
                await note_purchase(home, plan, order)

    async def order_ids(gw: st.StoreGateway, store: str) -> list[str] | None:
        """The ids of the latest orders in a store (read only). None if we cannot tell."""
        if store not in ("nemlig", "bilkatogo"):
            return None
        try:
            data = await gw.call("get_orders", {"store": store, "limit": 5})
        except st.StoreError:
            return None
        return [str(o.get("id")) for o in data.get("orders") or []]

    async def find_order(home: Home, order: basket.CartOrder) -> planner.Purchase | None:
        try:
            data = await home.gw.call("get_orders", {"store": order.store, "limit": 5})
        except st.StoreError:
            return None
        filled = _when(order.filled_at)
        for o in data.get("orders") or []:
            oid = str(o.get("id") or "")
            if not filled or "annull" in str(o.get("status", "")).lower():
                continue
            if order.known_orders is not None and oid in order.known_orders:
                continue
            placed = _when(o.get("placed_at"))
            # nemlig does not say when an order was placed. Then a new order is one we did not
            # know when the cart was filled, with the delivery still ahead at that time. Without
            # the list of known orders, an old order for a later delivery could look new: then
            # we do not guess, and "Jeg har købt" is the way.
            delivery = _when(o.get("delivery_start"))
            if placed:
                new = placed >= filled - timedelta(minutes=10)
            else:
                new = order.known_orders is not None and delivery is not None and delivery > filled
            if new:
                return planner.Purchase(
                    store=order.store, at=placed or datetime.now().replace(microsecond=0),
                    auto=True, order_id=oid,
                    delivery=danish_day(str(o["delivery_start"])) if delivery else None,
                    total=str(o.get("total")) if o.get("total") is not None else None,
                )  # fmt: skip
        return None

    @app.get("/plans/{plan_id}")
    async def read_plan(home: InHome, plan_id: str) -> planner.WeekPlan:
        return get_plan(home, plan_id)

    @app.get("/plans/{plan_id}/dinners/{day}/suggestions")
    async def suggestions(home: InHome, plan_id: str, day: int) -> list[planner.Suggestion]:
        """Dishes to choose between instead of that day's, from offers in the store they shop in."""
        plan = plan_to_change(home, plan_id, day)
        refuse_skipped(plan.dinners[day])
        found = (await home.offers.get(offers_from(home, shop_store(home, plan))))[0]
        profile = home.load_profile()
        before = planner.last_dinners(latest_before(home, plan.week_start), plan.week_start)
        return planner.suggest_dinners(
            plan, day, profile, found, extra_recipes=home.recipes(plan), eaten_before=before,
            eaten=eaten_near(home, profile, plan.week_start),
        )  # fmt: skip

    @app.post("/plans/{plan_id}/dinners/{day}/swap")
    async def swap(home: InHome, plan_id: str, day: int, req: SwapRequest) -> planner.WeekPlan:
        """Swap one dinner. ``day`` counts from the plan's first day (0)."""
        plan = plan_to_change(home, plan_id, day, req.was)
        refuse_skipped(plan.dinners[day])
        bread = rye.is_rye(plan.dinners[day].recipe_id) if req.rye is None else req.rye
        bread = bread and not req.recipe_id and not req.ready
        was = plan.dinners[day].recipe_id
        store = shop_store(home, plan)
        if bread:
            found = (await topping_offers(home, store))[0]
        else:
            found = (await home.offers.get(offers_from(home, store)))[0]
        # The stores took a while, so the change goes into the plan as it is now.
        plan = plan_to_change(home, plan_id, day, was)
        refuse_skipped(plan.dinners[day])
        profile = home.load_profile()
        recipes = home.recipes(plan)
        wanted = req.recipe_id
        if req.ready:
            meal = ready.recipe_of(ready_meal(profile, req.ready))
            recipes, wanted = [meal, *recipes], meal.id
        try:
            plan = planner.swap_dinner(
                plan,
                day,
                profile,
                found,
                usual=usual_toppings(home) if bread else None,
                to_rye=req.rye,
                extra_recipes=recipes,
                recipe_id=wanted,
                eaten_before=planner.last_dinners(
                    latest_before(home, plan.week_start), plan.week_start
                ),
                eaten=eaten_near(home, profile, plan.week_start),
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    def ready_meal(profile: Profile, wanted: ReadyChoice) -> ReadyMeal:
        """The ready meal they chose under Færdigretter, from the night's goods and nowhere else.
        One with gluten or their allergens is refused here too."""
        if wanted.store not in profile.stores:
            raise HTTPException(422, "Butikken er ikke valgt under Indstillinger.")
        meal = goods and menus.one_meal(goods, profile, wanted.store, wanted.id)
        if not meal:
            raise HTTPException(422, "Den færdigret kan ikke vælges. Vælg en anden.")
        return meal

    @app.post("/plans/{plan_id}/extras")
    async def add_extra(home: InHome, plan_id: str, req: ExtraRequest) -> planner.WeekPlan:
        """Add a dessert or one more dish on a day, next to the dinner."""
        plan = plan_to_change(home, plan_id, req.day)
        refuse_skipped(plan.dinners[req.day])
        recipes = home.recipes(plan)
        recipe = find_dish(req.recipe_id, recipes, home.load_profile())
        if recipe is None:
            raise HTTPException(404, "Opskriften findes ikke.")
        try:
            new = planner.new_extra(
                recipe, plan.dinners[req.day].date, req.portions or plan.portions,
                home.load_profile(),
            )  # fmt: skip
            plan = planner.set_extras(plan, [*plan.extras, new], home.load_profile(), recipes)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    @app.delete("/plans/{plan_id}/extras/{extra_id}")
    async def remove_extra(home: InHome, plan_id: str, extra_id: str) -> planner.WeekPlan:
        plan = plan_to_change(home, plan_id)
        left = [e for e in plan.extras if e.id != extra_id]
        recipes = home.recipes(plan)
        plan = planner.set_extras(plan, left, home.load_profile(), recipes)
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    @app.put("/plans/{plan_id}/extras/{extra_id}/portions")
    async def extra_portions(
        home: InHome, plan_id: str, extra_id: str, req: PortionsRequest
    ) -> planner.WeekPlan:
        plan = plan_to_change(home, plan_id)
        if all(e.id != extra_id for e in plan.extras):
            raise HTTPException(404, "Retten er ikke i planen mere.")
        extras = [
            e.model_copy(update={"portions": float(req.portions)}) if e.id == extra_id else e
            for e in plan.extras
        ]
        recipes = home.recipes(plan)
        plan = planner.set_extras(plan, extras, home.load_profile(), recipes)
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    @app.put("/plans/{plan_id}/dinners/{day}/portions")
    async def dinner_portions(
        home: InHome, plan_id: str, day: int, req: PortionsRequest
    ) -> planner.WeekPlan:
        """How many eat that evening. The shopping list follows, but never a filled cart."""
        plan = plan_to_change(home, plan_id, day, req.was)
        refuse_skipped(plan.dinners[day])
        recipes = home.recipes(plan)
        try:
            plan = planner.set_portions(plan, day, req.portions, home.load_profile(), recipes)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    @app.put("/plans/{plan_id}/ingredients")
    async def tick_ingredient(
        home: InHome, plan_id: str, req: IngredientRequest
    ) -> planner.WeekPlan:
        """Buy an ingredient for a dish, or leave it out as they have it at home."""
        plan = plan_to_change(home, plan_id)
        if plan.purchase:
            raise HTTPException(422, "Indkøbet er allerede købt.")
        recipes = home.recipes(plan)
        try:
            plan = planner.set_ticked(
                plan, req.recipe_id, req.name, req.on, home.load_profile(), recipes
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    @app.put("/plans/{plan_id}/counts")
    async def choose_count(home: InHome, plan_id: str, req: CountRequest) -> basket.Comparison:
        """Buy this many of a product for the plan. It holds when the prices are fetched again.
        The app's own number takes the choice away, and the app counts again."""
        async with grocery_locks[home.id]:
            plan = plan_to_change(home, plan_id)
            if plan.purchase:
                raise HTTPException(422, "Indkøbet er allerede købt.")
            comparison = current_comparison(home, plan)
            quote = (
                next((q for q in comparison.stores if q.store == req.store), None)
                if comparison
                else None
            )
            line = (
                next((x for x in quote.lines if x.item == req.line and not x.grocery), None)
                if quote
                else None
            )
            if comparison is None or line is None or line.product is None:
                raise HTTPException(409, "Indkøbslisten er ændret. Hent priserne igen først.")
            p = line.product
            counts = {n: dict(c) for n, c in plan.counts.items()}
            mine = counts.setdefault(req.line, {})
            mine[req.store] = req.quantity
            if req.quantity == (p.planned.quantity if p.planned else p.quantity):
                del mine[req.store]
            counts = {n: c for n, c in counts.items() if c}
            profile = basket.for_days(home.load_profile(), len(plan.dinners))
            comparison = basket.recount(comparison, counts, profile)
            home.storage.save_plan(plan.model_copy(update={"counts": counts}))
            home.storage.save_comparison(comparison)
            return comparison

    @app.put("/plans/{plan_id}/dinners/{day}/skipped")
    async def skip(home: InHome, plan_id: str, day: int, req: SkipRequest) -> SkipAnswer:
        """Leave a day out of the plan and the shopping, or take it in again. Never touches a cart
        that is filled: the app then says that the plan has changed."""
        plan = plan_to_change(home, plan_id, day, req.was)
        if plan.dinners[day].passed and plan.purchase is None and not req.skipped:
            raise HTTPException(422, "Dagen er gået.")
        recipes = home.recipes(plan)
        plan, notes = planner.set_skipped(plan, day, req.skipped, home.load_profile(), recipes)
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return SkipAnswer(plan=plan, notes=notes)

    @app.put("/plans/{plan_id}/dinners/{day}/leftovers")
    async def leftovers(
        home: InHome, plan_id: str, day: int, req: LeftoversRequest
    ) -> planner.WeekPlan:
        """Cook double on ``day`` so the next day is leftovers, or give the next day a new dish."""
        plan = plan_to_change(home, plan_id, day, req.was)
        recipes = home.recipes(plan)
        try:
            plan = planner.set_leftovers(
                plan, day, req.on, home.load_profile(), extra_recipes=recipes
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        plan = choices.remember(plan, recipes)
        home.storage.save_plan(plan)
        return plan

    @app.put("/plans/{plan_id}/store")
    async def choose_store(home: InHome, plan_id: str, req: StoreChoice) -> dict[str, bool]:
        """Where they shop for this plan: the same on every phone in the household."""
        get_plan(home, plan_id)
        if req.store not in home.load_profile().stores:
            raise HTTPException(422, "Butikken er ikke en af jeres.")
        if plan := home.storage.load_plan(plan_id):
            home.storage.save_plan(plan.model_copy(update={"store": req.store}))
        return {"ok": True}

    @app.put("/plans/{plan_id}/sent")
    async def sent_to_store(home: InHome, plan_id: str, req: SentRequest) -> planner.WeekPlan:
        """They go to the store to pay, or say that they have not bought yet. The whole household
        shares the question and the answer. It never marks anything as bought."""
        get_plan(home, plan_id)
        plan = home.storage.load_plan(plan_id)
        if plan.purchase is None:
            now = datetime.now(UTC).replace(microsecond=0)
            if req.store:
                plan.sent = planner.Sent(store=req.store, at=now)
            elif req.later and plan.sent:
                plan.sent = plan.sent.model_copy(update={"later": now})
            home.storage.save_plan(plan)
        return get_plan(home, plan_id)

    @app.post("/plans/{plan_id}/cart/empty")
    async def empty_app_cart(home: InHome, plan_id: str) -> EmptiedAnswer:
        """Nothing is bought for the plan any more. The dishes stay, and no store is asked: the app
        empties the store's cart first, so it never looks empty here while it is full there."""
        async with grocery_locks[home.id]:
            plan = plan_to_change(home, plan_id)
            if plan.purchase:
                raise HTTPException(422, "Indkøbet er allerede købt.")
            comparison = current_comparison(home, plan)
            plan = plan.model_copy(update={"emptied": True, "sent": None})
            home.storage.save_plan(plan)
            book = home.storage.load_groceries()
            gone = book.take_all_off(week_of(plan))
            home.storage.save_groceries(book)
            if comparison:
                profile = basket.for_days(home.load_profile(), len(plan.dinners))
                home.storage.save_comparison(basket.only_goods(comparison, profile, goods=False))
        return EmptiedAnswer(plan=plan, goods=gone)

    @app.post("/plans/{plan_id}/cart/restore")
    async def restore_app_cart(
        home: InHome, plan_id: str, req: CartBackRequest
    ) -> planner.WeekPlan:
        """Buy for the dishes again. ``goods``: also the everyday goods that were taken off."""
        plan = plan_to_change(home, plan_id).model_copy(update={"emptied": False})
        home.storage.save_plan(plan)
        book = home.storage.load_groceries()
        for grocery_id in req.goods:
            book.put_back(week_of(plan), grocery_id)
        home.storage.save_groceries(book)
        return plan

    @app.get("/household/now")
    async def household_now(home: InHome, plan_id: str | None = None) -> HouseholdNow:
        """The phones ask while the app is open, and fetch only what somebody has changed."""
        return HouseholdNow(**home.storage.marks(plan_id, planner.today()))

    @app.get("/plans/{plan_id}/shopping-list")
    async def shopping_list(home: InHome, plan_id: str) -> dict[str, Any]:
        plan = get_plan(home, plan_id)
        result = shopping.build(plan, home.load_profile(), home.recipes(plan))
        return {**result.model_dump(mode="json"), "lines": result.lines}

    @app.get("/plans/{plan_id}/ticks")
    async def ticks(home: InHome, plan_id: str) -> Ticks:
        """What the household has ticked on the shopping list. The phones ask every few seconds
        while the list is open."""
        get_plan(home, plan_id)
        return Ticks(items=home.storage.ticks(plan_id), goods=home.storage.goods_mark())

    @app.put("/plans/{plan_id}/ticks")
    async def tick(home: InHome, plan_id: str, req: TicksRequest) -> Ticks:
        get_plan(home, plan_id)
        items = home.storage.tick(plan_id, req.changes)
        return Ticks(items=items, goods=home.storage.goods_mark())

    @app.post("/plans/{plan_id}/compare")
    async def compare(
        home: InHome, plan_id: str, key: StoreKey = None, again: bool = False
    ) -> basket.Comparison:
        """Price the list in every store. Respects stock and gluten. Saved for checkout. What the
        stores answered within the last half hour is not asked for again, unless ``again``."""
        memory = stock[home.id]
        if again:
            memory.forget()
        plan = get_plan(home, plan_id)
        profile = home.load_profile()
        if plan.purchase and home.storage.load_bought(plan.id) is None:
            keep_bought(home, plan)  # bought before this was kept: before new prices are saved
        # After "Tøm kurven" the dishes are still priced: the stores' fees come with the answer.
        full = plan.model_copy(update={"emptied": False})
        items = shopping.build(full, profile, home.recipes(plan))
        async with stores_for(home, key) as gw:
            comparison = await store_call(
                basket.compare(
                    gw, items, priced_for(profile, plan), len(plan.dinners), declarations, memory
                )
            )
            if plan.emptied:
                comparison = basket.only_goods(
                    comparison, basket.for_days(profile, len(plan.dinners))
                )
            async with grocery_locks[home.id]:
                if outdated_look(home, plan_id, profile, comparison):
                    raise HTTPException(409, "Listen blev ændret imens. Hent priserne igen.")
                if not again:
                    groceries.still_fresh(comparison, home.storage.load_comparison(plan_id))
                return await price_groceries(home, plan, comparison, gw)

    @app.get("/plans/{plan_id}/organic")
    async def organic_price(
        home: InHome, plan_id: str, store: StoreName
    ) -> organic.OrganicCart | None:
        """The cart's price in one store with and without øko, and the other version of each
        product. Asks no store."""
        plan = get_plan(home, plan_id)
        comparison = current_comparison(home, plan)
        quote = next(
            (q for q in (comparison.stores if comparison else []) if q.store == store), None
        )
        if goods is None or quote is None or not quote.ok or store not in goods.fetched():
            return None
        profile = priced_for(home.load_profile(), plan)
        return await asyncio.to_thread(organic.cart, goods, quote, profile)

    @app.post("/plans/{plan_id}/organic")
    async def choose_organic(home: InHome, plan_id: str, req: OrganicRequest) -> PickAnswer:
        """Change every product to its organic version, or back, for this shopping only. The stock
        is checked the next time the prices are fetched, and by the store when the cart is filled."""
        plan = plan_to_change(home, plan_id)
        if plan.purchase:
            raise HTTPException(422, "Indkøbet er allerede købt.")
        if goods is None:
            raise HTTPException(422, "Varerne er ikke hentet endnu. Det sker om natten.")
        async with grocery_locks[home.id]:
            comparison = current_comparison(home, plan)
            if comparison is None or not any(
                q.store == req.store and q.ok for q in comparison.stores
            ):
                raise HTTPException(409, "Hent priserne igen først.")
            profile = priced_for(home.load_profile(), plan)
            chosen = await asyncio.to_thread(
                organic.switch, goods, comparison, req.store, profile, req.organic
            )
            plan = get_plan(home, plan_id)  # the newest, as this took a moment
            picks = {n: dict(pins) for n, pins in plan.picks.items()}
            book = home.storage.load_groceries()
            items = {g.id: g for g in book.items(week_of(plan))}
            for item, (grocery, pin) in chosen.items():
                if grocery is None:
                    picks.setdefault(basket.item_name(item).lower(), {})[req.store] = pin
                elif grocery in items:
                    items[grocery].pins[req.store] = pin
            plan = plan.model_copy(update={"picks": picks})
            home.storage.save_plan(plan)
            home.storage.save_groceries(book)
            profile = basket.for_days(priced_for(home.load_profile(), plan), len(plan.dinners))
            for quote in comparison.stores:
                for ln in quote.lines:
                    if ln.item in chosen and not ln.grocery:
                        name = basket.item_name(ln.item)
                        ln.favourite_key = favourites.key_for(name, profile)
                    elif ln.grocery in items and quote.store == req.store:
                        ln.grocery_key = groceries._line_key(
                            items[ln.grocery], quote.store, profile
                        )
            settled = basket.recount(comparison, plan.counts, profile)
            home.storage.save_comparison(settled)
        return PickAnswer(
            comparison=settled, favourite_products=profile.favourite_products,
            groceries=groceries_answer(home, plan),
        )  # fmt: skip

    @app.get("/plans/{plan_id}/night-prices")
    async def read_night_prices(
        home: InHome, plan_id: str, store: StoreName | None = None
    ) -> night_prices.NightPrices:
        """A first look at the prices, from the night's products, while ``compare`` asks the
        stores. ``store``: only there, for the products in an open dish. Not saved: a cart is only filled from what the stores answer."""
        if goods is None:
            return night_prices.NightPrices()
        plan, profile = get_plan(home, plan_id), home.load_profile()
        items = shopping.build(plan, profile, home.recipes(plan))
        return await asyncio.to_thread(
            night_prices.prices,
            goods,
            items,
            priced_for(profile, plan),
            len(plan.dinners),
            store,
            plan.counts,
        )

    def outdated_look(home: Home, plan_id: str, asked: Profile, found: basket.Comparison) -> bool:
        """The stores take up to a minute, and the app can be used meanwhile. Prices for what the
        household had before must not replace what they chose since."""
        plan, now = get_plan(home, plan_id), home.load_profile()
        return plan.purchase is None and (
            now.stores != asked.stores
            or now.blocked_products != asked.blocked_products
            or shopping.build(plan, now, home.recipes(plan)).lines != found.lines
            or basket.rules_changed(found, priced_for(now, plan))
        )

    def priced_for(profile: Profile, plan: planner.WeekPlan) -> Profile:
        """With what they picked for this plan only."""
        return profile.model_copy(update={"picks": plan.picks})

    grocery_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
    stock: dict[str, StockMemory] = defaultdict(StockMemory)  # one for each household

    async def price_groceries(
        home: Home, plan: planner.WeekPlan, comparison: basket.Comparison, gw: st.StoreGateway
    ) -> basket.Comparison:
        """Everyday goods in the comparison, as they are on the list now. Saves it."""
        profile = basket.for_days(home.load_profile(), len(plan.dinners))
        items = home.storage.load_groceries().items(plan.week_start.isoformat())
        comparison = await groceries.price_in(gw, comparison, items, profile, declarations)
        if goods and profile.organic:
            comparison = await asyncio.to_thread(organic.prefer, goods, comparison, items, profile)
        # Read now: they may have changed a number while the stores were asked.
        counts = (home.storage.load_plan(plan.id) or plan).counts
        comparison = basket.recount(comparison, counts, profile)
        home.storage.save_comparison(comparison)
        return comparison

    def current_comparison(home: Home, plan: planner.WeekPlan) -> basket.Comparison | None:
        """The saved prices, unless the shopping list has changed since (e.g. a dish was swapped)."""
        comparison = home.storage.load_comparison(plan.id)
        if comparison is None or (
            plan.purchase is None
            and basket.rules_changed(comparison, priced_for(home.load_profile(), plan))
        ):
            return None
        items = shopping.build(plan, home.load_profile(), home.recipes(plan))
        if comparison.lines is None:  # saved before the list was
            priced = {
                ln.item for q in comparison.stores if q.ok for ln in q.lines if not ln.grocery
            }
            return comparison if priced == set(items.lines) else None
        return comparison if comparison.lines == items.lines else None

    # Everyday goods --------------------------------------------------------------------------

    def is_open(plan: planner.WeekPlan) -> bool:
        last = plan.week_start + timedelta(days=max(1, len(plan.dinners)) - 1)
        return plan.purchase is None and last >= planner.today()

    def newest_plans(home: Home) -> list[planner.WeekPlan]:
        """The plan that counts for each period that may still run, first period first."""
        recent = planner.today() - timedelta(days=MAX_DAYS)
        newest: dict[date, planner.WeekPlan] = {}
        for plan in home.storage.list_plans(lambda i: i.week_start > recent):
            newest.setdefault(plan.week_start, plan)
        return [as_now(home, newest[start]) for start in sorted(newest)]

    def shopping_plan(home: Home, plan_id: str | None) -> planner.WeekPlan | None:
        """The plan new goods go with: the shown one, else the next that is not bought yet.
        None: they wait for the next plan."""
        shown = get_plan(home, plan_id) if plan_id else None
        if shown and is_open(shown):
            return shown
        after = shown.week_start if shown else date.min
        return next((p for p in newest_plans(home) if is_open(p) and p.week_start > after), None)

    def week_of(plan: planner.WeekPlan | None) -> str | None:
        return plan.week_start.isoformat() if plan else None

    def groceries_answer(home: Home, plan: planner.WeekPlan | None) -> GroceriesAnswer:
        book = home.storage.load_groceries()
        items = book.items(week_of(plan))
        plan_items = (
            shopping.build(plan, home.load_profile(), home.recipes(plan)).items
            if plan and (items or book.regulars)
            else []
        )
        shown = []
        for item in items:
            also = groceries.in_the_plan(item, plan_items)
            shown.append(GroceryView(
                **item.model_dump(), gluten=groceries.rate_name(item.query, home.load_profile()),
                in_plan=PlanLine(name=also.name, line=also.line, used_in=also.used_in)
                if also else None,
            ))  # fmt: skip
        outdated = False
        if plan:
            orders = home.storage.load_orders(plan.week_start.isoformat()).values()
            filled = [o for o in orders if o.plan_id == plan.id]
            if filled:
                order = max(filled, key=lambda o: o.filled_at)
                outdated = order.groceries != groceries.signature(
                    items, order.store, home.load_profile()
                )
        return GroceriesAnswer(
            plan_id=plan.id if plan else None, week_start=plan.week_start if plan else None,
            items=shown, regulars=book.regulars,
            cart_outdated=outdated,
        )  # fmt: skip

    def refuse_gluten(home: Home, product: ChosenGood) -> None:
        """On what the app says of it, and the night's ingredient list. The store's own answer is
        checked again before the cart."""
        said = product.model_dump(include={"id", "name", "size", "brand", "category"})
        if goods:
            [said] = goods.with_lists(product.store, [said])
        verdict = groceries.rate(product.store, said, home.load_profile())
        if verdict and verdict.status == "contains":
            raise GlutenRefusal(basket.refused(product.store, said, verdict))

    @app.get("/groceries")
    async def read_groceries(home: InHome, plan_id: str | None = None) -> GroceriesAnswer:
        """Everyday goods for the plan's shopping, and what they have bought before."""
        return groceries_answer(home, shopping_plan(home, plan_id))

    @app.post("/groceries")
    async def add_grocery(home: InHome, req: GroceryRequest) -> GroceriesAnswer:
        """Add a good by name, or one exact product. Asks no store: see ``/groceries/prices``."""
        plan = shopping_plan(home, req.plan_id)
        book = home.storage.load_groceries()
        if len(book.items(week_of(plan))) >= groceries.MAX_ITEMS:
            raise HTTPException(422, "Listen er fuld.")
        name = " ".join(req.name.split())
        if not name:
            raise HTTPException(422, "Skriv, hvad I vil købe.")
        if word := omit.found_in(name, home.load_profile().omitted()):
            raise HTTPException(422, groceries.never_text(word))
        pins = {}
        if req.with_gluten and not home.load_profile().ordinary:
            product = req.product and req.product.model_dump(exclude={"store"})
            if not product or not groceries.beer_with_gluten(product, home.load_profile()):
                raise HTTPException(422, "Kun øl kan vælges med gluten.")
            book.add(week_of(plan), groceries.Grocery(
                name=name[: 60 - len(groceries.WITH_GLUTEN)] + groceries.WITH_GLUTEN,
                query=(req.query or name)[:60], quantity=req.quantity, with_gluten=True,
                drink=req.drink,
                pins={req.product.store: groceries.Pin(id=req.product.id, name=req.product.name)},
            ))  # fmt: skip
            home.storage.save_groceries(book)
            return groceries_answer(home, plan)
        if req.product:
            refuse_gluten(home, req.product)
            pins = {req.product.store: groceries.Pin(id=req.product.id, name=req.product.name)}
            if req.apart:
                name = book.free_name(week_of(plan), name, req.product.store, req.product.id)
        known = book.regular(name[:60])
        if known:
            pins = {**known.pins, **pins}
        book.add(week_of(plan), groceries.Grocery(
            name=name[:60], query=known.query if known else req.query or groceries.short_query(name)[:60],
            quantity=req.quantity, pins=pins, drink=req.drink or (known.drink if known else None),
        ))  # fmt: skip
        forget_pins(book.regular(name[:60]), home.load_profile())
        home.storage.save_groceries(book)
        return groceries_answer(home, plan)

    def forget_pins(known: groceries.Regular | None, profile: Profile) -> None:
        """Another product than the favourite is for this time only, not for the next."""
        wish = favourites.wish_for(known.query, profile) if known else None
        if wish and wish.likes:
            known.pins = {}

    @app.get("/groceries/search")
    async def search_groceries(
        home: InHome,
        q: Annotated[str, Query(min_length=2, max_length=60)],
        store: StoreName | None = None,
        key: StoreKey = None,
    ) -> groceries.SearchAnswer:
        """Products to choose from in our stores. Those with gluten are left out. The night's
        products answer at once; a store that is not among them is asked itself."""
        profile = home.load_profile()
        stores = [s for s in profile.stores if store is None or s == store]
        q = " ".join(q.split())
        ready, answer = await from_the_night(profile, q, stores)
        if left := [s for s in stores if s not in ready]:
            async with stores_for(home, key) as gw:
                live = await groceries.search(gw, q, left, profile, declarations)
            answer.products += live.products
            answer.hidden += live.hidden
            answer.failed = live.failed
            groceries.sort_found(answer.products, q)
        return answer

    @app.get("/substitutes")
    async def find_substitutes(
        home: InHome,
        store: StoreName,
        plan_id: str,
        line: Annotated[str | None, Query(max_length=200)] = None,
        grocery: Annotated[str | None, Query(max_length=40)] = None,
        key: StoreKey = None,
    ) -> list[groceries.Found]:
        """Near kinds of what the store has sold out, checked for gluten. Changes nothing: what
        they choose is looked up and checked again in ``/picks``."""
        profile = home.load_profile()
        comparison = current_comparison(home, get_plan(home, plan_id))
        quote = (
            next((q for q in comparison.stores if q.store == store), None) if comparison else None
        )
        sold_out = next(
            (ln for ln in quote.lines if ln.status == "mangler"
             and (ln.grocery == grocery if grocery else ln.item == line)), None,
        ) if quote else None  # fmt: skip
        if (
            sold_out is None
        ):  # only for what is missing, so nobody can use it to ask the stores a lot
            raise HTTPException(404, "Varen mangler ikke i butikken.")
        shown: dict[str, groceries.Found] = {}
        for wanted in substitutes.near(basket.item_name(sold_out.item)):
            if len(shown) >= substitutes.SHOWN:
                break
            if omit.found_in(wanted, [*profile.omitted(), *profile.all_dislikes()]):
                continue
            ready, answer = await from_the_night(profile, wanted, [store])
            if not ready:
                async with stores_for(home, key) as gw:
                    answer = await groceries.search(gw, wanted, [store], profile, declarations)
            for f in substitutes.pick_out(wanted, answer.products):
                shown.setdefault(f.id, f)
                break  # one of each kind
        return list(shown.values())

    async def from_the_night(
        profile: Profile, q: str, stores: list[str]
    ) -> tuple[list[str], groceries.SearchAnswer]:
        """The stores we have products from last night, and what they have for the words."""
        answer = groceries.SearchAnswer()
        if goods is None:
            return [], answer
        now = time.time()
        fetched = await asyncio.to_thread(goods.fetched)
        ready = [s for s in stores if now - fetched.get(s, 0) < FRESH]
        for one in ready:
            found = await asyncio.to_thread(shelves.browse, goods, profile, q, one)
            answer.products += await asyncio.to_thread(with_pictures, found.products)
            answer.hidden += found.hidden
        groceries.sort_found(answer.products, q)
        return ready, answer

    # Every product in the stores (see night.py) ---------------------------------------------

    def with_pictures(products: list[groceries.Found]) -> list[groceries.Found]:
        if goods and photos:
            for store in {p.store for p in products}:
                here = [p for p in products if p.store == store]
                links = goods.links(store, [p.id for p in here])
                for p in here:
                    p.picture = photos.address(store, p.id, links.get(p.id))
        return products

    @app.get("/products")
    async def all_products(
        home: InHome,
        q: Annotated[str, Query(max_length=60)] = "",
        store: StoreName | None = None,
        section: Annotated[str | None, Query(max_length=40)] = None,
        offers: bool = False,
        bulk: bool = False,
        sure: bool = False,
        offset: Annotated[int, Query(ge=0, le=shelves.MOST_WALKED)] = 0,
    ) -> shelves.Shelf:
        """Search every product in our stores, or walk along an aisle. Asks no store."""
        if goods is None:
            return shelves.Shelf()
        found = await asyncio.to_thread(
            shelves.browse, goods, home.load_profile(), " ".join(q.split()), store, section,
            offers, sure, offset, bulk,
        )  # fmt: skip
        await asyncio.to_thread(with_pictures, found.products)
        return found

    @app.get("/products/{store}/{product_id}")
    async def one_product(home: InHome, store: StoreName, product_id: ProductId) -> ProductPage:
        """One product with its ingredient list. The store is only asked when the night has not
        read the list, or it is too old."""
        profile = home.load_profile()
        if store not in profile.stores:
            raise HTTPException(422, "Butikken er ikke valgt under Indstillinger.")
        p = goods and (await asyncio.to_thread(goods.get, store, [product_id])).get(product_id)
        if not p:
            raise HTTPException(404, "Varen er ikke i butikkens udvalg mere.")
        if groceries.rate(store, p, profile) is not None and not p.get("checked"):
            p.pop("declaration", None)
            await add_to(declarations, store, [p])
            again = await asyncio.to_thread(goods.get, store, [product_id])
            p["checked"] = again.get(product_id, {}).get("checked")
        found = groceries.as_found(store, p, profile, groceries.rate(store, p, profile))
        with_pictures([found])
        return ProductPage(**found.model_dump(), declaration=p.get("declaration") or None)

    @app.get("/products/{store}/{product_id}/declaration")
    async def product_declaration(
        home: InHome, store: StoreName, product_id: Annotated[str, PathParam(max_length=80)]
    ) -> dict[str, str | None]:
        """Only the ingredient list, for a product anywhere in the app. The store is only asked
        when the night has not read it."""
        if store not in home.load_profile().stores:
            raise HTTPException(422, "Butikken er ikke valgt under Indstillinger.")
        if not re.fullmatch(r"[0-9]{1,12}", product_id):  # only the demo has others
            return {"declaration": None}
        p = goods and (await asyncio.to_thread(goods.get, store, [product_id])).get(product_id)
        p = p or {"id": product_id}
        if not p.get("checked"):
            p.pop("declaration", None)
            await add_to(declarations, store, [p])
        return {"declaration": p.get("declaration") or None}

    @app.get("/product-pictures")
    async def product_pictures(
        home: InHome, keys: Annotated[str, Query(max_length=4000)]
    ) -> dict[str, str]:
        """{"store:id": where its picture is}, for those that have one."""
        if goods is None or photos is None:
            return {}
        asked: dict[str, list[str]] = {}
        for key in keys.split(",")[:120]:
            store, _, pid = key.partition(":")
            asked.setdefault(store, []).append(pid)
        return {
            f"{store}:{pid}": address
            for store, ids in asked.items()
            for pid, link in (await asyncio.to_thread(goods.links, store, ids)).items()
            if (address := photos.address(store, pid, link))
        }

    @app.get("/pictures/{store}/{product_id}/{signature}.webp", include_in_schema=False)
    async def picture(store: StoreName, product_id: ProductId, signature: str) -> Response:
        """No login here, as a browser sends none for a picture. The signature is the proof that a
        logged-in household was given the address."""
        data = await photos.get(store, product_id, signature) if photos else None
        if data is None:
            raise HTTPException(404, "Billedet findes ikke.")
        return Response(data, media_type="image/webp", headers={
            "Cache-Control": "private, max-age=2592000, immutable",
            "Content-Security-Policy": "default-src 'none'",
        })  # fmt: skip

    @app.get("/menus")
    async def menu_fields(home: InHome) -> dict[str, list[menus.MenuField]]:
        """The fields of each menu. The app leaves out one that the household has hidden."""
        return menus.menus()

    @app.get("/menus/{menu}")
    async def menu_products(
        home: InHome,
        menu: MenuKey,
        store: StoreName,
        on: Annotated[str, Query(max_length=400)] = "",
        offset: Annotated[int, Query(ge=0, le=5000)] = 0,
        q: Annotated[str, Query(max_length=60)] = "",
    ) -> menus.Menu:
        """What one store has in the fields that are on (``on``: their keys, with commas between).
        Offers first. ``q``: only what fits the words, and never from another menu. Asks no
        store."""
        profile = home.load_profile()
        if store not in profile.stores:
            raise HTTPException(422, "Butikken er ikke valgt under Indstillinger.")
        if menu == fields.SWEETS and profile.hide_treats:
            raise HTTPException(404, "Sødt og salt er skjult under Indstillinger.")
        if goods is None:
            return menus.Menu(store=store)
        found = await asyncio.to_thread(
            menus.show, goods, profile, menu, store, on.split(","), offset, q
        )
        staples = [s.product for s in found.staples if s.product]
        await asyncio.to_thread(with_pictures, [*found.products, *found.with_gluten, *staples])
        return found

    @app.post("/groceries/prices")
    async def grocery_prices(
        home: InHome, plan_id: str, key: StoreKey = None
    ) -> basket.Comparison | None:
        """Find the goods in the stores and add them to the plan's saved prices. Null when the
        plan has no prices yet."""
        plan = get_plan(home, plan_id)
        async with stores_for(home, key) as gw, grocery_locks[home.id]:
            comparison = current_comparison(home, plan)
            if comparison is None or plan.purchase:
                return comparison
            return await price_groceries(home, plan, comparison, gw)

    def one_grocery(
        home: Home, grocery_id: str, plan_id: str | None
    ) -> tuple[groceries.GroceryBook, groceries.Grocery, planner.WeekPlan | None]:
        plan = shopping_plan(home, plan_id)
        book = home.storage.load_groceries()
        item = next((g for g in book.items(week_of(plan)) if g.id == grocery_id), None)
        if item is None:
            raise HTTPException(404, "Varen er ikke på listen mere.")
        return book, item, plan

    @app.patch("/groceries/{grocery_id}")
    async def change_grocery(home: InHome, grocery_id: str, req: GroceryChange) -> GroceriesAnswer:
        book, item, plan = one_grocery(home, grocery_id, req.plan_id)
        if req.product and item.with_gluten:
            raise HTTPException(422, "Fjern øllen, og vælg en anden under Drikkevarer.")
        known = None if item.with_gluten else book.regular(item.name)
        if req.quantity is not None:
            quantity = req.quantity
            if req.was is not None:  # the other phone may have pressed plus too
                quantity = item.quantity + req.quantity - req.was
            item.quantity = min(max(quantity, 1), groceries.MAX_QUANTITY)
            if known:
                known.quantity = item.quantity
        if req.double_ok is not None:
            item.double_ok = req.double_ok
        if req.product:
            refuse_gluten(home, req.product)
            pin = groceries.Pin(id=req.product.id, name=req.product.name)
            item.pins[req.product.store] = pin
            item.drink = req.drink
            if known:
                known.pins[req.product.store] = pin
                known.drink = req.drink
                forget_pins(known, home.load_profile())
        home.storage.save_groceries(book)
        return groceries_answer(home, plan)

    @app.delete("/groceries/{grocery_id}")
    async def remove_grocery(
        home: InHome, grocery_id: str, plan_id: str | None = None
    ) -> GroceriesAnswer:
        book, item, plan = one_grocery(home, grocery_id, plan_id)
        book.take_off(week_of(plan), item)
        home.storage.save_groceries(book)
        return groceries_answer(home, plan)

    @app.post("/groceries/{grocery_id}/restore")
    async def restore_grocery(
        home: InHome, grocery_id: str, plan_id: str | None = None
    ) -> GroceriesAnswer:
        """Undo a removal: the same product and number, at the same place on the list."""
        plan = shopping_plan(home, plan_id)
        book = home.storage.load_groceries()
        if not book.put_back(week_of(plan), grocery_id):
            raise HTTPException(404, "Varen kan ikke lægges tilbage mere. Tilføj den igen.")
        home.storage.save_groceries(book)
        return groceries_answer(home, plan)

    @app.put("/groceries/regulars/{regular_id}")
    async def change_regular(home: InHome, regular_id: str, req: RegularChange) -> dict[str, bool]:
        """Buy it every week, or not. The plans that are already made do not change."""
        book = home.storage.load_groceries()
        known = next((r for r in book.regulars if r.id == regular_id), None)
        if known is None:
            raise HTTPException(404, "Varen findes ikke.")
        if req.weekly is not None:
            known.weekly = req.weekly
        if req.later:
            known.rest_until = planner.today() + timedelta(days=groceries.REST)
        home.storage.save_groceries(book)
        return {"ok": True}

    @app.post("/groceries/regulars/{regular_id}/restore")
    async def remember_regular(home: InHome, regular_id: str) -> dict[str, bool]:
        """Undo "Glem"."""
        book = home.storage.load_groceries()
        if not book.remember(regular_id):
            raise HTTPException(404, "Varen kan ikke hentes tilbage mere. Tilføj den igen.")
        home.storage.save_groceries(book)
        return {"ok": True}

    @app.delete("/groceries/regulars/{regular_id}")
    async def forget_regular(home: InHome, regular_id: str) -> dict[str, bool]:
        book = home.storage.load_groceries()
        book.forget(regular_id)
        home.storage.save_groceries(book)
        return {"ok": True}

    @app.get("/plans/{plan_id}/compare")
    async def last_comparison(home: InHome, plan_id: str) -> basket.Comparison:
        comparison = current_comparison(home, get_plan(home, plan_id))
        if comparison is None:
            raise HTTPException(404, "Ingen sammenligning endnu: kald POST først.")
        return comparison

    cart_locks: dict[str, asyncio.Lock] = defaultdict(
        asyncio.Lock
    )  # two phones tapping at once must not both fill the cart

    @app.post("/plans/{plan_id}/checkout")
    async def checkout(
        home: InHome, plan_id: str, req: CheckoutRequest, key: StoreKey = None
    ) -> basket.CheckoutResult:
        """Fill one store's cart and return the link. Never orders or pays: you do that.

        Safe to call again, also from another phone: what we added earlier this week is
        replaced, not added twice.
        """
        if not req.confirm:
            raise HTTPException(422, "Sæt confirm=true for at lægge varerne i kurven.")
        plan = plan_to_change(home, plan_id)
        # Filled on an earlier day and now again: it was not ordered, so those days go.
        if is_open(plan) and (new := without_passed(home, plan, planner.today())) is not plan:
            home.storage.save_plan(plan := new)
        comparison = current_comparison(home, plan)
        if comparison is None:
            raise HTTPException(409, "Sammenlign priserne først (POST /plans/{id}/compare).")
        store = req.store or comparison.recommended
        if not store:
            raise HTTPException(422, "Vælg en butik.")
        week = plan.week_start.isoformat()
        async with cart_locks[home.id], stores_for(home, key, need=store) as gw:
            previous = home.storage.load_orders(week).get(store)
            if previous and home.storage.is_paid(previous.plan_id):
                previous = None  # those left with the order: what is there now is their own
            async with grocery_locks[home.id]:  # the other phone may have added something
                goods = home.storage.load_groceries().items(week)
                comparison = await price_groceries(home, plan, comparison, gw)
                comparison = await basket.check_approved(
                    declarations, comparison, store,
                    basket.for_days(home.load_profile(), len(plan.dinners)),
                )  # fmt: skip
                home.storage.save_comparison(comparison)
            try:
                result = await store_call(basket.fill_cart(
                    gw, comparison, store, home.load_profile(),
                    include_checked=req.include_checked, swaps=req.swaps,
                    previous=previous.ours() if previous else None, remove=req.remove,
                ))  # fmt: skip
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            if result.before is not None:
                await note_purchases(home, store, but=plan_id)
                home.storage.trim_orders(store, result.before, week)
            home.storage.save_order(basket.CartOrder(
                week_start=week, store=store, plan_id=plan_id, added=result.added, stuck=result.stuck,
                url=result.url, cart_total=result.cart_total, skipped=result.skipped,
                filled_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                known_orders=await order_ids(gw, store), lines=comparison.lines,
                ordinary=comparison.ordinary,
                groceries=groceries.signature(goods, store, home.load_profile()),
                wishes=basket.wishes(comparison.lines or [], priced_for(home.load_profile(), plan)),
                counts=basket.counts_in(comparison.lines or [], plan.counts, store),
                checked=req.include_checked,
            ))  # fmt: skip
        return result

    @app.get("/carts/{store}")
    async def show_cart(
        home: InHome, store: StoreName, plan_id: str | None = None, key: StoreKey = None
    ) -> basket.StoreCart:
        """What is in the store's cart now (read only), also what they put there themselves.
        ``plan_id``: the plan it is about to be filled for."""
        plan = get_plan(home, plan_id) if plan_id else None
        async with stores_for(home, key, need=store) as gw:
            cart = with_own(home, await store_call(basket.read_cart(gw, store)))
            if plan is None:
                return cart
            order = home.storage.load_orders(plan.week_start.isoformat()).get(store)
            mine = order.ours() if order and not home.storage.is_paid(order.plan_id) else {}
            ours = home.storage.put_in_cart(store)
            foreign = basket.foreign(cart, ours, mine)
            return cart.model_copy(update={
                "other_weeks": basket.other_weeks(cart, ours, mine), "foreign": foreign,
                "changing_order": bool(foreign) and await st.changing_order(gw, store),
            })  # fmt: skip

    def with_own(home: Home, cart: basket.StoreCart) -> basket.StoreCart:
        """Every look at a store's cart goes here, so what they removed themselves is noted."""
        home.storage.trim_stuck(cart.store, {ln.product_id: ln.quantity for ln in cart.lines})
        own = basket.own_products(cart, home.storage.put_in_cart(cart.store))
        return cart.model_copy(update={"own": own})

    @app.post("/carts/{store}/empty")
    async def empty_cart(
        home: InHome, store: StoreName, req: EmptyCartRequest, key: StoreKey = None
    ) -> basket.StoreCart:
        """Remove everything from the store's cart, also what the app did not put there."""
        if not req.confirm:
            raise HTTPException(422, "Sæt confirm=true for at tømme kurven.")
        async with cart_locks[home.id], stores_for(home, key, need=store) as gw:
            await note_purchases(home, store)
            if req.only_if_empty:
                cart = await store_call(basket.read_cart(gw, store))
                if cart.lines:
                    raise HTTPException(409, "Der ligger varer i kurven nu. Se den igen først.")
            else:
                cart = await store_call(basket.empty_cart(gw, store))
            if cart.lines:
                names = ", ".join(ln.name for ln in cart.lines[:5])
                raise HTTPException(
                    502,
                    f"{len(cart.lines)} vare(r) kunne ikke fjernes: {names}. Tøm resten i butikken.",
                )
            home.storage.forget_orders(store)
            for plan in home.storage.list_plans(lambda i: i.last_day >= planner.today()):
                if plan.sent and plan.sent.store == store and plan.purchase is None:
                    home.storage.save_plan(plan.model_copy(update={"sent": None}))
        return cart

    @app.get("/plans/{plan_id}/checkout")
    async def checkout_status(home: InHome, plan_id: str) -> basket.CartOrder:
        """Has the cart been filled for this plan? Shared by all phones."""
        plan = get_plan(home, plan_id)
        orders = [
            o for o in home.storage.load_orders(plan.week_start.isoformat()).values()
            if o.plan_id == plan_id
        ]  # fmt: skip
        if not orders:
            raise HTTPException(404, "Kurven er ikke fyldt for denne plan endnu.")
        order = max(orders, key=lambda o: o.filled_at)
        profile = home.load_profile()
        now = shopping.build(plan, profile, home.recipes(plan)).lines
        changed = order.lines is not None and order.lines != now
        if order.wishes is not None:  # the same list, but another product was chosen
            changed |= order.wishes != basket.wishes(now, priced_for(profile, plan))
        changed |= order.counts != basket.counts_in(now, plan.counts, order.store)
        changed |= basket.checks_changed(order, current_comparison(home, plan), profile)
        # The list can be the same, but the products were chosen without a thought for gluten.
        return order.model_copy(
            update={"outdated": changed or order.ordinary and profile.gluten_free}
        )

    async def note_sold_out(home: Home, plan_id: str, store: str, ids: set[str]) -> bool:
        """The store's cart knows best: the prices must not say that these can be bought."""
        stock[home.id].sold_out(store, ids)
        async with grocery_locks[home.id]:
            plan = get_plan(home, plan_id)
            comparison = current_comparison(home, plan)
            profile = basket.for_days(home.load_profile(), len(plan.dinners))
            new = basket.sold_out(comparison, store, ids, profile) if comparison else None
            if new:
                home.storage.save_comparison(new)
        return new is not None

    @app.post("/plans/{plan_id}/checkout/check")
    async def check_checkout(home: InHome, plan_id: str, key: StoreKey = None) -> basket.CartCheck:
        """Look in the store's real cart and order history (read only): is what we filled still
        there, is it paid, or is it gone? "unknown" when the store cannot be read."""
        order = await checkout_status(home, plan_id)
        plan = get_plan(home, plan_id)
        unknown = basket.CartCheck(store=order.store, status="unknown", expected=len(order.added))
        if plan.purchase is None and home.is_main:  # an empty cart may be an order that is placed
            await note_purchase(home, plan, order)
        if plan.purchase is not None:
            return unknown.model_copy(update={"status": "bought"})
        try:
            async with cart_locks[home.id], stores_for(home, key, need=order.store) as gw:
                cart = with_own(home, await basket.read_cart(gw, order.store, stock=True))
        except (st.StoreError, HTTPException):
            return unknown
        seen = basket.check_cart(order, cart, home.storage.load_comparison(plan_id))
        if gone := {ln.product_id for ln in seen.short if not ln.left}:
            seen.prices_changed = await note_sold_out(home, plan_id, order.store, gone)
        if seen.status == "filled":  # all of it is still there, so it was not ordered that day
            plan = get_plan(home, plan_id)  # it may have been changed while the store answered
            if is_open(plan) and (new := without_passed(home, plan, planner.today())) is not plan:
                home.storage.save_plan(new)
                seen.plan_changed = True
        return seen

    # The app (PWA) ---------------------------------------------------------------------------
    # Served from the same address as the API, so the phone only needs one link. The files are
    # public; everything they show comes from the API, which needs the token.

    version = web_version()

    def web_text(name: str) -> str:
        """A page or script with the version on every file it asks for."""
        text = (WEB_DIR / name).read_text(encoding="utf-8")
        text = re.sub(r"(/app/[\w-]+\.(?:js|css))(?=\")", rf"\1?v={version}", text)
        return text.replace("__VERSION__", version)

    no_cache = {
        "Cache-Control": "no-cache",
        # The session is kept in the browser, so only our own scripts may run in the page.
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'"
        ),
    }

    @app.get("/", include_in_schema=False)
    async def web_index() -> Response:
        return Response(web_text("index.html"), media_type="text/html", headers=no_cache)

    @app.get("/sw.js", include_in_schema=False)
    async def web_service_worker() -> Response:
        # At the root, so the service worker may control the whole app.
        return Response(web_text("sw.js"), media_type="text/javascript", headers=no_cache)

    @app.get("/manifest.webmanifest", include_in_schema=False)
    async def web_manifest() -> FileResponse:
        return FileResponse(
            WEB_DIR / "manifest.webmanifest",
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    app.mount("/app", WebFiles(directory=WEB_DIR), name="app")

    return app
