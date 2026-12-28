"""Is this product the food on our list?

The stores' search is loose: "cashewnødder naturel" finds natural yoghurt, and "bananer" finds
banana shallots. We only accept a product when every word we ask for is there as a whole word
(or in a compound we know), and the product is not another form or mix of the food.
Words come from real answers from nemlig.com (December 2026).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache
from itertools import pairwise
from typing import Any, NamedTuple

from .units import parse_size

_TOKEN = re.compile(r"[^\W\d_]+")
_IGNORED = {
    "glutenfri", "glutenfrit", "frisk", "friske", "dåse", "frost", "frosne", "naturel", "pillede",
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
    "vindru": ("dru",),
    "kirsebærsauc": ("kirsebærsov",),
    "ansjos": ("ansjosfilet",),
    "jordnød": ("peanut",),
    "jordnøddesmø": ("peanutbut",),
    "ketchup": ("tomatketchup",),
    "surkål": ("sauerkraut",),
    "polenta": ("majsgryn",),
    "majsmel": ("fuldkornsmajsmel",),
    "rasp": ("majsrasp",),
    "kik": ("digestiv",),
    "miso": ("misopasta",),
    "balsamico": ("balsamicoeddik",),
    "wasabi": ("wasabipasta",),
    "nori": ("tang",),
    "stegeflæsk": ("flæsk",),
    "oksebøf": ("entrecot", "ribey", "højrebsbøf", "tykstegsbøf"),
}
# The same food under a name of other words.
_ALSO_NAMED = {
    "grønne bønner": re.compile(r"\bharicots? verts?\b"),
    # Any kind will do. "Hønsebouillonterninger" and "Oksebouillon" are one word.
    "bouillon": re.compile(r"\b(?:hønse?|kyllinge?|okse|grøntsags?|grønt|urte)?bouillon"),
    "gule flækærter": re.compile(r"\bgule ærter\b|\bflækærter\b"),
    "syltede agurker": re.compile(r"\bcornichon"),
    "kyllingevinger": re.compile(r"\bhot wings\b"),
    # The ordinary ones are thickened with wheat, and this is sold for the same use without it.
    "madlavningsfløde": re.compile(r"\bcremefine\b(?!.*pisk)"),
    # Names from the stores' whole range, December 2026.
    "parmesan": re.compile(r"\bparmigiano\b|\bgrana padano\b"),
    "hjertesalat": re.compile(r"\bromaine ?salat\b"),
    "oksekød tern": re.compile(r"\bgullasch\b(?!.*(?:gris|svin|kalv|suppe|krydder|sauce))"),
    "brune ris": re.compile(r"\bbrune fuldkornsris\b"),
    "babyspinat": re.compile(r"^(?:øko\.? )?spinat\b"),
    "knoldselleri": re.compile(r"^(?:øko\.? |danske? )*selleri\b"),
}
# Asked for in December 2026: pork may also be veal, or the two together ("Hakket kalv & flæsk"). Only
# minced, and not the other way round.
_PORK_OR_VEAL = re.compile(
    r"^(?=.*\bhakket\b)(?=.*\b(?:gris|svin|kalv|flæsk))"
    r"(?!.*(?:okse|lam|kylling|kalkun|vildt|hjort|lever|spæk|svær|hjerter|nyre|salsiccia|grønt|paner|krydr|marine|bøf|bolle|"
    r"frikadel|deller|pølse|suppe|sauce|ret\b|\bi\s|\bm(?:ed\b|\.|/)))"
)
_MINCED_PORK = {"hakket svinekød", "hakket grisekød"}
# The ordinary kind, for a list without "glutenfri" (see ``ordinary.py``). A gluten-free list asks
# for less here, as few of these are sold gluten-free.
_ORDINARY = {
    "brød": re.compile(
        r"\b(?!knæk|hotdog|pølse|hvidløg|banan|pita|burger|nan)\w*brød\b|baguette|ciabatta"
    ),
    "rugbrød": re.compile(r"\b\w*rugbrød\b"),
    "pasta": re.compile(r"\b(?:penne|fusilli|spaghetti|tagliatelle|farfalle|rigatoni|makaroni)\b"),
    "pølser": re.compile(r"\b(?!spege|medister|cocktail|lever)\w*pølser\b"),
    "sojasauce": re.compile(r"\bso[jy]a ?sauce\b"),
    "hvedenudler": re.compile(r"\budon\b|\b(?:hvede|ægge?)?nudler\b"),
    "barbecuesauce": re.compile(r"\b(?:bbq|barbecue) ?sauce\b"),
    "kiks": re.compile(r"\b\w*kiks\b"),
}
# What to search for when the list line itself finds nothing.
_SEARCH = {
    "squash": "courgette",
    "bladselleri": "blegselleri",
    "svinemørbrad": "mørbrad af gris",
    "majstortilla": "tacoskaller",
    "brød": "glutenfrit rugbrød",
    "vindru": "druer",
    "grønne bønner": "haricots verts",
    # The stores rarely write "glutenfri" on it, and then give bread. The list of ingredients tells.
    "bouillon": "bouillon",
    "jordnød": "peanuts",
    "jordnøddesmø": "peanutbutter",
    "surkål": "sauerkraut",
    "polenta": "majsgryn",
    "gule flækærter": "gule ærter",
    "kyllingeving": "hot wings",
    "oksebøf": "entrecote",
}
_EXTRA = re.compile(r"\s(?:[mu]\.|[mu]/|med\s|uden\s).*")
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
    r"kalve|lamme|kylling|paner|juice|nektar|dressing|suppe|snack|nudler|røget|røgede|\bsød(?=e?\s)"  # sweet potatoes are not potatoes
)
_SAME_ANIMAL = {"svine": "grise"}
# Set phrases that only look like a mix of two foods.
_ONE_PHRASE = re.compile(r"heat & eat|saltet og tørret")
_MINCED = re.compile(r"\bhk\.? ?(?=\w)")  # REMA 1000 writes "HK. OKSEKØD 8-12%"


# The singular of these is another stem than the plural: "kartoffel" and "kartofler".
_SINGULAR = {
    "kartoffel": "kartofl", "mandel": "mandl", "nudel": "nudl", "dadel": "dadl", "gaffel": "gafl",
    "gulerod": "gulerød", "peberrod": "peberrød",
}  # fmt: skip


def _stem(word: str) -> str:
    for one, stem in _SINGULAR.items():
        if word.endswith(one):
            return word[: -len(one)] + stem
    for ending in ("erne", "ene", "er", "en", "e", "r", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[: -len(ending)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] else word


# Another product that shares the name. Found with real answers from the stores (December 2026):
# "Asparges kartofler", "Dadler i bacon", "Salvi" (pastilles) and "Staedtler Noris" (pencils).
_NOT_WITH = {
    _stem(word): re.compile(pattern)
    for word, pattern in {
        "asparges": r"kartof",
        "balsamico": r"glaze|creme|dressing",
        "barbecuesauce": r"honey|chipotle",
        "dadler": r"bacon|lakrids",
        "granatæble": r"lakrids|pastil",
        "honning": r"melon|chili",
        "oksekød": r"\bgrønt\b",  # "HK. OKSEKØD, 35% GRØNT"
        "svinekød": r"\bgrønt\b",
        "linser": r"pariser|havre",
        "jordnødder": r"chili|jalape|wasabi|honning|chokolade",
        "kalkunbryst": r"stegt|røget",
        "ketchup": r"hotdog|karry|curry|krydret",
        "kimchi": r"sauce|sovs",
        "kyllingevinger": r"stegt|marinade",
        "mayonnaise": r"wasabi|chili|trøffel|hvidløg",
        "miso": r"suppe|ramen",
        "nori": r"noris|staedtler",
        "oliven": r"marinade|hvidløg|mandler|fyldt",
        "salvie": r"\bsalvi\b",
        "sriracha": r"mayo",
        "wasabi": r"mayo|nødder",
        "yoghurt": r"bær|vanilje|fersken|pære|frugt|banan",
        "ærter": r"\bgule\b|aubergine",
    }.items()
}
# Wanted plain: "Græsk yoghurt m. jordbær" is not yoghurt for a dinner. Bones, stones and salt
# are no flavour.
_PLAIN = {_stem(w) for w in ["yoghurt", "tahin", "oliven", "ketchup", "spareribs", "dadler"]}
_FLAVOURED = re.compile(r"\s(?:m\.|m/|med\s)\s*(?!(?:skind|ben|sten|stilk|salt)\b)\w")


# Made from the food, not the food: "Mango chutney" is no mango. Whole endings only: "lassi" is
# also in "classic".
_MADE_FROM = re.compile(r"(?:chutney|marmelade|syltetøj|pesto|juice|sorbet|\blassi|\bshot)\b")
# But "Hakkede tomater i tomatjuice", "Appelsiner til juice" and "Skyr m. hindbærmarmelade" are
# still the food.
_ONLY_WITH = re.compile(r"\b(?:i|til)\s+(?:\w+\s+){0,2}?\w*juice\b|\s(?:m\.|m/|med\s).*")


def _made_from(asked: str, product: str) -> bool:
    return any(word not in asked for word in _MADE_FROM.findall(_ONLY_WITH.sub("", product)))


def _another_product(words: Iterable[str], product: str) -> bool:
    stems = {_stem(w) for w in words}
    return any(s in _NOT_WITH and _NOT_WITH[s].search(product) for s in stems) or bool(
        stems & _PLAIN and _FLAVOURED.search(product)
    )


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


class _Asked(NamedTuple):
    """A name on our list, taken apart once for all the products it is held up against."""

    words: tuple[str, ...]
    stems: tuple[str, ...]
    joined: str  # the stem of all the words written as one
    lies_in: bool  # "tun i vand"
    another: bool  # it has the words of ``_another_product`` itself
    mix: bool
    also: re.Pattern[str] | None
    plain: re.Pattern[str] | None
    minced_pork: bool
    forms: frozenset[str]


@lru_cache(maxsize=2000)
def _asked(wanted: str) -> _Asked:
    low, words = wanted.lower(), _wanted(wanted)
    name = " ".join(words)
    forms = set(_OTHER_FORM.findall(low))
    return _Asked(
        words=tuple(words),
        stems=tuple(_stem(w) for w in words),
        joined=_stem("".join(words)),
        lies_in=" i " in low,
        another=_another_product(words, low),
        mix=bool(re.search(r" og |&", low)),
        also=_ALSO_NAMED.get(name),
        plain=None if "glutenfri" in low else _ORDINARY.get(name),
        minced_pork=name in _MINCED_PORK,
        forms=frozenset(forms | {_SAME_ANIMAL[a] for a in forms if a in _SAME_ANIMAL}),
    )


class _Sold(NamedTuple):
    """A store's name for a product, taken apart once for all the food it is held up against."""

    name: str
    head: str
    found: frozenset[str]  # every form of its words
    joined: frozenset[str]  # two words written as one
    mix: bool
    forms: frozenset[str]


