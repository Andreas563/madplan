"""Optional help from an AI: dishes for a free wish such as "noget hurtigt, børnene kan lide".

Off without a key. Three rules hold here, whatever the AI answers:

1. The AI never decides about gluten. Its own "glutenfri" is removed from every text, and the
   recipe then goes through ``own_recipes.check`` like one the household wrote. That check, and
   later the check of the product in the store, are fixed rules.
2. Only the wish and the names of the app's own recipes are sent. Names of the family and words
   for the disease are taken out of the wish first.
3. The money is counted before the call. ``Budget`` sets the highest possible price aside, so
   calls at the same time, or a call that never answers, cannot go past the monthly cap.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from . import own_recipes
from .allergens import conflicts
from .files import write_whole
from .gluten import gluten_word
from .planner import is_disliked, is_gluten_free
from .profile import Profile
from .recipes import OwnDraft, Recipe

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"
# Dollars per million tokens (in, out). A model that is not here cannot be counted, so it is
# refused. https://platform.claude.com/docs/en/about-claude/pricing (December 2026)
PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-opus-5-6": (4.0, 20.0),
}
MAX_TOKENS = 8000
MAX_CATALOGUE = 600
MAX_KNOWN = 4
MAX_NEW = 3
TIMEOUT_SECONDS = 60

SYSTEM = """Du foreslår aftensmad og desserter til en dansk familie-app.

Brugeren skriver et ønske og får en nummereret liste over appens egne opskrifter.
- known: numre på op til 4 opskrifter fra listen, der passer godt til ønsket. Tom, hvis ingen gør.
- recipes: 3 nye, forskellige opskrifter, der passer til ønsket og ikke er på listen.

Krav til nye opskrifter:
- Dansk. Kendte retter, der virker, med varer fra et almindeligt dansk supermarked.
- Alt skal kunne laves glutenfrit. Brug helst råvarer, der er det af natur: ris, kartofler, majs, \
kød, fisk, grønt, æg.
- Til 4 personer. minutes er hele tiden fra start til bord.
- ingredients: én vare pr. linje som "500 g hakket oksekød" eller "2 spsk olie". Brug kun g, kg, \
ml, dl, l, spsk, tsk, stk, fed, dåse. Ingen parenteser og ingen "eller". Alt, der bruges i \
trinnene, skal stå her.
- steps: 4 til 7 korte trin med temperatur og tid. Kylling og hakket kød skal være gennemstegt.
- name: kort og beskrivende, uden ord som "uden" og "ikke".

