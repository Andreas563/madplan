"""What a store's ingredient list ("varedeklaration") says about gluten.

EU rules (1169/2011, annex II) say that wheat, rye, barley and oats must be named in the
ingredient list, also inside spices, aroma, starch and yeast extract. So a whole list that names
none of them has no gluten ingredient. The danger is a text that is *not* the whole list, or that
we do not understand. ``read`` therefore has four answers, and only ``CLEAN`` helps a product:

* ``GLUTEN``   it names a gluten grain or malt: never buy it.
* ``CLEAN``    it reads as a whole ingredient list, and there is no gluten in it.
* ``UNSURE``   it holds something we cannot settle ("glutenfri hvedefibre", plain "mel", "rasp").
* ``UNREADABLE`` empty, cut off, only a description, or not a list. Counts as if it were not there.

The text comes from a store's website: it is only ever matched against patterns, and shown escaped.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

MAX_LENGTH = 6000  # longer than any real list: not read at all, never cut


class Finding(StrEnum):
    GLUTEN = "gluten"
    CLEAN = "clean"
    UNSURE = "unsure"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Reading:
    finding: Finding
    word: str | None = None  # what decided it, for the reason shown in the app
    trace: bool = False  # "kan indeholde spor af" gluten


_BREAK = re.compile(r"<\s*(?:br|/p|/li|/div|/h\d)\b[^<>]{0,100}>", re.IGNORECASE)
_TAG = re.compile(r"</?[a-zA-Z][^<>]{0,200}>")


def clean_text(raw: object) -> str:
    """The store's text without HTML and Markdown marks. Empty when it is not usable."""
    if not isinstance(raw, str) or len(raw) > MAX_LENGTH * 3:
        return ""
    # Tags may sit inside a word ("skummet<b>MÆLK</b>"), so they leave no space behind.
    text = html.unescape(_TAG.sub("", _BREAK.sub("\n", raw)))
    text = re.sub(r"[\u00ad\u200b-\u200f\u2060\ufeff]", "", text)  # invisible marks inside words
    text = text.replace("**", "").replace("\u00a0", " ")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # a word split over two lines
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


# "Glutenfri" as a claim about the whole product. "Glutenfri hvedefibre" is only one ingredient.
_CLAIM = re.compile(
    r"(?:fri for|uden|indeholder (?:ikke|ingen)|ikke indeholder)\s+"
    r"(?:(?:mælk|laktose|æg|soja|nødder|hvede)\s*(?:,|og|eller)\s*){0,4}gluten\b"
    r"|gluten\s*-?\s*free|gluten\s*-?\s*fri(?:t|e)?\b"
)

# Every way the lists write the grains: Danish, and the Swedish, Norwegian, English, German,
# Dutch, French, Italian and Spanish words that stand on shared packs.
_GRAIN = [
    (r"(?<!bog)hvede", "hvede"),
    (r"(?<!bo)(?<!boh)(?<!bokh)vete", "hvede"),
    (r"(?<!buck)wheat|(?<!buch)weizen|\btarwe|\bfroment|\bfrumento|\btrigo\b|\bbl[ée]\b", "hvede"),
    (r"spelt|spelta|\bdinkel|\bfarro\b|[ée]peautre|espelta", "spelt"),
    (r"\bemmer|\benkorn|\beinkorn|kamut|khorasan|\bdurum|semulje|semolina|triticale", "hvedesort"),
    (r"grahams|couscous|bulgur|freekeh|seitan", "hvede"),
    # "frugt", "brug" and "rugeæg" are not rye
    (r"(?<![a-zæøå])rug(?!e|by)|rug(?=mel|sigte|kerne|flage|klid|brød|stivelse|malt|gryn|skår)", "rug"),
    (r"(?:fuldkorns|svedje|vinter)rug\b|\bråg|\brye\b|\broggen|\brogge\b|\bseigle|\bsegale", "rug"),
    (r"\bcenteno", "rug"),
    (r"(?<![a-zæøå])byg(?!ge|ni|d)|byg(?=mel|malt|gryn|kerne|flage)|(?:perle|fuldkorns|malt)byg", "byg"),
    (r"\bbarley|\bgerste?\b|\bgersten|\borge\b|\borzo\b|\bcebada", "byg"),
    # maltodextrin, maltose and maltitol are sugars, and not a sign of gluten
    (r"(?<!s)(?<!sch)malt(?!o[ds]|i|a\b|es)", "malt"),
    (r"havre|\boats?\b|\boatmeal|\bhafer|\bavoine|\bavena\b|\bhaver(?:mout|vlok)", "havre"),
    (r"gluten", "gluten"),
]  # fmt: skip
_GRAIN_RE = [(re.compile(pattern), word) for pattern, word in _GRAIN]