@lru_cache(maxsize=12_000)  # a plan holds every offer up against every ingredient
def _sold(product: str, lies_in: bool) -> _Sold:
    name = _MINCED.sub("hakket ", _ONE_PHRASE.sub(" ", product.lower()))
    # "Oliventapanade m. feta" is not feta: what comes after "med" is only an extra.
    head = _EXTRA.sub("", name)
    if not lies_in:  # "Makrelfilet i tomat" is not tomatoes
        head = _IN.sub("", head)
    tokens = _tokens(head)
    return _Sold(
        name=name,
        head=head,
        found=frozenset(f for t in tokens for f in _forms(t)),
        joined=frozenset(_stem(a + b) for a, b in pairwise(tokens)),
        mix=bool(re.search(r" og |&", name) and not re.search(r"skind og ben|- og ", name)),
        forms=frozenset(_OTHER_FORM.findall(name)),
    )


def same_food(wanted: str, product: str) -> bool:
    """Whether ``product`` (a store's name) is the food ``wanted`` (a name on our list)."""
    asked = _asked(wanted)
    sold = _sold(product, asked.lies_in)
    if asked.minced_pork and _PORK_OR_VEAL.search(sold.name):
        return True
    if not asked.words or (sold.mix and not asked.mix):  # such as "Ærter og gulerødder"
        return False
    named = (asked.also and asked.also.search(sold.head)) or (
        asked.plain and asked.plain.search(sold.head)
    )
    if not named:
        found, joined = sold.found, sold.joined
        for stem in asked.stems:
            if stem in found or stem in joined or any(a in found for a in _ALSO.get(stem, ())):
                continue
            if asked.joined in found:
                break
            return False
        if not sold.forms <= asked.forms:
            return False
    if _made_from(wanted.lower(), sold.name):
        return False
    return asked.another or not _another_product(asked.words, sold.name)