Handler ønsket ikke om mad, så svar med tomme lister."""

_TEXTS = {"type": "array", "items": {"type": "string"}}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["known", "recipes"],
    "properties": {
        "known": {"type": "array", "items": {"type": "integer"}},
        "recipes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "kind", "minutes", "ingredients", "steps"],
                "properties": {
                    "name": {"type": "string"},
                    "kind": {"type": "string", "enum": ["aftensmad", "dessert"]},
                    "minutes": {"type": "integer"},
                    "ingredients": _TEXTS,
                    "steps": _TEXTS,
                },
            },
        },
    },
}


class AiError(Exception):
    """Something to tell the user, in Danish. Never holds what the service answered."""


class BudgetSpent(AiError):
    pass


class Reply(BaseModel):
    text: str | None = Field(None, description="JSON. None: the AI did not finish an answer.")
    input_tokens: int
    output_tokens: int


class Asker(Protocol):
    async def ask(self, model: str, system: str, user: str) -> Reply: ...

    async def aclose(self) -> None: ...


class NotBilled(AiError):
    """The service refused the call, so it costs nothing."""


class Claude:
    def __init__(self, key: str, http_client: Any = None) -> None:
        import anthropic  # here, because it takes seconds and most installs have no key

        self._sdk = anthropic
        # No retries: each one could cost money that the budget has not set aside.
        self._client = anthropic.AsyncAnthropic(
            api_key=key, max_retries=0, timeout=TIMEOUT_SECONDS, http_client=http_client
        )

    async def ask(self, model: str, system: str, user: str) -> Reply:
        try:
            answer = await self._client.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": SCHEMA},
                },
            )
        except (self._sdk.AuthenticationError, self._sdk.PermissionDeniedError) as exc:
            log.warning("AI: the key was refused (%s)", exc.status_code)
            raise NotBilled(
                "AI-nøglen på serveren virker ikke. Lav en ny i Claude Console."
            ) from None
        except self._sdk.RateLimitError:
            raise NotBilled("Der er travlt hos AI-tjenesten. Prøv igen om et minut.") from None
        except self._sdk.APIStatusError as exc:
            log.warning("AI: refused with %s", exc.status_code)
            if exc.status_code >= 500:
                raise NotBilled("AI-tjenesten svarer ikke lige nu. Prøv igen om lidt.") from None
            raise NotBilled(
                "AI-tjenesten afviste forespørgslen. Tjek, at der er penge på kontoen i Claude Console."
            ) from None
        except self._sdk.APIConnectionError as exc:  # also a timeout: it may have been billed
            log.warning("AI: no answer (%s)", type(exc).__name__)
            raise AiError("AI-tjenesten svarede ikke i tide. Prøv igen om lidt.") from None
        text = "".join(b.text for b in answer.content if b.type == "text")
        if answer.stop_reason != "end_turn":
            log.warning("AI: stopped with %s", answer.stop_reason)
        usage = answer.usage
        return Reply(
            text=text if answer.stop_reason == "end_turn" else None,
            input_tokens=usage.input_tokens
            + (usage.cache_creation_input_tokens or 0)
            + (usage.cache_read_input_tokens or 0),
            output_tokens=usage.output_tokens,
        )

    async def aclose(self) -> None:
        await self._client.close()


class Spent(BaseModel):
    month: str
    usd: float = Field(0, ge=0)


def _month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


class Budget:
    """What the AI has cost this month, for the whole server, in ``ai_usage.json``."""

    def __init__(self, path: Path, limit_usd: float) -> None:
        self.path = path
        self.limit = limit_usd
        self._lock = threading.Lock()

    def _load(self) -> Spent:
        if not self.path.exists():
            return Spent(month=_month())
        try:
            spent = Spent.model_validate_json(self.path.read_text(encoding="utf-8"))
        except ValueError:  # unknown use must not become free use
            raise AiError("Forbruget af AI kan ikke læses, så AI er slået fra.") from None
        return spent if spent.month == _month() else Spent(month=_month())

    def _save(self, spent: Spent) -> None:
        write_whole(self.path, spent.model_dump_json())

    def used_percent(self) -> int:
        with self._lock:
            used = self._load().usd
        return min(100, round(100 * used / self.limit)) if self.limit > 0 else 100

    def reserve(self, usd: float) -> str:
        """Set the money aside. Returns the month it was taken from."""
        with self._lock:
            spent = self._load()
            if spent.usd + usd > self.limit:
                raise BudgetSpent("Månedens loft for AI er nået. Resten af appen virker som altid.")
            spent.usd += usd
            self._save(spent)
            return spent.month

    def settle(self, month: str, reserved: float, actual: float) -> None:
        with self._lock:
            spent = self._load()
            if spent.month == month:
                spent.usd = max(0.0, spent.usd - reserved + actual)
                self._save(spent)


class Suggestion(BaseModel):
    draft: OwnDraft = Field(description="Gemmes med POST /recipes/own, som tjekker den igen.")
    checked: own_recipes.Checked


class Suggestions(BaseModel):
    known: list[Recipe] = Field(description="Appens egne retter, der passer til ønsket.")
    new: list[Suggestion] = Field(description="Nye opskrifter. Intet er gemt.")
    dropped: int = Field(description="Forslag, der ikke kom gennem glutentjekket.")
    disliked: int = Field(description="Forslag med noget, husstanden ikke kan lide.")
    allergic: int = Field(0, description="Forslag med et af husstandens allergener.")
    avoided: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Forslag (navn) med noget, husstanden helst vil undgå. De står sidst.",
    )
    used_percent: int = Field(description="Hvor meget af månedens loft der er brugt.")


# What the AI sends ---------------------------------------------------------------------------

_LABEL = re.compile(
    r"\(?\s*(?:gluten\s*-?\s*fri\w*|uden\s+gluten|fri\s+for\s+gluten|gluten\s*-?\s*free|\bgf\b)\s*\)?",
    re.IGNORECASE,
)


def clean(text: str) -> str:
    """One line without the AI's own claims about gluten. Only our rules may say "glutenfri"."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(" " if unicodedata.category(c).startswith("Z") or c in "\n\r\t" else c
                   for c in text if c in "\n\r\t" or not unicodedata.category(c).startswith("C"))  # fmt: skip
    while (shorter := _LABEL.sub(" ", text)) != text:  # until nothing new appears
        text = shorter
    return " ".join(text.split())


