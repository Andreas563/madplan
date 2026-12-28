"""The household's own recipes, written or pasted as plain text.

One ingredient per line ("500 g hakket oksekød", "2 spsk olie"), one step per line. Every line
goes through the gluten check. Something with gluten is swapped for a gluten-free product when we
know one, and the app shows the swap before the recipe is saved. Otherwise it is refused.

There is no import from a link: the server would then fetch any address someone types, also ones
inside its own network. Text can be pasted instead.
"""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import oven
from .gluten import GlutenStatus, classify, gluten_word, without_safe_words
from .ordinary import term
from .recipes import FoodGroup, Ingredient, OwnDraft, Protein, Recipe

MAX_LINES = 60


class CheckedLine(BaseModel):
    text: str = Field(description="Linjen, som den blev skrevet.")
    name: str
    amount: float
    unit: str
    to_taste: bool = False
    status: Literal["ok", "swapped", "check", "refused"]
    note: str | None = None


class Checked(BaseModel):
    """What the app shows before saving. ``recipe`` is None when something must be changed."""

    lines: list[CheckedLine]
    problems: list[str]
    recipe: Recipe | None = None


# (what is written, the gluten-free product). The first match wins. None: we know no safe swap.
_SWAPS: list[tuple[str, str | None]] = [
    (r"karrypasta|curry\s?paste", "karrypasta glutenfri"),
    (r"tomatpasta", "tomatpuré"),
    (r"pasta\s?(?:sauce|sovs)", "pastasauce glutenfri"),
    (r"pizza\s?(?:sauce|sovs)", "pizzasauce glutenfri"),
    (r"kødbolle|fiskebolle|pølse|malt|seitan", None),
    (r"so[jy]a(?!bønne|mælk|drik|skyr|yoghurt|fløde|olie|protein)", "tamari glutenfri"),
    (r"bouillon|fond\b", "glutenfri bouillon"),
    (r"couscous|bulgur|freekeh|byggryn|perlebyg|perlespelt|speltkerner|hvedekerner", "quinoa"),
    (r"rasp|panko|brødkrumme", "glutenfri rasp"),
    (r"müsli|musli|granola", "glutenfri müsli"),
    (r"havre", "glutenfri havregryn"),
    (r"nudler|udon|ramen", "risnudler"),
    (r"lasagne", "glutenfri lasagneplader"),
    (r"gnocchi", "glutenfri gnocchi"),
    (r"pasta|spaghetti|penne|fusilli|tagliatelle|makaroni|farfalle|orzo", "glutenfri pasta"),
    (r"tortilla|wrap", "majstortillas glutenfri"),
    (r"burgerbolle", "glutenfri burgerboller"),
    (r"rugbrød", "glutenfrit rugbrød"),
    (r"brød|rundstykke|baguette|ciabatta|flute|toast|pita|naan|bolle", "glutenfrit brød"),
    (r"butterdej", "glutenfri butterdej"),
    (r"pizza", "glutenfri pizzabund"),
    (r"kiks|digestive", "glutenfri kiks"),
    (r"(?:^|[\s\-])mel(?:$|[\s\-,])|\w*(?:hvede|rug|spelt|byg|durum|grahams|fuldkorns)mel|semulje",
     "glutenfri melblanding"),
    (r"(?:^|[\s\-])øl(?:$|[\s\-,])", "glutenfri øl"),
]  # fmt: skip

# These hide gluten often enough that we ask for the gluten-free one, also when the name alone
# does not say it. Everything else is only swapped when the gluten check finds gluten.
_OFTEN = re.compile(r"karrypasta|curry\s?paste|so[jy]a|bouillon|fond\b")

# Gluten in the languages people paste recipes in. The gluten check only knows Danish names.
_FOREIGN = re.compile(
    r"flour|wheat|barley|\brye|bread|noodle|\bbeer|\bsoy\b|\boats?\b|cracker|dumpling|"
    r"mjöl|\bvete|hvete|bröd|weizen|mehl|\bbrot"
)

# Words in a step that must mean the gluten-free kind.
_IN_STEPS = re.compile(
    r"(?<![\wæøå])(?:hvedemel|rugmel|mel(?:et|blandingen)?|soja\w*|soya\w*|rasp(?:en)?|pasta(?:en)?|"
    r"spaghetti(?:en)?|penne|lasagneplader(?:ne)?|nudler(?:ne)?|havregryn(?:ene)?|brød(?:et)?|"
    r"couscous(?:en)?|bulgur(?:en)?|tortilla\w*|bouillon\w*)(?![\wæøå])",
    re.IGNORECASE,
)

_FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8"}
_NUM = r"\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?"
_UNITS: dict[str, tuple[float, str]] = {
    "kg": (1000, "g"), "g": (1, "g"), "gr": (1, "g"), "gram": (1, "g"),
    "l": (1000, "ml"), "liter": (1000, "ml"), "dl": (100, "ml"), "cl": (10, "ml"),
    "ml": (1, "ml"), "spsk": (15, "ml"), "tsk": (5, "ml"),
    "terning": (1, "stk"), "terninger": (1, "stk"), "stængel": (1, "stk"),
    "stængler": (1, "stk"), "kvist": (1, "stk"), "kviste": (1, "stk"), "skive": (1, "stk"),
    "stk": (1, "stk"), "styk": (1, "stk"), "bundt": (1, "stk"), "potte": (1, "stk"),
    "pk": (1, "stk"), "pakke": (1, "stk"), "pakker": (1, "stk"), "pose": (1, "stk"),
    "poser": (1, "stk"), "glas": (1, "stk"), "bakke": (1, "stk"), "bakker": (1, "stk"),
    "håndfuld": (1, "stk"), "håndfulde": (1, "stk"), "skiver": (1, "stk"),
    "dåse": (1, "dåse"), "dåser": (1, "dåse"), "ds": (1, "dåse"),
    "fed": (1, "fed"), "knivspids": (0, "smag"), "nip": (0, "smag"), "drys": (0, "smag"),
}  # fmt: skip
_LINE = re.compile(
    rf"^(?:ca\.?\s*)?(?P<a>{_NUM})(?:\s*(?:-|–|til)\s*(?P<b>{_NUM}))?\s*"
    rf"(?:(?P<unit>{'|'.join(sorted(_UNITS, key=len, reverse=True))})\.?(?=\s|$))?\s*(?P<name>.*)$",
    re.IGNORECASE,
)
# "Smør 50 g" and "Mel: 2 dl"
_AFTER = re.compile(
    rf"^(?P<name>[^\d]+?)[\s:–-]+(?P<amount>(?:{_NUM})\s*"
    rf"(?:{'|'.join(sorted(_UNITS, key=len, reverse=True))})?\.?)$",
    re.IGNORECASE,
)
_LIQUID = re.compile(
    r"olie|mælk|fløde|vand|eddike|saft|juice|sauce|sovs|tamari|vin\b|øl\b|bouillon|fond|yoghurt|"
    r"skyr|fraiche|sirup|honning|ketchup|sennep|kefir|drik|passata"
)
# Grams in 1 dl, for dry goods measured in dl and spoons.
_GRAMS_PER_DL: list[tuple[str, float]] = [
    ("karrypasta", 100), ("tomatpuré", 100), ("pesto", 100),
    ("kokosmel", 35), ("kartoffelmel", 80), ("mel", 60), ("stivelse", 60), ("flormelis", 60),
    ("sukker", 85), ("ris", 85), ("havregryn", 35), ("kakao", 45), ("linser", 85),
    ("quinoa", 80), ("smør", 95), ("ost", 40), ("nød", 60), ("mandler", 60), ("rosiner", 65),
]  # fmt: skip
_CAN: list[tuple[str, float, str]] = [
    ("kokosmælk", 400, "ml"), ("bønner", 240, "g"), ("kikært", 240, "g"), ("majs", 285, "g"),
    ("tun", 140, "g"), ("linser", 240, "g"),
]  # fmt: skip