class NameIndex:
    """Many product names, to find those that ``same_food`` says yes to without asking about each."""

    def __init__(self, names: Iterable[str]) -> None:
        self._names = list(names)
        self._stems: dict[bool, dict[str, list[int]]] = {}

    def _by_stem(self, lies_in: bool) -> dict[str, list[int]]:
        if lies_in not in self._stems:
            stems: dict[str, list[int]] = {}
            for n, name in enumerate(self._names):
                sold = _sold(name, lies_in)
                for stem in sold.found | sold.joined:
                    stems.setdefault(stem, []).append(n)
            self._stems[lies_in] = stems
        return self._stems[lies_in]

    def fitting(self, wanted: str) -> list[int]:
        """The places of the names that are the food, in order."""
        asked = _asked(wanted)
        if not asked.words:
            return []
        maybe: Iterable[int] = range(len(self._names))
        if not (asked.also or asked.plain or asked.minced_pork):  # those patterns can fit any name
            stems, first = self._by_stem(asked.lies_in), asked.stems[0]
            keys = {first, *_ALSO.get(first, ()), asked.joined}
            maybe = sorted({n for key in keys for n in stems.get(key, ())})
        return [n for n in maybe if same_food(wanted, self._names[n])]


# The right aisle ----------------------------------------------------------------------------

