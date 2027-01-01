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
from functools import lru_cache

from .short_lists import only_allergens, understood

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
    (r"(?<!bog)hvede|hved(?=m|g|s|k)", "hvede"),  # "HVEDMEL (72%)" stood on a real pack
    (r"(?<!bo)(?<!boh)(?<!bokh)vete", "hvede"),
    (r"(?<!buck)wheat|(?<!buch)weizen|\btarwe|\bfroment|\bfrumento|\btrigo\b|\bbl[ée]\b", "hvede"),
    (r"spelt|spelta|\bdinkel|\bfarro\b|[ée]peautre|espelta", "spelt"),
    (r"\bemmer|\benkorn|\beinkorn|kamut|khorasan|\bdurum|semulje|semolina|semule\b|triti[ck]ale", "hvedesort"),
    (r"\bgraham|couscous|bulgur|freekeh|seitan", "hvede"),
    # "frugt", "brug" and "rugeæg" are not rye
    (r"(?<![a-zæøå])rug(?!e|by)|rug(?=mel|sigte|kerne|flage|klid|brød|stivelse|malt|gryn|skår)", "rug"),
    (r"(?:fuldkorns|svedje|vinter|sammals)rug\b|\bråg|\brye\b|\broggen|\brogge\b|\bseigle|\bsegale", "rug"),
    (r"\bcenteno|\bsecale\b", "rug"),
    (r"\btriticum", "hvede"),
    (r"\bhordeum", "byg"),
    (r"(?<![a-zæøå])byg(?!ge|ni|d)|byg(?=mel|malt|gryn|kerne|flage)|(?:perle|fuldkorns|malt)byg", "byg"),
    (r"\bbarley|\bgerste?\b|\bgersten|\borge\b|\borzo\b|\bcebada", "byg"),
    # maltodextrin, maltose and maltitol are sugars, and not a sign of gluten
    (r"(?<!iso)(?<!s)(?<!sch)malt(?!o[ds]|i|a\b|es)", "malt"),
    (r"havre|\boats?\b|\boatmeal|\bhafer|\bavoine|\bavena\b|\bhaver(?:mout|vlok)", "havre"),
    (r"gluten", "gluten"),
]  # fmt: skip
_GRAIN_RE = [(re.compile(pattern), word) for pattern, word in _GRAIN]

# Wheat or barley that the rules count as harmless, or that is sold cleaned of gluten. The pack
# decides, so we ask.
_GRAIN_WORD = r"(?:hvede|byg)"
_CLEANED = re.compile(
    rf"gluten\s*-?\s*fri(?:t|e)?\s+(?:(?!(?:og|eller|samt|med)\b)\w+\s+)?(?:{_GRAIN_WORD}|havre)\w*"
    r"|(?:glu[ck]osesirup|glu[ck]ose|dextrose|druesukker|maltode[xk]s?trin)\s*"
    rf"(?:\(\s*(?:af |fra )?{_GRAIN_WORD}\s*\)|(?:af|fra)\s+{_GRAIN_WORD}\b)"
)