# Wheat or barley that the rules count as harmless, or that is sold cleaned of gluten. The pack
# decides, so we ask.
_GRAIN_WORD = r"(?:hvede|byg)"
_CLEANED = re.compile(
    rf"gluten\s*-?\s*fri(?:t|e)?\s+(?:\w+\s+)?(?:{_GRAIN_WORD}|havre)\w*"
    r"|(?:glu[ck]osesirup|glu[ck]ose|dextrose|druesukker|maltode[xk]s?trin)\s*"
    rf"(?:\(\s*(?:af |fra )?{_GRAIN_WORD}\s*\)|(?:af|fra)\s+{_GRAIN_WORD}\b)"
)

# Foods that normally hold gluten, when the list does not say what they are made of.
_VAGUE = re.compile(
    r"(?<![a-zæøå])(?:mel|flour|korn|cereal\w*|kornprodukt\w*|fuldkorn|klid|gryn|müsli|musli|"
    r"granola|øl|beer|rasp|panko|kiks|nudler|noodles|brød\w*|surdej|dej|tortilla\w*|pasta|makaroni|"
    r"spaghetti|soja\s?sauce|sojasovs|soy sauce|shoyu|teriyaki\w*|hoisin\w*|østers(?:sauce|sovs)|"
    r"panering|batter|tempura|vaffel\w*|cornflakes|krymmel|miso)(?![a-zæøå])"
)

_MAY = re.compile(
    r"(?:kan\s+(?:\w+\s+){0,2}?(?:indeholde|inneholde|innehålla|forekomme)|may\s+contain"
    r"|(?:små\s+)?spor\s+af|traces?\s+of"
    r"|(?:produceret|fremstillet|pakket|produceres|fremstilles|pakkes)\s+(?:på|i)\s+[^.;\n]{0,80}?"
    r"(?:håndterer|bruger|anvender|forarbejder|håndteres|bruges|anvendes))"
    r"(?:(?!\bindeholder\b|ingrediens)[^.;\n])*"
)
# A warning only lists what may be there. With one of these in it, two texts have run together.
_NOT_A_WARNING = re.compile(
    r"\d\s*%|\bsalt\b|\bvand\b|\bsukker\b|\bolie\b|mel\b|malt|stivelse|\be\s?\d{3}"
)
_TRACE_GRAIN = re.compile(
    r"gluten|hvede|\brug\b|\bbyg\b|havre|spelt|korn|cereal|wheat|barley|\brye\b|\boat"
)

# Signs that this is a list of ingredients, and not a line about the product.
_LIST_SIGN = re.compile(
    r"\d\s*%|\be\s?\d{3}|\bsalt\b|\w*salt\b|\bvand\b|\bsukker\b|\w*olie\b|stivelse|aroma|konserveringsmid|"
    r"surhedsregul|antioxidant|stabilisator|emulgator|krydderi|eddike"
)
_CUT_OFF = re.compile(
    r"(?:\.\.\.|…|[,(\[:/&]|\b(?:og|eller|samt|med|af|indeholder|bl\.\s?a\.?))\s*$"
)
_HEADING = re.compile(r"^(?:ingrediens(?:er|liste)?|varedeklaration|indhold)\s*:?\s*", re.MULTILINE)
# "Kogt kyllingebryst, sammensat af stykker af kød, tilsat vand" tells about the product.
_ABOUT = re.compile(
    r"\b(?:tilsat|sammensat af|uden|kogt|stegt|røget|grillet|krydret|marineret)\b[^,;.\n(]*"
)
# Lines after the list that say nothing about what is in it.
_AFTER = re.compile(
    r"^(?:opbevar|emballage|pakket i beskyttende|næringsindhold|tilberedning|affald)"
)