# Vegetables, fruit, herbs and spices also give their name to ready food: "Chili con carne mix",
# "Tomat pasta", "Dild dip" and "Karry sild". Found with real answers from REMA 1000.
_PRODUCE = {
    _stem(w)
    for w in [
        "agurk",
        "appelsiner",
        "aubergine",
        "avocado",
        "asparges",
        "babyspinat",
        "bananer",
        "basilikum",
        "bladselleri",
        "blomkål",
        "blåbær",
        "broccoli",
        "cashewnødder",
        "champignon",
        "cherrytomater",
        "chili",
        "citron",
        "citrongræs",
        "dadler",
        "dild",
        "forårsløg",
        "gulerod",
        "granatæble",
        "gulerødder",
        "hindbær",
        "hjertesalat",
        "hvidløg",
        "icebergsalat",
        "ingefær",
        "jordbær",
        "kartofler",
        "bagekartofler",
        "kirsebær",
        "klementiner",
        "koriander",
        "lime",
        "løg",
        "majs",
        "mandler",
        "mynte",
        "pastinak",
        "peberfrugt",
        "persille",
        "porrer",
        "purløg",
        "pærer",
        "radiser",
        "rosmarin",
        "rødbeder",
        "rødkål",
        "rødløg",
        "salvie",
        "spidskål",
        "squash",
        "sukkerærter",
        "timian",
        "tomater",
        "vindruer",
        "æbler",
        "ærter",
    ]
}
_NOT_READY = {
    _stem(w) for w in ["gurkemeje", "kanel", "karry", "oregano", "paprika", "spidskommen", "rejer"]
}
_RAW_MEAT = {
    _stem(w)
    for w in [
        "kyllingebryst",
        "kyllingeoverlår",
        "kalkunbryst",
        "kyllingevinger",
        "oksebøffer",
        "oksekød",
        "svinekød",
        "svinemørbrad",
        "laksefilet",
        "torskefilet",
        "sejfilet",
    ]
}
_READY_FOOD = re.compile(
    r"con carne|\bmix\b|mayo|\bdip|relish|pasta\b|passata|puré|ketchup|\bsild|salat\b|chips|shot|"
    r"\bgum\b|kiks|sauce|sovs|crouton|grissini|brød|bagel|bolle|gifflar|runda|olie\b|marmelade|"
    r"syltetøj|puffs|pizza|suppe|farsere|fyldt|peanut|cheese|flager|franske|popcorn|topping|salsa|"
    r"pesto|pickles|lakrids|sirup|\bte\b|saft|eddike|pølse|chorizo|postej|gryde|dressing|sandwich|"
    r"yoghurt|skyr|\bost\b|krydderi|gele|grød|\bmos\b|fromage|lasagne|\btaco|tortilla|sweet|\w*box\b|choko|\bis\b"
)
_NOT_PRODUCE_AISLE = re.compile(
    r"^(?:mejeri|ost|slik|køl|pålæg|baby|kød|brød|drikke|husholdning|pleje|personlig)"
    r"|juice|shots|dessert|marmelade|chips|sandwich|færdigret|saucer|dressing"
)
_MEAT_AISLE = re.compile(r"kød|fisk|frost|slagter|fjerkræ")