# Foods that normally hold gluten, when the list does not say what they are made of.
_VAGUE = re.compile(
    r"(?<![a-zæøå])(?:mel|flour|korn|cereal\w*|kornprodukt\w*|fuldkorn|klid|gryn|müsli|musli|"
    r"granola|øl|beer|rasp|panko|kiks|nudler|noodles|brød\w*|surdej|dej|tortilla\w*|(?<!sesam )(?<!tomat )pasta|makaroni|"
    r"spaghetti|(?:soja\s?sauce|sojasovs|soy sauce|shoyu)(?!\s*\((?:[^()]*,[^()]*so[jy]a|[^()]*so[jy]a[^()]*,))|teriyaki\w*|hoisin\w*|østers(?:sauce|sovs)|"
    r"panering|batter|tempura|\w*(?:vaffel|vafler)\w*|wafers?|waffles?|biscuits?|"
    r"(?!majs|ris)\w*kiks|kikse\w*|cookies?|brownies?|kagebund\w*|kagestykker|cornflakes|krymmel|miso|koji|"
    # Bread, dough and cake inside other words. "Johannesbrødkernemel" is a gum from a tree
    r"(?!johannes|marcipan)\w+brød\w*|\w*\w*krutoner?|crouton\w*|crackers?|digestives?|grissini|naan|"
    r"tvebakker?|kammerjunkere?|mat[sz]o\w*|\w*panering\w*|\w*paneret|\w+dej|surdejs\w*|(?:burger|pita)?boller?|"
    r"(?!ris|majs|kokos|marcipan)\w*kage(?:r|krummer?)?|(?:pizza|tærte|lagkage)bunde?|muffins?|croissants?|bagværk|"
    # Flour, pasta and noodles
    r"(?:fuldkorns|sigte|damp|bage)mel|tipo ?00|(?:hvidt|skibs)øl|ølgær|pilsner|"
    r"(?!ris|glas|majs|konjac|bønne|mungbønne)\w+nudler|(?!ris|glas)\w*nudel\w*|udon|ramen|somen|soba|sp(?:ae|ä)tzle|gnocchi|"
    r"pasta(?:skruer|rør|plader)|(?:fuldkorns|ægge|frisk )pasta|lasagne\w*|penne|fusilli|tagliatelle|farfalle|"
    r"ravioli|tortellini|cannelloni|rigatoni|linguine|fettuccine|fregola|ebly|tarhana|wonton\w*)(?![a-zæøå])"
    # It can have malt vinegar in it, unless its own list follows
    r"|\bworcester\w*(?:\s+sauce)?(?!\w|\s*[(\[]|\s+sauce)"
)

# The vague words that in a list mean wheat, unless it says of what ("rasp (majs)", "mel af ris")
# or that it is gluten-free. These are not asked about. "Pasta" may be a paste, so it is not here.
_MEANS_GLUTEN = re.compile(
    r"(?<![a-zæøå])(?<!ris )(?<!majs )(?<!mandel )(?<!kokos )(?<!kartoffel )(?<!tapioka )"
    r"(?<!boghvede )(?<!linse )(?<!ærte )(?<!kikærte )(?<!bønne )(?:mel|rasp|panko|(?!majs|ris)\w*kiks|kikse\w*|brød|krutoner?|crouton\w*|"
    r"(?:fuldkorns|sigte|damp|bage)mel|tipo ?00|surdejs?brød|makaroni|spaghetti|lasagneplader|"
    r"crackers?|digestives?|grissini|naan|tvebakker?|kammerjunkere?|cookies?|brownies?|biscuits?|"
    r"(?:\w*vaffel|\w*vafler)\w*|wafers?|croissants?|muffins?|bagværk|teriyaki\w*|hoisin\w*)"
    # "Mel* 64 % (majs*)" and "mel från bönor" say of what, too
    r"(?![a-zæøå])(?![*\s]*(?:\d[\d.,]*\s*%\s*)?(?:[(\[]|(?:af|fra|från|of)\b))"
)
_FREE_ONE = re.compile(r"gluten\s*-?\s*fri(?:t|e)?\s+\w+")


# The stores type the lists by hand. One letter wrong in these is asked about.
_OFTEN_MISTYPED = (
    "hvede", "hvedemel", "hvedegluten", "hvedestivelse", "hvedeklid", "hvedeprotein", "rugmel", "rugkerner",
    "bygmel", "bygmalt", "byggryn", "maltekstrakt", "havregryn", "havremel", "fuldkornshvede",
)  # fmt: skip
_REAL_WORDS = {"hede", "hvide", "hvidemel", "saltekstrakt"}


@lru_cache(maxsize=20_000)
def _mistyped(word: str) -> str | None:
    """The grain that ``word`` is one letter, or two swapped ones, away from."""
    if len(word) < 4 or word in _REAL_WORDS:
        return None
    for grain in _OFTEN_MISTYPED:
        long, short = (word, grain) if len(word) > len(grain) else (grain, word)
        if len(long) - len(short) > 1 or word == grain:
            continue
        if len(long) > len(short):
            near = any(long[:i] + long[i + 1 :] == short for i in range(len(long)))
        else:
            off = [i for i in range(len(long)) if long[i] != short[i]]
            near = len(off) == 1 or (
                len(off) == 2
                and off[1] == off[0] + 1
                and long[off[0]] == short[off[1]]
                and long[off[1]] == short[off[0]]
            )
        if near:
            return grain
    return None


