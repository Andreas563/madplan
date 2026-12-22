"""Is this product the food on our list?

The stores' search is loose: "cashewnødder naturel" finds natural yoghurt, and "bananer" finds
banana shallots. We only accept a product when every word we ask for is there as a whole word
(or in a compound we know), and the product is not another form or mix of the food.
Words come from real answers from nemlig.com (December 2026).
"""

from __future__ import annotations

import re
from itertools import pairwise

_TOKEN = re.compile(r"[^\W\d_]+")
_IGNORED = {
    "glutenfri", "glutenfrit", "frisk", "friske", "dåse", "frost", "naturel", "pillede",
    "bundt", "skiver", "af", "i", "og",
}  # fmt: skip
# The same food under another name (all stems, see ``_stem``).
_ALSO = {
    "squash": ("courget",),
    "laksefilet": ("laksestyk",),
    "klementin": ("clementin",),
    "bladselleri": ("blegselleri",),
    "svinekød": ("grisekød",),
    "svinemørbrad": ("mørbrad",),
    "pasta": ("fusilli", "spaghetti", "penn", "majspasta"),
    "rugbrød": ("kernebrød", "solsikkebrød"),
    "brød": ("kernebrød", "solsikkebrød", "specialbrød", "baguet"),
    "majstortilla": ("tacoskal",),
}
# What to search for when the list line itself finds nothing.
_SEARCH = {
    "squash": "courgette",
    "bladselleri": "blegselleri",
    "svinemørbrad": "mørbrad af gris",
    "majstortilla": "tacoskaller",
    "brød": "glutenfrit rugbrød",
}
_EXTRA = re.compile(r"\s(?:m\.|med\s).*")
_IN = re.compile(r"\si\s.*")  # what the food lies in
_PREFIX = (
    "frilands", "skrabe", "mørk", "skal", "koldtvands", "koldvands", "split", "grøntsags",
    "hønse", "økse",
)  # fmt: skip
_SUFFIX = ("filet", "stykker")
_CHEESES = {"feta", "mozzarella", "parmesan", "cheddar", "gouda", "halloumi", "brie", "emmentaler"}
# Another form of the food, or another animal: only fits when the list asks for it.
_OTHER_FORM = re.compile(
    r"hakke|flåe|sylte|soltørre|kogte|granulat|pulver|stødt|tørre|riste|bagt|grise|svine|okse|"
    r"kalve|lamme|kylling|juice|nektar|dressing|suppe|snack|nudler|røget|røgede|\bsød(?=e?\s)"  # sweet potatoes are not potatoes
)
_SAME_ANIMAL = {"svine": "grise"}


def _stem(word: str) -> str:
    for ending in ("erne", "ene", "er", "en", "e", "r", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[: -len(ending)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] else word


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _wanted(text: str) -> list[str]:
    return [w for w in _tokens(text) if w not in _IGNORED and len(w) > 1]


def _forms(token: str) -> set[str]:
    forms = {_stem(token)}
    for prefix in _PREFIX:
        if token.startswith(prefix) and len(token) > len(prefix):
            forms.add(_stem(token[len(prefix) :]))
    for suffix in _SUFFIX:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            forms.add(_stem(token[: -len(suffix)]))
    if token.endswith("ost") and token[:-3] in _CHEESES:  # "fetaost", but "chiliost" is no chili
        forms.add(_stem(token[:-3]))
    return forms


def same_food(wanted: str, product: str) -> bool:
    """Whether ``product`` (a store's name) is the food ``wanted`` (a name on our list)."""
    # "Oliventapanade m. feta" is not feta: what comes after "med" is only an extra.
    head = _EXTRA.sub("", product.lower())
    if " i " not in wanted.lower():  # "Makrelfilet i tomat" is not tomatoes
        head = _IN.sub("", head)
    words, tokens = _wanted(wanted), _tokens(head)
    if not words:
        return False
    mix = " og " in product.lower() and not re.search(r"skind og ben|- og ", product.lower())
    if mix and " og " not in wanted.lower():
        return False  # such as "Ærter og gulerødder"
    found = {f for t in tokens for f in _forms(t)}
    joined = {_stem(a + b) for a, b in pairwise(tokens)}

    def has(word: str) -> bool:
        stem = _stem(word)
        return stem in found or stem in joined or any(a in found for a in _ALSO.get(stem, ()))

    if not all(has(w) for w in words) and _stem("".join(words)) not in found:
        return False
    asked = set(_OTHER_FORM.findall(wanted.lower()))
    asked |= {_SAME_ANIMAL[a] for a in asked if a in _SAME_ANIMAL}
    return set(_OTHER_FORM.findall(product.lower())) <= asked


# Compounds that end in the word but are another product: "kokosmælk" is not milk.
_NOT_THE_SAME = {
    "mælk": r"kokos|havre|soja|mandel|\bris|kakao|kærne|konden|nødde?mælk|chokolade|moder|drik",
    "smør": r"jordnød|peanut|kakao|mandel|nødde|hvidløg|krydder|smørbar",
    "kaffe": r"iskaffe|likør|creamer|filtre?\b|kapsel|kapsler|fløde",
    "te": r"iste\b|kande|lys",
    "sukker": r"vanill|perle|kandis|mandel|ærte|fri\b",
    "æg": r"påske|chokolade|marcipan|farve",
    "salt": r"lakrids|opvask|bade|vej|chips|mandler|smør|nødder",
}


def same_grocery(wanted: str, product: str) -> bool:
    """Looser than ``same_food``, for everyday goods the household types itself: "mælk" is also
    "Letmælk", and "kaffe" is "Mørkristet kaffe". The household sees which product was chosen."""
    words = _wanted(wanted)
    head = _EXTRA.sub("", product.lower())
    if " i " not in wanted.lower():  # "Tun i olie" is not oil
        head = _IN.sub("", head)
    tokens = _tokens(head)
    if not words:
        return False
    for word in words:
        other = _NOT_THE_SAME.get(word)
        if other and re.search(other, product.lower()) and not re.search(other, wanted.lower()):
            return False
        stem = _stem(word)
        long = len(word) >= 4 or word == "ost"
        if not any(
            stem in _forms(t) or (long and (t.endswith(word) or _stem(t).endswith(stem)))
            for t in tokens
        ):
            return same_food(wanted, product)
    return True


def search_query(wanted: str) -> str:
    """Words to search the store for, e.g. "bladselleri" -> "blegselleri"."""
    words = _wanted(wanted)
    query = _SEARCH.get(_stem(words[0]), " ".join(words)) if len(words) == 1 else " ".join(words)
    if "glutenfri" in wanted.lower() and "glutenfri" not in query and query != "tacoskaller":
        query = f"glutenfri {query}"
    return query