def is_fresh(category: str | None) -> bool:
    """The fruit and vegetable aisle itself, not "Frost > Grøntsager"."""
    return "grønt" in (category or "").lower().split(">")[0]


def right_aisle(wanted: str, product: str, category: str | None) -> bool:
    """Whether a product with the right name can be the food itself, and not ready food named
    after it. In the fruit and vegetable aisle a "chili mix" is fresh chilies."""
    stems = {_stem(w) for w in _wanted(wanted)}
    aisle, name = (category or "").lower(), product.lower()
    if aisle and stems & _RAW_MEAT:
        return bool(_MEAT_AISLE.search(aisle.split(">")[0]))
    if _stem("babyspinat") in stems and aisle.startswith("frost"):
        return False  # "Spinat" there is chopped, and no salad
    if "færdigret" in aisle and "flækært" in stems:
        return False  # "Gule ærter" there is the soup
    if not stems & (_PRODUCE | _NOT_READY) or is_fresh(category):
        return True
    if stems & _PRODUCE and _NOT_PRODUCE_AISLE.search(aisle):
        return False
    asked = set(_READY_FOOD.findall(wanted.lower()))
    return set(_READY_FOOD.findall(name)) <= asked


_DAIRY = re.compile(
    r"mælk|fløde|yoghurt|skyr|fraiche|smør\b|ost\b|feta|mozzarella|parmesan|cheddar|ricotta|"
    r"mascarpone|halloumi|emmentaler"
)
_NO_DAIRY = re.compile(r"kokos|mandel|soja|havre|jordnød|plante|vegan|laktosefri")
_FROM_PLANTS = re.compile(r"plantebaser|\bplante|vegan|\balpro\b|\boatly\b|\bnaturli\b")


def is_variant(wanted: str, product: dict[str, Any]) -> bool:
    """What only the aisle or the brand text gives away: "Græsk-inspireret yoghurt naturel" from
    Alpro is made of soy, and "GRØNNE OLIVEN" by "Alexos Med Mandler" has almonds in it."""
    asked = wanted.lower()
    brand = (product.get("brand") or "").lower()
    if _DAIRY.search(asked) and not _NO_DAIRY.search(asked):
        text = f"{product.get('name') or ''} {brand} {product.get('category') or ''}".lower()
        if _FROM_PLANTS.search(text):
            return True
    stems = {_stem(w) for w in _wanted(wanted)}
    return bool(stems & _PLAIN and _FLAVOURED.search(f" {brand}"))