def _step(text: str) -> str | None:
    """A step, with a reminder when it names food with gluten that ``own_recipes`` does not mark.
    None: food that has no gluten-free kind."""
    if own_recipes._FOREIGN.search(text.lower()):
        return None
    rest = own_recipes._IN_STEPS.sub(" ", text)
    if word := gluten_word(rest):
        if own_recipes._swap(rest.lower()) is None:
            return None
        return f"{text} 🌾 Trinnet nævner {word}: brug kun en glutenfri vare."
    return text


def read_recipe(raw: Any) -> Suggestion | None:
    """One recipe from the AI, through the same check as the household's own. None: refused."""
    try:
        name = clean(raw["name"])
        steps = [_step(s) for t in raw["steps"] if (s := clean(t))]
        if None in steps or not steps or own_recipes._FOREIGN.search(name.lower()):
            return None
        draft = OwnDraft(
            name=name, kind=raw["kind"], minutes=raw["minutes"], servings=4,
            ingredients="\n".join(s for t in raw["ingredients"] if (s := clean(t))),
            steps="\n".join(s for s in steps if s),
        )  # fmt: skip
    except (KeyError, TypeError, ValidationError):
        return None
    checked = own_recipes.check(draft, "egen-ny")
    return Suggestion(draft=draft, checked=checked) if checked.recipe else None


# What we send --------------------------------------------------------------------------------

_DISEASE = re.compile(
    r"\w*(?:cøliak|coeliac|celiac)\w*|gluten\s*-?\s*(?:allerg|intoleran)\w*", re.IGNORECASE
)
# "er allergisk over for nødder" and "nøddeallergi" are health. "Uden nødder" is only a wish.
_ALLERGIC = re.compile(
    r"(?:(?:er|har|med|lider\s+af)\s+)?(?:(?:en|meget|svær)\s+)*(?:allerg\w*|intoleran\w*)"
    r"(?:\s+(?:over\s?for|mod|for|af))?|tåler\s+ikke",
    re.IGNORECASE,
)
_ALLERGY_TO = re.compile(r"(\w{2,}?)-?(?:allerg\w*|intoleran\w*)", re.IGNORECASE)
_CONTACT = re.compile(r"\S+@\S+|\+?\d[\d\s-]{6,}\d")
# "Voksen 1" and "Baby" are the app's own words, and useful in a wish.
_GENERAL = re.compile(r"(?:voksen|baby|barn|teenager|småbarn)(?:\s*\d+)?", re.IGNORECASE)


def private_wish(wish: str, profile: Profile) -> str:
    """The wish without the family's names, diseases, allergies and contact details."""
    wish = " ".join(wish.split())
    wish = _DISEASE.sub("glutenfri", wish)
    wish = _ALLERGIC.sub("uden", _ALLERGY_TO.sub(r"uden \1", wish))
    wish = _CONTACT.sub(" ", wish)
    names = {m.name.strip() for m in profile.members} | {
        part for m in profile.members for part in m.name.split()
    }
    for name in sorted(names, key=len, reverse=True):
        if len(name) > 1 and not name.isdigit() and not _GENERAL.fullmatch(name):
            wish = re.sub(
                rf"(?<!\w){re.escape(name)}(?:'?s)?(?!\w)", "en af os", wish, flags=re.IGNORECASE
            )
    return " ".join(wish.split())