_GROUPS: list[tuple[str, FoodGroup]] = [
    (r"grønne bønner|haricot", "grønt"),
    (r"karrypasta|pesto|sauce\b|sovs\b|\bøl\b|bouillon|tamari", "smag"),
    ((r"\b(?:salt|peber|kanel|karry|paprika|spidskommen|oregano|timian|rosmarin|basilikum|persille|"
     r"dild|koriander|purløg|mynte|laurbær\w*|muskat\w*|kardemomme|nellike\w*|vanilje\w*|hvidløg|"
     r"ingefær|chili\w*|tamari|bouillon|eddike|sennep|ketchup|honning|sirup|natron|bagepulver|gær|"
     r"husblas|kakao\w*)\b|krydderi|sukker|chokolade|flormelis|karrypasta|vand$"), "smag"),
    (r"laks|torsk|sej\b|sejfilet|reje|tun\b|makrel|fisk|rødspætte|sild|musling|(?<!t)ørred|kuller", "fisk"),
    (r"kylling|kalkun|andebryst|andelår", "fjerkræ"),
    (r"okse|svin|gris|kalv|lam|bacon|kød|mørbrad|skinke|pølse|medister|frikadelle|chorizo|bøf|steak|ribeye", "rødt kød"),
    (r"bønner|linser|kikært|tofu|hummus|edamame", "bælgfrugter"),
    (r"\bæg\b|æggeblomme|æggehvide", "æg"),
    (r"olie|smør|avocado|nød|mandel|mandler|kokosmælk|oliven|kerner|margarine|tahin", "fedt"),
    (r"mælk|fløde|ost\b|yoghurt|skyr|feta|mozzarella|parmesan|halloumi|fraiche|mascarpone|ricotta",
     "mejeri"),
    (r"brune ris|quinoa|boghvede|fuldkorn|havregryn|hirse", "fuldkorn"),
    (r"kartof|ris\b|ris$|pasta|mel\b|melblanding|stivelse|nudler|brød|boller|tortilla|polenta|gnocchi|rasp",
     "stivelse"),
    ((r"æble|pære|banan|citron|lime|appelsin|bær|mango|ananas|melon|vindrue|fersken|blomme|dadler|"
     r"rosin|abrikos|granatæble|klementin"), "frugt"),
]  # fmt: skip
_AT_HOME = {"vand", "salt", "peber"}
_LABEL = "Tjek etiketten for gluten, når I køber den."
_BULLET = re.compile(r"^[\s\-–•*·▢□☐✓]+")
_PREPARED = re.compile(
    r"\s+i\s+(?:tern|skiver|både|strimler|stave|stykker|ringe)\b.*|"
    r"\b(?:fint|groft|frisk)?\s?(?:hakkede?t?|revne?t?|skrællede?|snittede?t?|pressede?t?)$|"
    r"\befter smag\b|\btil (?:stegning|servering|pynt|formen)\b.*",
    re.IGNORECASE,
)


def _number(text: str) -> float:
    total = 0.0
    for part in text.replace(",", ".").split():
        top, _, bottom = part.partition("/")
        total += float(top) / (float(bottom) or 1) if bottom else float(top)
    return total


def _group(name: str) -> FoodGroup:
    return next((g for pattern, g in _GROUPS if re.search(pattern, name.lower())), "grønt")


def _clean(name: str) -> str:
    name = re.sub(r"\([^)]*\)?", " ", name).split(",")[0]
    name = _PREPARED.sub(" ", name.strip())
    return " ".join(name.strip(" .:;").split()).lower()


def _amount(match: re.Match[str], name: str) -> tuple[float, str, bool]:
    """(amount, unit, only "efter smag") in g, ml or stk."""
    n = max(_number(match["a"]), _number(match["b"]) if match["b"] else 0.0)
    factor, unit = _UNITS[match["unit"].lower()] if match["unit"] else (1, "stk")
    if unit == "smag":
        return 1, "stk", True
    if unit == "fed":  # ten cloves in a garlic
        return max(1, math.ceil(n / 10)), "stk", False
    if unit == "dåse":
        size, unit = next(((g, u) for w, g, u in _CAN if w in name), (400, "g"))
        return n * size, unit, False
    if unit == "ml" and not _LIQUID.search(name):
        per_dl = next((g for w, g in _GRAMS_PER_DL if w in name), 60)
        return max(1, round(n * factor / 100 * per_dl)), "g", False
    return n * factor, unit, False


def _swap(name: str) -> str | None:
    text = without_safe_words(name)
    return next((to for pattern, to in _SWAPS if re.search(pattern, text)), None)


def _more_than_one(line: str) -> str | None:
    """The gluten food that a swap or a "glutenfri" on the same line does not cover, if any.

    "glutenfri pasta og brød": the label only covers the pasta."""
    parts = re.split(r"\s+(?:og|eller|med|samt)\s+|[,&+]|(?<!\d)/", line)
    labelled = [p for p in parts if re.search(r"gluten\s*-?\s*fri", p)]
    gluten = [word for p in parts if p not in labelled and (word := gluten_word(p))]
    together = re.search(r"\s(?:og|med|samt)\s", line)
    return (
        gluten[-1]
        if gluten and len(parts) > 1 and (labelled or len(gluten) > 1 or together)
        else None
    )