_BEER = re.compile(r"\bøl\b|pilsner|\bale\b|\bipa\b|\blager\b|\bstout\b")
_NO_BOTTLE = re.compile(r"kasse|alkoholfri|smagning|gave|\d\s*(?:x|stk|fl)\b")


BOTTLES = ("rødvin", "hvidvin", "glutenfri øl", "øl")  # what ``is_drink`` knows


def is_drink(wanted: str, product: dict[str, Any]) -> bool:
    """Wine and beer for the pot. The stores name them after the grape or the brewery, so the
    aisle or the size text tells what it is. Beer for "glutenfri øl" only when it is sold as that."""
    asked = wanted.lower().strip()
    size = (product.get("size") or "").lower()
    name = (product.get("name") or "").lower()
    if _NO_BOTTLE.search(f"{name} {size}"):
        return False
    aisle = (product.get("category") or "").lower()
    if asked in ("rødvin", "hvidvin"):
        return asked in re.split(r"\s*[>/]\s*", f"{aisle} / {size}")
    return (
        asked in ("glutenfri øl", "øl")
        and (asked == "øl" or bool(re.search(r"gluten\s*-?\s*fri", f"{name} {size}")))
        and bool(_BEER.search(f"{name} {aisle}"))
    )


# Everyday goods -----------------------------------------------------------------------------