_MAY = re.compile(
    r"(?:kan\s+(?:\w+\s+){0,2}?(?:indeholde|inneholde|innehålla|forekomme)|may\s+contain"
    r"|(?:små\s+)?spor\s+af|traces?\s+of"
    r"|(?:produceret|fremstillet|pakket|produceres|fremstilles|pakkes)\s+(?:på|i)\s+[^.;\n]{0,80}?"
    r"(?:håndterer|bruger|anvender|forarbejder|håndteres|bruges|anvendes))"
    r"(?:(?!\bindeholder\b|ingrediens)[^.;\n])*"
)
# "Rosiner (kan indeholde spor af nødder), olie": the warning ends with its bracket, and what comes
# after it is an ingredient that must be read.
_MAY_IN_BRACKETS = re.compile(
    r"\(\s*(?:kan\s+(?:\w+\s+){0,2}?(?:indeholde|inneholde|innehålla|forekomme)|may\s+contain"
    r"|(?:små\s+)?spor\s+af|traces?\s+of)[^()\[\]]*\)"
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
    r"^(?:\*?\s*rainforest alliance|yderligere information|opbevar|emballage|pakket i beskyttende|næringsindhold|tilberedning|affald)"
)


def _items(part: str) -> list[str]:
    return [i for i in re.split(r"[,;](?!\d)", part) if re.search(r"[^\W\d_]{2}", i)]


# Starch from wheat must be written as such, but we only lean on that when the list is well kept.
_ANY_STARCH = re.compile(r"(?<![\w-])(?:stivelse|stärkelse|starch)\b")


def _nothing_missing(text: str) -> bool:
    """A bracket that is never closed can mean that the text was cut off, also when a full stop was
    put after it. One closed too many is only a slip of the keyboard."""
    unclosed = text.count("(") + text.count("[") - text.count(")") - text.count("]")
    return not unclosed or unclosed < 0 and not _ANY_STARCH.search(text)


# "Farve (E150a), emulgator (E471), aroma": what is added to the food, but not the food.
_ADDITIVE = re.compile(
    r"\w*aroma(?:er|stof\w*)?|\w*farve(?:r|stof\w*)?|\w*emulgator\w*|stabilisator\w*|\w*surhedsregul\w*|"
    r"\w*lecithin\w*|\w*glycerid\w*|\w*fedtsyre\w*|antioxidant\w*|konserveringsmid\w*|"
    r"fortykningsmid\w*|geleringsmid\w*|smagsforstærker\w*|antiklumpningsmid\w*|\w*karamel|"
    r"carotener?|curcumin|annatto\w*|\w*(?:citrat|fosfat|karbonat|carbonat|sorbat|benzoat)\w*|citronsyre|"
    r"midler|middel|naturlige?|soja|mono|di|og|af|fra|med|indeholder|e|[a-f]|i+|\w"
)


# With the heading "Tilsætningsstoffer" these belong to the same half list.
_NEXT_TO_ADDITIVES = re.compile(
    r"tilsætningsstof\w*|alkohol\w*|vol|koffein|allergen\w*|mælk\w*|laktose|æg|sulfit\w*|svovldioxid|"
    r"nødder|mandler|soja\w*"
)


def _only_additives(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text)
    if "tilsætningsstof" in text:
        words = [w for w in words if not _NEXT_TO_ADDITIVES.fullmatch(w)]
        return all(_ADDITIVE.fullmatch(w) for w in words)
    if set(words) <= {
        "citronsyre",
        "natriumhydrogencarbonat",
        "natron",
        "e",
    }:  # sold as it is, for baking
        return False
    return all(_ADDITIVE.fullmatch(w) for w in words)


_NOT_GLUTEN_FREE = re.compile(r"\bikke\s+(?:\w+\s+)?gluten\s*-?\s*fri")