class Suggester:
    def __init__(self, asker: Asker, model: str, budget: Budget) -> None:
        if model not in PRICES:
            raise ValueError(f"MADPLAN_AI_MODEL kendes ikke. Vælg: {', '.join(PRICES)}")
        self.asker, self.model, self.budget = asker, model, budget

    def _cost(self, tokens_in: int, tokens_out: int) -> float:
        per_in, per_out = PRICES[self.model]
        return (tokens_in * per_in + tokens_out * per_out) / 1_000_000

    async def suggest(self, wish: str, profile: Profile, recipes: list[Recipe]) -> Suggestions:
        """``recipes``: the app's own. Never the household's, whose names can be private."""
        catalogue = [r for r in recipes if r.kind in ("aftensmad", "dessert") and is_gluten_free(r)]
        catalogue = catalogue[:MAX_CATALOGUE]
        listed = "\n".join(f"{n} {r.name}, {r.minutes} min" for n, r in enumerate(catalogue))
        user = (
            f"<opskrifter>\n{listed}\n</opskrifter>\n\n"
            f"<ønske>\n{private_wish(wish, profile).replace('<', ' ')}\n</ønske>"
        )
        # A preference, not health: without it few of the ideas would get past the check.
        if diet := profile.diet():
            kinds = {"vegansk": "veganske", "vegetar": "vegetariske"}
            user += f"\nAlle retter skal være {kinds.get(diet, 'uden kød (fisk må gerne)')}."
        # A token is at least one byte, so this is never too low.
        most_in = len((SYSTEM + user + json.dumps(SCHEMA)).encode()) + 1000
        reserved = self._cost(most_in, MAX_TOKENS)
        month = self.budget.reserve(reserved)
        try:
            reply = await self.asker.ask(self.model, SYSTEM, user)
        except NotBilled:
            self.budget.settle(month, reserved, 0)
            raise
        # Any other error keeps the money set aside: the call may have been billed.
        cost = self._cost(reply.input_tokens, reply.output_tokens)
        self.budget.settle(month, reserved, cost)
        return self._read(reply.text, profile, catalogue)

    def _read(self, text: str | None, profile: Profile, catalogue: list[Recipe]) -> Suggestions:
        try:
            data = json.loads(text or "")
            numbers, raws = list(data["known"]), list(data["recipes"])
        except (ValueError, KeyError, TypeError):
            raise AiError(
                "AI'en gav ikke et brugbart svar. Prøv at skrive ønsket anderledes."
            ) from None
        dislikes = profile.all_dislikes()
        picked = [catalogue[n] for n in dict.fromkeys(n for n in numbers if type(n) is int)
                  if 0 <= n < len(catalogue)]  # fmt: skip
        read = [read_recipe(raw) for raw in raws[:MAX_NEW]]
        new = [s for s in read if s and s.checked.recipe]
        known_ok = [r for r in picked if not is_disliked(r, dislikes)]
        new_ok = [
            s for s in new if s.checked.recipe and not is_disliked(s.checked.recipe, dislikes)
        ]
        disliked = len(picked) - len(known_ok) + len(new) - len(new_ok)
        # Sorted out here and never asked for: what they are allergic to is not sent.
        allergies = profile.allergies()
        safe = [r for r in known_ok if not conflicts(r, allergies)]
        safe_new = [
            s for s in new_ok if s.checked.recipe and not conflicts(s.checked.recipe, allergies)
        ]
        allergic = len(known_ok) - len(safe) + len(new_ok) - len(safe_new)
        avoids = profile.avoids()  # not sent either
        known_ok = sorted(safe, key=lambda r: bool(conflicts(r, avoids)))
        new_ok = sorted(safe_new, key=lambda s: bool(conflicts(s.checked.recipe, avoids)))
        shown = [*known_ok[:MAX_KNOWN], *(s.checked.recipe for s in new_ok)]
        return Suggestions(
            known=known_ok[:MAX_KNOWN],
            new=new_ok,
            dropped=len(read) - len(new),
            disliked=disliked,
            allergic=allergic,
            avoided={r.name: found for r in shown if (found := conflicts(r, avoids))},
            used_percent=self.budget.used_percent(),
        )