# Another product that shares the word: moist toilet paper is not toilet paper, and "kokosmælk"
# is not milk. Read in the name, size and brand text; the longest word that fits counts.
_NOT_THE_SAME = {
    "pasta": r"karrypasta|currypaste",
    "hvedemel": r"boghvede",
    "toiletpapir": r"fugtig|våd|serviet|holder|wipes|moist",
    "køkkenrulle": r"holder|stativ",
    "opvasketabs": r"afspænding|\bsalt\b|rens|pulver|\bgel\b|duft",
    "opvaskemiddel": r"maskin|\btabs|tablet",
    "vaskemiddel": r"opvask|skylle|pletfjern|rens",
    "håndsæbe": r"gave|dispenser",
    "shampoo": r"tørshampoo|hund|gave",
    "tandpasta": r"gave|tandbørste",
    "mælk": r"kokos|havre|soja|mandel|\bris|kakao|kærne|konden|nødde?mælk|chokolade|moder|drik|"
    r"pulver|tyk|snitte",
    "smør": r"jordnød|peanut|kakao|mandel|nødde|hvidløg|krydder|persille|purløg|chili|citron|trøffel|urte|smørbar|plante|vegan|body",
    "kaffe": r"iskaffe|likør|creamer|filt(?:er\b|re)|kapsel|kapsler|pude|\bpods|fløde|latte|"
    r"cappuccino|drik|\bis\b",
    "te": r"iste\b|kande|lys",
    "sukker": r"vanil|kokos|muscovado|perle|kandis|mandel|ærte|\bfri\b|sukkerfri|farin|flormelis|puder|sirup|"
    r"(?:uden|tilsat|mindre|zero|nul|reduceret|\bu/)\s*.*sukker",
    "æg": r"sandwich|bacon|salat|påske|chokolade|marcipan|farve|kogte|vagtel|pasteuriser|hvide|blomme|nudler",
    "salt": r"hjortetak|lakrids|opvask|bade|vej|chips|mandler|smør|nødder|popcorn|peanut|kiks|karamel|snack|"
    r"pastil|urte|hvidløg|krydder|regenerer|filter|kød|sild|(?:uden|mindre|tilsat)\b.*salt",
    "olie": r"sesam|trøffel|chili|hud|baby|massage|kokos|fisk|lampe|bade|hvidløg|æterisk|møbel|"
    r"motor|krop|hår|citron|basilikum|\bspray",
    "ost": r"fløde|hytte|smøre|\bkage",
    "linser": r"pariser|havre",  # sweets, and food for babies
    "honning": r"melon|chili",
    "æble": r"\d ?[mc]l\b|juice|most|saft|smoothie|\blime\b|mynte|grød|chips|tørre",
    "æbler": r"\d ?[mc]l\b|juice|most|saft|smoothie|\blime\b|mynte|grød|chips|tørre",
    "ærter": r"aubergine",
}
# The same good under another name. nemlig sells "Maskinopvask (tabs)", and has what the coffee is
# in the size text: "Qualita Rossa" is "340 g / malet kaffe / Lavazza".
_ALSO_SOLD_AS = {
    "opvasketabs": r"opvasketab|maskintab|maskinopvask.*\b(?:tabs|tabletter|caps|kapsler)\b|"
    r"\b(?:tabs|tabletter)\b.*maskinopvask",
    "vaskemiddel": r"vaskepulver|flydende vask\b|storvask|colorvask|kulørtvask",
    "kaffe": r"malet kaffe|formalet|hele (?:kaffe)?bønner|filterkaffe",
    "køkkenrulle": r"køkkenruller",
    "toiletpapir": r"toiletruller|wc-?papir",
}
_SEARCH_ALSO = {
    "opvasketabs": ("maskinopvask", "opvasketabletter"),
    "vaskemiddel": ("vaskepulver",),
    "toiletpapir": ("toiletruller",),
    "kaffe": ("malet kaffe", "formalet kaffe", "filterkaffe"),  # nemlig gives whole beans first
}
_SAME_WORD = {
    "opvasketabletter": "opvasketabs", "opvasketab": "opvasketabs", "maskintabs": "opvasketabs",
    "køkkenruller": "køkkenrulle", "toiletruller": "toiletpapir", "wc-papir": "toiletpapir",
}  # fmt: skip
# Fine when asked for, but not what someone who writes just "kaffe" or "shampoo" means.
_SPECIAL = re.compile(
    r"laktosefri|lactofree|langtidsholdbar|\buht\b|skolemælk|hele bønner|kaffebønner|espresso|hugget|hvid vask|sort vask|finvask|"
    r"koffeinfri|decaf|instant|frysetørr|refill|rejse|\bmini\b|baby|børn|vegan|plante|"
    r"vanilje|til sort|til hvid|\buld|silke|sport|\bgave|skum\b|jersey|farve[dt]|smagt|røget"
)


def _rule(rules: dict[str, str], word: str) -> str | None:
    word = _SAME_WORD.get(word, word)
    fits = [k for k in rules if word == k or (len(k) >= 4 and word.endswith(k))]
    return rules[max(fits, key=len)] if fits else None


def same_grocery(wanted: str, product: str, details: str | None = None) -> bool:
    """Looser than ``same_food``, for everyday goods the household types itself: "mælk" is also
    "Letmælk", and "kaffe" is "Mørkristet kaffe". The household sees which product was chosen.

    ``details`` is the store's size and brand text."""
    asked, words = wanted.lower(), _wanted(wanted)
    if not words:
        return False
    text = f"{product} {details or ''}".lower()
    if _made_from(asked, product.lower()):
        return False
    for word in words:
        other = _rule(_NOT_THE_SAME, word)
        if other and re.search(other, text) and not re.search(other, asked):
            return False
    if len(words) == 1:
        also = _ALSO_SOLD_AS.get(_SAME_WORD.get(words[0], words[0]))
        if also and re.search(also, text):
            return True
    head = _EXTRA.sub("", product.lower())
    if " i " not in asked:  # "Tun i olie" is not oil
        head = _IN.sub("", head)
    tokens = _tokens(head)
    for word in words:
        stem = _stem(word)
        long = len(word) >= 4 or word == "ost"
        if not any(
            stem in _forms(t) or (long and (t.endswith(word) or _stem(t).endswith(stem)))
            for t in tokens
        ):
            return same_food(wanted, product)
    return True