# "Hvedefri" says what is not in it, and Swedish and Norwegian "bovete" is buckwheat.
_WHEAT_FREE = re.compile(r"\b(?:hvede|hvete|vete)\s*-?\s*fri\w*")
_BUCKWHEAT = re.compile(r"\bbo[kg]?vete")
# What a product sold as gluten-free may name: starch, fibre, glucose syrup, malt and oats, and
# whatever the list itself calls gluten-free. Every other wheat, rye, barley or spelt is told.
_CEREAL = r"(?:hvede|hvete|vete|wheat|rug|byg|spelt)"
# A word between "glutenfri" and its grain. "Glutenfri og hvede" is wheat.
_BETWEEN = r"(?:(?!(?:og|eller|samt|med)\b)\w+\s+)?"
# The inside of a bracket that names no grain.
_NO_CEREAL = rf"(?:(?!{_CEREAL})[^()])*"
_FINE_WHEN_LABELLED = re.compile(
    rf"gluten\s*-?\s*fri(?:tt|t|e|a)?\s+{_BETWEEN}(?:{_CEREAL}|havre)\w*(?:\s*\({_NO_CEREAL}\))?"
    rf"|\b(?:(?!{_CEREAL})\w)+\s*\(\s*gluten\s*-?\s*fri{_NO_CEREAL}\)"
    rf"|\b{_CEREAL}\s*(?:strå)?(?:stivelse|fib(?:er|re)|malt|glu[ck]ose)\w*(?:\s*\(\s*gluten\s*-?\s*fri{_NO_CEREAL}\))?"
    r"|(?:stivelse|glu[ck]osesirup|glu[ck]ose|dextrose|druesukker|maltode[xk]s?trin|malt\s*ekstrakt|malt\w*)\s*"
    rf"(?:\(\s*(?:(?:baseret på|af|fra)\s+)?{_CEREAL}\s*\)|(?:baseret på|af|fra)\s+{_CEREAL}\b)"
    r"|havre\w*"
)


def read(
    raw: object, plain_food: Callable[[str], bool] = lambda text: False, labelled: bool = False
) -> Reading:
    """``plain_food``: says if a short text is only plain foods ("Hakket oksekød"), so a list
    with one or two ingredients can be believed too. ``labelled``: it is sold as gluten-free."""
    text = clean_text(raw).lower()
    if not text or len(text) > MAX_LENGTH:
        return Reading(Finding.UNREADABLE)
    text = _BUCKWHEAT.sub("boghvede", _WHEAT_FREE.sub(" ", text))
    if _NOT_GLUTEN_FREE.search(text):
        return Reading(Finding.GLUTEN, "gluten")

    trace = odd_warning = False

    def cut(m: re.Match[str]) -> str:
        nonlocal trace, odd_warning
        trace = trace or bool(_TRACE_GRAIN.search(_CLAIM.sub(" ", m[0])))
        odd_warning = odd_warning or bool(_NOT_A_WARNING.search(m[0]))
        return " "

    body = _MAY.sub(cut, _MAY_IN_BRACKETS.sub(cut, text))
    if labelled:
        body = _FINE_WHEN_LABELLED.sub(" ", body)
    cleaned = _CLEANED.search(body)
    body = _CLEANED.sub(" renset ", body)
    free_left_out = _FREE_ONE.sub(" ", body)
    body = _CLAIM.sub(" ", body)
    for pattern, word in _GRAIN_RE:
        if pattern.search(body):
            return Reading(Finding.GLUTEN, word, trace)
    if cleaned:
        return Reading(Finding.UNSURE, " ".join(cleaned[0].split()), trace)
    if odd_warning:
        return Reading(Finding.UNSURE, "en advarsel om spor", trace)
    if (
        not labelled
        and not _CLAIM.search(free_left_out)
        and (sure := _MEANS_GLUTEN.search(_CLAIM.sub(" ", free_left_out)))
    ):
        return Reading(Finding.GLUTEN, sure[0], trace)
    if vague := _VAGUE.search(body):
        return Reading(Finding.UNSURE, vague[0], trace)
    for word in re.findall(r"[a-zæøå]+", body):
        if _mistyped(word):
            return Reading(Finding.UNSURE, word, trace)

    whole = _reads_as_whole(body, plain_food)
    return Reading(Finding.CLEAN if whole else Finding.UNREADABLE, trace=trace)