def _items(part: str) -> list[str]:
    return [i for i in re.split(r"[,;]\s", part) if re.search(r"[^\W\d_]{2}", i)]


def _balanced(text: str) -> bool:
    return text.count("(") + text.count("[") == text.count(")") + text.count("]")


# A product sold as gluten-free may use these: cleaned wheat starch and gluten-free oats.
_FINE_WHEN_LABELLED = re.compile(r"hvede(?:stivelse|fibre?)\w*|havre\w*")
_NOT_GLUTEN_FREE = re.compile(r"\bikke\s+(?:\w+\s+)?gluten\s*-?\s*fri")


def read(
    raw: object, plain_food: Callable[[str], bool] = lambda text: False, labelled: bool = False
) -> Reading:
    """``plain_food``: says if a short text is only plain foods ("Hakket oksekød"), so a list
    with one or two ingredients can be believed too. ``labelled``: it is sold as gluten-free."""
    text = clean_text(raw).lower()
    if not text or len(text) > MAX_LENGTH:
        return Reading(Finding.UNREADABLE)
    if _NOT_GLUTEN_FREE.search(text):
        return Reading(Finding.GLUTEN, "gluten")

    trace = odd_warning = False

    def cut(m: re.Match[str]) -> str:
        nonlocal trace, odd_warning
        trace = trace or bool(_TRACE_GRAIN.search(_CLAIM.sub(" ", m[0])))
        odd_warning = odd_warning or bool(_NOT_A_WARNING.search(m[0]))
        return " "

    body = _MAY.sub(cut, text)
    cleaned = _CLEANED.search(body)
    body = _CLEANED.sub(" renset ", body)
    body = _CLAIM.sub(" ", body)
    if labelled:
        body = _FINE_WHEN_LABELLED.sub(" ", body)
    for pattern, word in _GRAIN_RE:
        if pattern.search(body):
            return Reading(Finding.GLUTEN, word, trace)
    if cleaned:
        return Reading(Finding.UNSURE, " ".join(cleaned[0].split()), trace)
    if odd_warning:
        return Reading(Finding.UNSURE, "en advarsel om spor", trace)
    if vague := _VAGUE.search(body):
        return Reading(Finding.UNSURE, vague[0], trace)

    whole = _reads_as_whole(body, plain_food)
    return Reading(Finding.CLEAN if whole else Finding.UNREADABLE, trace=trace)


def split_warnings(raw: object) -> tuple[str, str]:
    """The text without its trace warnings, and the warnings, both in small letters."""
    text = clean_text(raw).lower()
    if len(text) > MAX_LENGTH:
        return "", ""
    return _MAY.sub(" ", text), " ".join(m[0] for m in _MAY.finditer(text))


def is_whole(raw: object, plain_food: Callable[[str], bool] = lambda text: False) -> bool:
    """Whether the text reads as a whole ingredient list, whatever is in it."""
    body, _ = split_warnings(raw)
    return bool(body.strip()) and _reads_as_whole(body, plain_food)


def _reads_as_whole(body: str, plain_food: Callable[[str], bool]) -> bool:
    body = _HEADING.sub("", body.strip())
    lines = [ln.strip() for ln in body.splitlines() if ln.strip() and not _AFTER.match(ln.strip())]
    kept = "\n".join(lines)
    if not lines or not _balanced(kept) or _CUT_OFF.search(kept):
        return False
    listed = [_ABOUT.sub(" ", ln) for ln in lines]
    if any(len(_items(ln)) >= 3 and _LIST_SIGN.search(ln) for ln in listed):
        return True
    return all(plain_food(re.sub(r"[\d.,]+\s*%|[^\w\s]", " ", ln)) for ln in lines)