def check_line(text: str, ordinary: bool = False) -> tuple[CheckedLine, Ingredient] | None:
    """One ingredient line. None: nothing to buy (empty, or a heading such as "Sovs:").
    ``ordinary``: the household eats gluten. The swap is still what is saved (see ``ordinary.py``),
    and only food without one is saved as it is, so that dish can never be in a gluten-free plan."""
    line = _BULLET.sub("", text).strip()
    for sign, plain in _FRACTIONS.items():
        line = line.replace(sign, f" {plain}")
    line = " ".join(line.split())
    if not line or line.endswith(":"):
        return None
    match = _LINE.match(line)
    if not match and (after := _AFTER.match(line)):
        match = _LINE.match(f"{after['amount']} {after['name']}")
    name = _clean(match["name"] if match else line)
    if not name:
        return None

    verdict = classify(name)
    status, note, final = "ok", None, name
    labelled = verdict.status == GlutenStatus.SAFE
    if _FOREIGN.search(name) and not labelled:
        status, note = "refused", "Skriv varen på dansk, så appen kan tjekke den for gluten."
    elif more := _more_than_one(line.lower()):
        status = "refused"
        note = f"Linjen nævner også {more}. Skriv hver vare på sin egen linje."
    elif verdict.status == GlutenStatus.CONTAINS or (not labelled and _OFTEN.search(name)):
        swap = _swap(name)
        if swap is None and verdict.status != GlutenStatus.CONTAINS:  # soy beans, soy milk
            status, note = "check", _LABEL
        elif swap is None and ordinary:
            pass
        elif swap is None:
            status = "refused"
            note = f"{verdict.reason} Skriv en glutenfri vare i stedet, eller fjern linjen."
        else:
            status, final = "swapped", swap
            note = f"Byttet fra {name}, som normalt har gluten."
    elif found := (None if labelled else gluten_word(line)):
        status, note = "check", f"Linjen nævner {found}. Sørg for, at det er glutenfrit."
    elif not labelled and name not in _AT_HOME:
        status, note = "check", _LABEL
    amount, unit, to_taste = _amount(match, final) if match else (1.0, "stk", True)
    amount = min(max(round(amount, 2), 0.1), 100_000)
    ingredient = Ingredient(
        name=final, amount=amount, unit=unit, group=_group(final), pantry=name in _AT_HOME,
        to_taste=to_taste,
    )  # fmt: skip
    shown = final
    if ordinary and status in ("check", "swapped"):
        status, note, shown = "ok", None, term(final)
    checked = CheckedLine(
        text=line, name=shown, amount=amount, unit=unit, to_taste=to_taste, status=status, note=note
    )
    return checked, ingredient


def _split(text: str) -> list[str]:
    """ "Salt og peber" is two things."""
    parts = re.split(r"\s+og\s+|\s*,\s*|\s*&\s*", _clean(text.replace(",", " og ")))
    return parts if len(parts) > 1 and all(p in _AT_HOME for p in parts) else [text]


def _step(text: str) -> str:
    text = re.sub(
        r"^\s*(?:trin\s*)?\d+\s*[.):]\s*", "", _BULLET.sub("", text), flags=re.IGNORECASE
    ).strip()
    words = []
    for m in _IN_STEPS.finditer(text):
        if not re.search(r"glutenfrit?e?\s*$", text[: m.start()].lower()):
            words.append(m[0].lower())
    if words:
        text += f" 🌾 Skal være glutenfri: {', '.join(dict.fromkeys(words))}."
    return text


def _protein(ingredients: list[Ingredient]) -> Protein:
    weight = {"fisk": 0.0, "fjerkræ": 0.0, "rødt kød": 0.0, "bælgfrugter": 0.0}
    for i in ingredients:
        if i.group in weight:
            weight[i.group] += i.amount if i.unit != "stk" else i.amount * 150
    best = max(weight, key=lambda g: weight[g])
    return best if weight[best] else "æg og mejeri"  # type: ignore[return-value]


def check(draft: OwnDraft, recipe_id: str, ordinary: bool = False) -> Checked:
    lines: list[CheckedLine] = []
    ingredients: list[Ingredient] = []
    texts = [p for t in draft.ingredients.splitlines() for p in _split(t)]
    problems = []
    if len(texts) > MAX_LINES:
        problems.append(f"Højst {MAX_LINES} ingredienser.")
    for text in texts[:MAX_LINES]:
        if found := check_line(text, ordinary):
            lines.append(found[0])
            ingredients.append(found[1])
    if not lines:
        problems.append("Skriv mindst én ingrediens.")
    problems += [f"{ln.name}: {ln.note}" for ln in lines if ln.status == "refused"]
    if problems:
        return Checked(lines=lines, problems=problems)
    name = " ".join(draft.name.split())
    steps = [s for t in draft.steps.splitlines() if (s := _step(t))]
    minutes, in_oven = oven.split(draft.minutes, steps)
    recipe = Recipe(
        id=recipe_id, name=name, minutes=minutes, oven_minutes=in_oven, servings=draft.servings,
        protein=_protein(ingredients), tags=["egen", draft.kind], ingredients=ingredients,
        steps=steps, kind=draft.kind,
        own=draft,
    )  # fmt: skip
    return Checked(lines=lines, problems=[], recipe=recipe)