def split_warnings(raw: object) -> tuple[str, str]:
    """The text without its trace warnings, and the warnings, both in small letters."""
    text = clean_text(raw).lower()
    if len(text) > MAX_LENGTH:
        return "", ""
    inside = [m[0] for m in _MAY_IN_BRACKETS.finditer(text)]
    text = _MAY_IN_BRACKETS.sub(" ", text)
    return _MAY.sub(" ", text), " ".join([*inside, *(m[0] for m in _MAY.finditer(text))])


def is_whole(raw: object, plain_food: Callable[[str], bool] = lambda text: False) -> bool:
    """Whether the text reads as a whole ingredient list, whatever is in it."""
    body, _ = split_warnings(raw)
    return bool(body.strip()) and _reads_as_whole(body, plain_food)


def _lines(body: str) -> list[str]:
    lines = _HEADING.sub("", body.strip()).splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not _AFTER.match(ln.strip())]


def _long(lines: list[str]) -> bool:
    listed = [_ABOUT.sub(" ", ln) for ln in lines]
    return any(len(_items(ln)) >= 3 and _LIST_SIGN.search(ln) for ln in listed)


# What is in a bracket is said about one item.
_ADDED = re.compile(r"[(\[][^()\[\]]*[)\]]")

_SHARE = re.compile(r"(\d{1,3}(?:[.,]\d{1,2})?)\s*%")


def adds_up(text: str) -> bool:
    """Whether the shares outside the brackets are 100 % together, so nothing can be left out."""
    while (outer := re.sub(r"[(\[][^()\[\]]*[)\]]", " ", text)) != text:
        text = outer
    shares = [float(n.replace(",", ".")) for n in _SHARE.findall(text)]
    return len(shares) > 1 and abs(sum(shares) - 100) <= 0.5


def _reads_as_whole(body: str, plain_food: Callable[[str], bool]) -> bool:
    lines = _lines(body)
    kept = "\n".join(lines)
    if adds_up(kept):  # a comma at the end is then no sign of more
        kept = kept.rstrip(" ,;")
    if not lines or not _nothing_missing(kept) or _CUT_OFF.search(kept) or _only_additives(kept):
        return False
    if _long(lines):
        return True
    return (
        all(plain_food(re.sub(r"[\d.,]+\s*%|[^\w\s]", " ", ln)) for ln in lines)
        or understood(kept, plain_food)
        or _short_items(kept)
    )


# These leave the list open: it may go on, or name only a group of things.
_OPEN_ENDED = re.compile(
    r"\b(?:og|eller|kogt|stegt|røget|grillet|krydret|marineret|tilsat|lage|indeholder)\b|[:=]|"
    r"blanding|krydderi(?!urt|eddike)|protein|aroma|farvestof|tilsætning|\.\.\.|…|\s-\s|"
    # These are made of several things, and a whole list says which. Beer and wine name too little.
    r"chokolade|nougat|marcipan|pasta|gluten|creme|fyld|glasur|overtræk|malt|humle"
)
# Words of a sentence about the product. A list has none.
_SENTENCE = re.compile(
    r"\b(?:er|den|det|de|vores|din|dit|du|vi|til|som|en|et|kan|har|giver|server\w*|nyd|brug|perfekt|"
    r"lækker\w*|smag\w*|god|godt)\b|[.!?]\s+\w"
)


def _short_items(text: str) -> bool:
    """Two or more short things with commas between is a whole list, also with words we do not
    know: "Hummer (skaldyr), salt". Never a line that only names allergens."""
    if only_allergens(text):
        return False
    flat = _ADDED.sub(" ", text.replace("\n", ", "))
    items = [i for i in _items(flat) if i.strip()]
    if len(items) < 2 or _SENTENCE.search(text) or _OPEN_ENDED.search(text):
        return False
    return all(len(re.findall(r"[^\W\d_]+", i)) <= 4 for i in items)