def special(wanted: str, product: str, details: str | None = None) -> bool:
    """A variant they did not ask for, such as a refill or shampoo for babies."""
    found = set(_SPECIAL.findall(f"{product} {details or ''}".lower()))
    return bool(found - set(_SPECIAL.findall(wanted.lower())))


# Bought by the bag. The stores also sell them loose: "Gulerødder" for 1,13 is one carrot.
_BY_THE_BAG = {_stem(w) for w in ["gulerødder", "kartofler", "løg", "rødløg", "æbler"]}


_MEAT = re.compile(r"kød|hakket")
_FAT = re.compile(r"(\d+(?:[.,]\d+)?)(?:\s*[-–]\s*(\d+(?:[.,]\d+)?))?\s*%")


def _fat(name: str) -> tuple[float, float] | None:
    found = _FAT.search(name)
    if found is None:
        return None
    low, high = (float((n or found[1]).replace(",", ".")) for n in found.groups())
    return low, high


def asks_for_fat(wanted: str) -> bool:
    """Whether it is meat with a percentage of fat, such as "hakket oksekød 8-12%"."""
    return _fat(wanted) is not None and bool(_MEAT.search(wanted.lower()))


def same_fat(wanted: str, product: str) -> bool:
    """Whether the name says the fat that was asked for: "8-12%", not "15-18%" or nothing."""
    asked, sold = _fat(wanted), _fat(product)
    return asked is not None and sold is not None and sold[0] <= asked[1] and asked[0] <= sold[1]


def not_a_bag(wanted: str, size: str | None, category: str | None) -> int:
    """For what they buy a bag of. 0: a bag of it. 1: a single loose piece. 2: from another aisle,
    so perhaps "HYBEN ÆBLE" on a jar."""
    words = _wanted(wanted)
    if len(words) != 1 or _stem(words[0]) not in _BY_THE_BAG:
        return 0
    if category and not is_fresh(category):
        return 2
    pack = parse_size(size, "g")
    return int(pack is not None and (pack[0] <= 1 if pack[1] == "stk" else pack[0] < 250))


# What a compound often ends with, for a search in a store that does not know the whole word.
_LAST_PARTS = (
    "pålæg", "skiver", "salat", "yoghurt", "dressing", "sauce", "sovs", "suppe", "juice", "chips",
    "filet", "bryst", "fars", "kød", "pølse", "pølser", "ost", "brød", "boller", "mælk", "smør",
    "olie", "eddike", "krydderi", "marmelade", "snitter", "skruer", "is", "saft", "te",
)  # fmt: skip


def divided(word: str) -> str | None:
    """ "kyllingepålæg" -> "kyllinge pålæg", by the last part they most often have."""
    word = word.lower().strip()
    if " " in word:
        return None
    ends = [e for e in _LAST_PARTS if word.endswith(e) and len(word) - len(e) >= 3]
    last = max(ends, key=len, default=None)
    return f"{word[: -len(last)]} {last}" if last else None


def first_part(word: str) -> tuple[str, ...]:
    """The first part of a compound, also without the letter that binds it: "oste" and "ost"."""
    return (word, word[:-1]) if len(word) >= 4 and word[-1] in "es" else (word,)


def other_searches(wanted: str) -> tuple[str, ...]:
    """What else to search for when the word itself does not find an ordinary product."""
    word = wanted.lower().strip()
    return _SEARCH_ALSO.get(_SAME_WORD.get(word, word), ())


def search_query(wanted: str) -> str:
    """Words to search the store for, e.g. "bladselleri" -> "blegselleri"."""
    words = _wanted(wanted)
    query = _SEARCH.get(_stem(words[0]) if len(words) == 1 else " ".join(words), " ".join(words))
    if "glutenfri" not in wanted.lower():
        return " ".join(words) if "glutenfri" in query else query
    if "glutenfri" not in query and query not in ("tacoskaller", "bouillon"):
        query = f"glutenfri {query}"
    return query
