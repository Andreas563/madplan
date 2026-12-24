"""Whether a text names the food that someone wrote: "jordskokker" is also "jordskok".

Used for taste: what they like, do not like, wish for and never buy. It knows the Danish endings
(tomat, tomater, tomaterne), the double consonant (jordskok, jordskokker), the lost "e" (kartoffel,
kartofler), the changed vowel (gulerod, gulerødder), and compounds (løg in "rødløg", tomat in
"tomatsuppe"). A plain "is it part of the text" goes wrong in Danish: "is" is in "ris", and "ost" is
in "kost". Words that only look alike are listed here.

What the household writes is compared letter by letter and never becomes a pattern, so no text can
make the server hang. This is taste, not safety: gluten and allergies have their own checks.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache
from itertools import pairwise

MAX_WORD = 80  # longer is not a food

_TOKEN = re.compile(r"[^\W\d_]+")
_ENDINGS = (
    "", "e", "en", "et", "er", "ne", "ene", "erne", "n", "r", "ens", "ets", "ernes", "enes",
)  # fmt: skip
_AFTER_VOWEL = ("n", "r", "ne")  # suppen, supper
# These only say how the food is. "Hvide" in "hvide bønner" is not "hvidløg", and "røde" is not in
# "brød", so they are never part of a compound.
_LOOKS = {
    "hvid", "rød", "grøn", "gul", "sort", "brun", "sød", "sur", "salt", "stærk", "mild", "varm",
    "kold", "frisk", "røget", "stegt", "kogt", "bagt", "ristet", "hakket", "revet", "tørret",
    "syltet", "hel", "stor", "små", "fed", "mager", "glutenfri", "laktosefri", "økologisk",
}  # fmt: skip
# Another vowel in the plural. Matched on the end of the word: "gulerødder", "vildænder".
_VOWEL = [
    (re.compile(r"rødder(?:ne)?$"), "rod"),
    (re.compile(r"(^|vild|grav|grå)ænder(?:ne)?$"), r"\1and"),
    (re.compile(r"(^|vild|grå)gæs(?:sene)?$"), r"\1gås"),
]
_VOWELS = set("aeiouyæøåéü")

# The same food under another name.
_SAME = [
    {"svampe", "champignon", "østershatte", "shiitake", "kantareller", "portobello"},
    {"soja", "tamari"},
    {"squash", "courgette", "zucchini"},
    {"bladselleri", "blegselleri"},
    {"avocado", "avokado"},
    {"yoghurt", "yogurt"},
    {"kalvekød", "kalv"},  # "Hakket kalv & flæsk"
]
_ONE_WAY = {"champignon", "østershatte", "shiitake", "kantareller", "portobello", "tamari"}

# Compounds that end like a food but are another one, or no food: "and" in "vand".
_NOT_LAST = {
    "løg": ("hvidløg", "purløg"),
    "nød": ("muskatnød",),
    "ært": ("kikært", "flækært", "tært", "hjært"),
    "kommen": ("spidskommen",),
    "kage": ("pandekage", "kødkage", "riskage", "fiskekage"),
    "olie": ("broccoli", "mongoliet"),
    "porre": ("singapore",),
    "mælk": ("kokosmælk", "mandelmælk", "sojamælk", "havremælk", "rismælk"),
    "æble": ("granatæble",),
    "smør": ("jordnøddesmør", "peanutsmør", "kakaosmør", "mandelsmør", "nøddesmør"),
    "ris": ("lakris", "gris", "pris", "paris"),
    "vin": ("svin",),
    "and": ("vand", "mand", "land", "strand", "sand", "brand", "koriand", "blend"),
    "hvede": ("boghvede",),
    "ost": ("kost", "most", "frost", "post", "toast"),
    "mel": ("karamel", "caramel", "kamel", "omelet", "bechamel"),
    "lam": ("islam", "slam"),
    "rom": ("krom",),
    "kål": ("skål",),
    "ret": ("skarret",),
}
# Two letters end too many words, so these are named: "spejlæg", but not "pålæg".
_SHORT_LAST = {
    "æg": ("spejl", "vagtel", "høns", "hønse", "kyllinge", "påske", "frilands", "skrabe"),
    "is": ("fløde", "vanilje", "soft", "vand", "chokolade", "jordbær", "sorbet"),
    "te": ("urte", "is", "mynte"),
}
# What follows a short word in a compound of the same food: "ostesauce", "andebryst". For a longer
# word anything may follow.
_AFTER_SHORT = (
    "frø", "blad", "stilk", "kvist", "pulver", "flage", "filet", "fed", "knold", "kerne",
    "stykke", "bryst", "lår", "overlår", "vinge", "kød", "olie", "juice", "saft", "skal", "puré",
    "pure", "pasta", "bundt", "skive", "tern", "ring", "suppe", "salat", "gryde", "gryderet",
    "ret", "fad", "sauce", "sovs", "steg", "frikadelle", "delle", "burger", "bolle", "spyd", "mad",
    "kage", "tærte", "lasagne", "pie", "wok", "taco", "wrap", "sandwich", "mørbrad", "kotelet",
    "schnitzel", "hak", "fars", "kæbe", "skank", "culotte", "pølse", "postej", "rogn", "mos",
    "bønne", "spire", "kolbe", "tartar", "omelet", "blomme", "hvide", "nudel", "dressing", "creme",
    "bøf", "ben", "krebinet", "krokette", "gratin", "rulle", "smørrebrød", "grød", "ragout", "curry",
    "brød", "fondue", "crumble", "topping", "pandekage", "sild", "terrin", "paté", "chips",
)  # fmt: skip
_AFTER_LONG = ("mel", "ris", "dip")  # three letters are otherwise too few to tell
# Compounds that begin with a food but are another one.
_NOT_FIRST = {
    "peber": ("frugt", "rod", "mynte", "kage"),
    "oliven": ("olie",),
    "sukker": ("ært", "majs"),
    "citron": ("græs", "melisse", "syre"),
    "kartoffel": ("mel",),
    "vindrue": ("kerneolie",),
    "suppe": ("urt", "høne"),
    "bønne": ("spire",),
    "ris": ("nudel",),
    "paneer": ("ret",),
    "appelsin": ("blomst",),
}
# "Kødfri" has none of it, and vinegar or starch does not taste of what it is made of.
_NEVER_AFTER = {"fri", "frit", "frie", "eddike", "stivelse"}
# How a Danish word can begin. "Tamarind" is not "tamari" and "nd".
_START = re.compile(
    r"[^\W\d_]?[aeiouyæøåéü]|[bfgkp][lr]|[dtvw]r|[fghk]n|[bdfhkpst]j|[hkst]v|s[cfhklmnpt]|ps|[ct]h"
)


def _undouble(word: str) -> str:
    return word[:-1] if len(word) > 2 and word[-1] == word[-2] else word


@lru_cache(maxsize=20_000)
def _bases(word: str) -> frozenset[str]:
    """What is left of a word when each ending it could have is taken off."""
    for pattern, singular in _VOWEL:
        word = pattern.sub(singular, word)
    found = set()
    for ending in (*_ENDINGS, "s", "t"):
        if not word.endswith(ending):
            continue
        base = word[: len(word) - len(ending)]
        if ending == "s":  # tacos, but not "laks"
            fits = len(base) >= 4
        elif ending == "t":  # grønt, but not "salat"
            fits = base in _LOOKS
        else:
            fits = len(base) >= 2 and (ending not in _AFTER_VOWEL or base[-1] in _VOWELS)
        if fits:
            found.add(_undouble(base))
            if ending in ("", "en", "s") and re.search(r"[^aeiouyæøå]e[lr]$", base):
                found.add(_undouble(base[:-2]) + base[-1])  # kartoffel: kartofl(er)
    return frozenset(found)


def _same_word(a: str, b: str) -> bool:
    """Whether two words are the same word with another ending. One of them, or what they share,
    must be a word by itself: at least two letters."""
    return a == b or bool(_bases(a) & _bases(b))


def _in_list(word: str, listed: Iterable[str]) -> bool:
    return any(_same_word(word, w) for w in listed)


def _rules(word: str, rules: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    return next((v for k, v in rules.items() if _same_word(word, k)), ())


def _is_last(word: str, token: str) -> bool:
    """ "Rødløg" is a kind of "løg"."""
    not_last, short = _rules(word, _NOT_LAST), _rules(word, _SHORT_LAST)
    roots = _bases(word)
    for base in _bases(token):
        if any(base.endswith(b) for other in not_last for b in _bases(other) if len(b) > 3):
            return False
    for base in _bases(token):
        for root in roots:
            rest = base[: -len(root)] if base.endswith(root) else ""
            if short:
                if rest in short:
                    return True
            elif len(root) >= 3 and len(rest) >= 2 and _VOWELS & set(rest):
                return True
    return False


def _roots(word: str) -> set[str]:
    """What a compound with the word can begin with: "kartofler" gives also "kartoffel"."""
    bases = _bases(word)
    whole = {b[:-1] + more + b[-1] for b in bases if b[-1] in "lr" for more in ("e", b[-2] + "e")}
    return {r for r in {word, *bases, *whole} if len(r) >= 2}


def _is_first(word: str, token: str) -> bool:
    """ "Tomatsuppe" is made of "tomat"."""
    long = len(word) >= 5
    found: list[tuple[str, set[str]]] = []
    for root in _roots(word):
        if not token.startswith(root):
            continue
        rest = token[len(root) :]
        if rest[:1] == root[-1] and rest[1:2] == "e":  # jordskok-k-e-suppe
            rest = rest[1:]
        links = {rest[len(x) :] for x in ("e", "s", "er", "en") if rest.startswith(x)}
        found.append((root, {r for r in {rest, *links} if len(r) > 2}))
    rests = {r for _, more in found for r in more}
    if rests & _NEVER_AFTER or any(_in_list(r, _rules(word, _NOT_FIRST)) for r in rests):
        return False
    return any(
        long
        and len(root) >= 4
        and len(r) >= 4
        and _START.match(r)
        or _in_list(r, _AFTER_SHORT)
        or long
        and r in _AFTER_LONG
        for root, more in found
        for r in more
    )


@lru_cache(maxsize=2000)
def _names_for(word: str) -> tuple[str, ...]:
    for group in _SAME:
        if _in_list(word, group):
            if _in_list(word, _ONE_WAY):  # who does not like shiitake may like champignon
                return (word,)
            return (word, *sorted(w for w in group if not _same_word(w, word)))
    return (word,)


@lru_cache(maxsize=200_000)
def same(word: str, token: str) -> bool:
    """Whether one word of a text is the food ``word``. Both in small letters."""
    if _in_list(word, _LOOKS):
        return _same_word(word, token)
    return any(
        _same_word(w, token) or _is_last(w, token) or _is_first(w, token) for w in _names_for(word)
    )


def _clean(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()  # an iPhone can send "å" as two signs


@lru_cache(maxsize=20_000)
def _tokens(text: str) -> tuple[str, ...]:
    return tuple(_TOKEN.findall(_clean(text)))


@lru_cache(maxsize=2000)
def _asked(word: str) -> tuple[str, ...]:
    return tuple(_TOKEN.findall(_clean(word[:MAX_WORD])))


def names(word: str, text: str, near: bool = False) -> bool:
    """Whether ``text`` names the food ``word``. Every part of "grønne bønner" must be there.
    ``near``: and close together, for a text with several foods in it."""
    parts, tokens = _asked(word), _tokens(text)
    if not parts:
        return False
    if len(parts) == 1 and len(tokens) == 1:
        return same(parts[0], tokens[0])
    if len(parts) > 1 and any(_same_word("".join(parts), t) for t in tokens):
        return True  # "creme fraiche" and "cremefraiche"
    if len(parts) == 1 and any(_same_word(parts[0], a + b) for a, b in pairwise(tokens)):
        return True
    size = len(parts) + 1 if near else len(tokens)
    windows = [tokens[i : i + size] for i in range(max(1, len(tokens) - size + 1))]
    return any(all(any(same(p, t) for t in w) for p in parts) for w in windows)


def found_in(text: str, words: Iterable[str]) -> str | None:
    """The first of ``words`` that ``text`` names."""
    return next((w for w in words if names(w, text)), None)