def says_too_little(raw: object, name: str) -> bool:
    """Whether a list is so short that it can leave out what the name tells of: "Kyllingebryst" on
    "Kyllingebryst m. pesto", or only the allergen "Mælk" on something else than milk."""
    body, _ = split_warnings(raw)
    lines = _lines(body)
    if _long(lines):
        return False
    text = re.sub(r"\*\s*=.*", "", "\n".join(lines))  # "* = økologisk" is not an ingredient
    if _MILK_ONLY.search(name) and re.match(r"\W*(?:\w+ )?mælk\b", text):
        return bool(_MORE_IN_IT.search(name) or _MADE_WITH_MORE.search(name))
    if re.search(r"\btahina?\b", name) and "sesam" in text and not _MORE_IN_IT.search(name):
        return False
    if only_allergens(text) and not any(w[:4] in name for w in re.findall(r"[^\W\d_]{2,}", text)):
        return not (re.search(r"nød|peanut", name) and re.search(r"nød|mandel|mandler", text))
    items = len(_items(text.replace("\n", ", ").replace(" og ", ", ")))
    if items < 3 and _MADE_WITH_MORE.search(name):
        return True
    if items > 1:
        return False
    # "Kværn m. havsalt": what the list names is not left out of it.
    for word in re.findall(r"[^\W\d_]{4,}", text):
        name = name.replace(word, "")
    return bool(_MORE_IN_IT.search(name)) and not re.search(r"kaffe(?!ekstrakt)|\bte\b", text)


# "Mælk, mælkesyrekultur" is all there is in plain butter, and not only its allergen.
_MILK_ONLY = re.compile(r"\b(?:smør|cheddar|ymer|skyr|yoghurt|tykmælk)\b")
# Breaded, minced with crumbs, stuffed or thickened: never made of one or two things, so "Kylling"
# on nuggets is not the list.
_MADE_WITH_MORE = re.compile(
    r"grød(?!ris)|nugget|schnitzel|snitzel|fiskepind|karbonade|krebinet|frikadelle|fish ?stick|(?<!sukker )sticks?\b|popcorn(?! ?majs)|"
    r"hot ?wing|dumpling|gyoza|falafel|burger|bøffer af grønt|grøn\w*bøf|postej|bearnaise|hollandaise|"
    r"pølse|medister|kroket|krokett|løgringe|onion ring|calamar|cheese ?top|ostehaps|\bbites?\b|"
    r"(?<!te m. )lakrids(?!rod|pulver)|flødekartof|sprød|(?<!wildly )crisp|crunchy (?!peanut)|paner|indbagt|tempura|cordon|kiev|"
    r"fars\b|farsbrød|kødboller|\w*boller\b|deller\b|kebab|gyros|gratin|lasagne|tærte|\bpie\b|rulle\b|ruller\b|"
    r"sauce|sovs|suppe|bouillon|dressing|remoulade|pesto|hummus|salat m|færdigret|\bret\b|budding|"
    r"dessert|(?<!knust )\bis\b|flødeis|konfekt|bolsje|vingummi|chokolade(?!smag|overtræk)|\bbar\b|vegetar|vegansk|plantebaser"
)
# Signs in a name that there is more in the product than one thing.
_MORE_IN_IT = re.compile(
    r"(?:^|[\s/])(?:m\.|m/(?=\s*\w{2})|med\b)(?=\s*\w)(?!\s*(?:skind|ben\b|rygben|top\b|stilk|sten\b|blade|fedt|skal\b|skank\b|ryg\b|bimørbrad|groft|\d|[,/]))|"
    r"marin|krydret|krydder(?!urt|i\b|ier\b)|paner|sauce|sovs|dressing|fyld|indbagt|smag\b|gratin|suppe|færdig|"
    r"glasur|sprød|\bmix\b|blanding|coat|crisp|crunch|snack|latte|macchiato|cappuccino|\bbar\b|bouillon|\bfond\b|pulver til"
)
