"""Which fields a product stands under in the three menus: Drikkevarer, Dagligvarer, Færdigretter.

Only for finding goods. What is said here never reaches the gluten check, so a product in the wrong
field is a nuisance and not a danger.

nemlig and BilkaToGo tell their own shelves ("Oel > Pilsner-og-lager"). REMA 1000 only tells the
department, so there the name decides. The names of the fields are close to nemlig's.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

from . import drink_words

VERSION = 1  # raise it when a rule here changes: the products are then sorted again at the start

DRINKS, DAILY, READY = "drikkevarer", "dagligvarer", "faerdigretter"
STAPLES = "basisvarer"  # by name, from the recipes (menus.py): no product carries it


class Field(NamedTuple):
    key: str
    name: str
    icon: str  # a good whose icon the app shows (web/icons.js)
    kinds: tuple[Field, ...] = ()  # to narrow it down with


MENUS: dict[str, tuple[Field, ...]] = {
    DRINKS: (
        Field("ol", "Øl", "Øl", (
            Field("ol-glutenfri", "Glutenfri øl", ""), Field("ol-pilsner", "Pilsner", ""),
            Field("ol-ipa", "IPA", ""), Field("ol-stout", "Stout og porter", ""),
            Field("ol-hvede", "Hvedeøl", ""), Field("ol-alkoholfri", "Alkoholfri øl", ""),
            Field("ol-andre", "Andre øl", ""),
        )),
        Field("sodavand", "Sodavand", "Sodavand", (
            Field("sodavand-cola", "Cola", ""), Field("sodavand-sukkerfri", "Sukkerfri", ""),
            Field("sodavand-sukker", "Med sukker", ""),
        )),
        Field("vand", "Vand", "Danskvand"),
        Field("juice", "Juice, saft og iste", "Appelsinjuice"),
        Field("vin", "Vin", "Rødvin", (
            Field("vin-rod", "Rødvin", ""), Field("vin-hvid", "Hvidvin", ""),
            Field("vin-rose", "Rosévin", ""), Field("vin-bobler", "Bobler", ""),
        )),
        Field("cider", "Cider og drinks", "Cider"),
        Field("energi", "Energi og sport", "Energidrik"),
    ),
    DAILY: (
        Field(STAPLES, "Basisvarer", "Salt"),
        Field("mejeri", "Mejeri og æg", "Mælk"),
        Field("frugt", "Frugt og grønt", "Æbler"),
        Field("brod", "Brød og morgenmad", "Brød"),
        Field("palaeg", "Pålæg og ost", "Skiveost"),
        Field("kod", "Kød og fisk", "Hakket oksekød"),
        Field("kolonial", "Kolonial", "Pasta"),
        Field("frost", "Frost", "Vaniljeis"),
        Field("kaffe", "Kaffe og te", "Kaffe"),
        Field("slik", "Slik og snacks", "Chips"),
        Field("husholdning", "Husholdning", "Toiletpapir"),
        Field("vask", "Vask og opvask", "Vaskemiddel"),
        Field("rengoring", "Rengøring", "Universalrengøring"),
        Field("pleje", "Personlig pleje", "Shampoo"),
        Field("baby", "Baby", "Bleer"),
        Field("dyr", "Dyr", "Hundefoder"),
    ),
    READY: (
        Field("ret-middag", "Middagsretter", "Boller i karry"),
        Field("ret-pizza", "Pizza og tærter", "Pizza"),
        Field("ret-suppe", "Supper", "Suppe"),
        Field("ret-salat", "Salater og sandwich", "Salat"),
        Field("ret-snack", "Forårsruller og snacks", "Forårsruller"),
        Field("ret-vegetar", "Vegetarisk", "Falafel"),
        Field("ret-kop", "Kop, brev og dåse", "Nudler"),
    ),
}  # fmt: skip


def plain(text: str) -> str:
    """Small letters, written as nemlig writes its shelves: "Øl" and "Oel" are both "oel"."""
    text = unicodedata.normalize("NFC", text).lower()
    for a, b in (("æ", "ae"), ("ø", "oe"), ("å", "aa"), ("é", "e"), ("-", " ")):
        text = text.replace(a, b)
    return text


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


# Beer: the store's own shelf, or the name.
_BEER = (
    ("ol-pilsner", _rx(r"pilsner|\bpils\b|lager|\bgroen tuborg|\bcarlsberg\b|\bheineken\b|\bcorona\b")),
    ("ol-ipa", _rx(r"\b[nd]?ipa\b|pale ale|lys ale")),
    ("ol-stout", _rx(r"stout|porter\b")),
    ("ol-hvede", _rx(r"hvede|weiss|weizen|\bwit(?:bier)?\b|\bblanc\b")),
)  # fmt: skip
_DRY = _rx(r"alkoholfri|\b0(?:[.,][0-5])? ?%|\b0[.,]0\b")  # not "0,33 l"
_FREE = _rx(r"glutenfri|gluten free|uden gluten")
_WINES = (
    ("vin-bobler", _rx(r"mousserende|champagne|prosecco|\bcava\b|cremant|spumante")),
    ("vin-rose", _rx(r"\brose ?vin|\brose\b")),
    ("vin-rod", _rx(r"roedvin")),
    ("vin-hvid", _rx(r"hvidvin")),
)
_WINE_KIND = {"red": "vin-rod", "white": "vin-hvid", "rose": "vin-rose", "bubbles": "vin-bobler"}
_WINE_BOTTLE = _rx(r"\b(?:9|1[0-5])(?:[.,]\d)?%.*\b(?:75 ?cl|750 ?ml|0?[.,]75 ?l|3 ?l)")
_COLA = _rx(r"cola\b|pepsi")

# The rest: on the shelf (of nemlig and BilkaToGo).
_DRINK_SHELVES = (
    ("vand", _rx(r"> vand")),
    ("energi", _rx(r"> (?:energidrik|sport)")),
    ("cider", _rx(r"> (?:cider|alkopops)")),
    ("juice", _rx(r"> (?:juice|saft|smoothies|iste\b(?! og kaffe > iskaffe)|ice tea)")),
)
_COFFEE = _rx(r"> (?:kaffe|te|kakao)\b|> iskaffe")
_COFFEE_NAME = _rx(
    r"\bkaffe|kaffe\b|formalet|\bespresso|kaffeboenner|instant kaffe|nescafe|"
    r"\b(?:groen|sort|urte|earl grey|chai)? ?te\b|tebreve|kakaopulver"
)

_READY_SHELF = _rx(
    r"^faerdig mad|faerdigretter(?! og koederstatning > koederstatning)|^nemt & hurtigt|"
    r"middagsretter og tilbehoer|maaltidssalater|kopnudler|asiatiske meal kits"
)
_NOT_READY = _rx(
    r"juice|smoothie|shots?\b|ingefaer|skyr\b|pommes|kartoffelbaade|spirer|champignon|salatblanding|"
    r"salatmix|frugtmix|floedekartofler|dinner kit|\bkit\b|\bmix$|kartoffelmospulver|melboller\b|"
    r"suppekoedboller|fuldkornspasta|koederstatning|pizzabund(?!e)|pizzadej|pizzasauce|\bfond\b|"
    r"aeble, |faerdigretter paa daase > tunblanding|flutes|kikaerte|broed og kager|foccacia"
)
_READY = (  # the first that fits
    ("ret-suppe", _rx(r"suppe|gullasch|tom yum|ramen(?!nudler)")),
    ("ret-kop", _rx(r"kopnudler|cup|daase kop og brev|faerdigretter paa daase|instant|konserves|noodles? cup")),
    ("ret-pizza", _rx(r"pizza|margherita|pepperoni|diavola|\btaerte|quiche|calzone")),
    ("ret-salat", _rx(r"salat|sandwich|\bwrap|poke bowl|onigiri|sushi")),
    ("ret-snack", _rx(r"foraarsrulle|springroll|spring roll|gyoza|dumpling|samosa|snack|nuggets|hotwings|cheese tops|sticks")),
    ("ret-middag", _rx(r"")),
)  # fmt: skip
_VEGETARIAN = _rx(r"vegansk|vegetar|veggie|vegan\b|plantebaser|falafl|falafel")
# REMA 1000's ready meals stand between sausages and frozen peas.
_READY_NAME = _rx(
    r"lasagne(?!plade)|boller i karry|biksemad|chili con carne|\bboef (?:med|m)\b|a la creme|"
    r"braendende kaerlighed|kylling (?:med|m/|cordon)|hoens i asparges|millionboef|bolognese|"
    r"carbonara|tikka masala|butter chicken|pad thai|thaibox|pizza (?!dej|sauce|bund)|\bpizza$|"
    r"margherita|diavola|prosciutto e funghi|spring ?rolls?|gyoza|foraarsrulle|falafel|"
    r"\bsuppe\b|\w+suppe$|nudler m|gryde(?:ret)?$|stegt flaesk|forloren hare|risret|pastaret|"
    r"chili cheese|onigiri|poke bowl|sushi(?! ?ris)"
)

_PETS = _rx(
    r"^dyremad|\bhunde?|\bkatte?(?!un)|killinge|tyggeben|jumbo bones|fugle(?!pasta)|mejsebold|gnaver|kaninfoder"
)
_BABY = _rx(r"^baby|\bbleer?\b|\bbabypleje")
_LAUNDRY = _rx(
    r"toejvask|> opvask|opvask|vaskepulver|vaskemiddel|flydende vask|kvikvask|storvask|kuloert vask|"
    r"skyllemiddel|pletfjern|vanish|afspaending|vaskekaps|colorvask"
)
_CLEANING = _rx(
    r"rengoer|toiletrens|klude|svampe(?!suppe)|kalkfjern|afkalk|skurecreme|ovn.{0,8}rens|grillrens|"
    r"gulvspand|gulvskrub|gulvvask|moppe|skraber|afloebsrens|toiletboerste|glasrens|vindues|klorin|"
    r"universalreng|wetwipe|duster|fejebakke|stoevsuger|stoevklud|duftblok"
)
_CEREAL = _rx(
    r"morgenmad|havregryn|cornflakes|musli|muesli|granola|marmelade|honning|knaekbroed|broedblanding"
)
_CEREAL_SHELF = _rx(r"^(?:kolonial|morgenmad)")
_SHELVES = (  # the first that fits, by the store's outermost shelves
    ("frost", _rx(r"^frost")),
    ("palaeg", _rx(r"^paalaeg|> (?:paalaeg|bacon|tapas|ost)\b|^ost|^koel$|paalaegs og oste")),
    ("mejeri", _rx(r"^mejeri|^plantebaseret > drikke")),
    ("frugt", _rx(r"^frugt")),
    ("kod", _rx(r"^(?:koed|fisk)")),
    ("slik", _rx(r"^slik|^chips|slik|chokolade is og dessert")),
    ("brod", _rx(r"^broed")),
    ("kolonial", _rx(r"^kolonial|^ris, pasta|^bagning|^mad fra|^plantebaseret")),
)  # fmt: skip


def says_gluten_free(*texts: str | None) -> bool:
    """Whether a beer is sold as gluten-free, or known to be brewed so."""
    text = " ".join(filter(None, texts)).lower()
    return bool(_FREE.search(plain(text)) or drink_words.FREE_BEER.search(text))


def fields_of(name: str, details: str, category: str | None, place: str | None) -> list[str]:
    """Every field a product stands under. ``place``: the store's own shelves, when it tells them."""
    shelf = plain(place or category or "")
    text = plain(f"{name} {details}")
    both = f"{shelf} | {text}"
    if drink := _drink(name, details, category, shelf, text, both):
        return drink
    if re.search(r"^vin |^kiosk|> spiritus", shelf):
        return []  # spirits, tobacco and magazines: found under "Søg i alle varer"
    found = _ready(shelf, plain(name), text)
    return [*found, *([] if found else _daily(shelf, text))]


def _drink(
    name: str, details: str, category: str | None, shelf: str, text: str, both: str
) -> list[str]:
    if _COFFEE.search(shelf):
        return ["kaffe"]
    drinks = re.search(r"^drikkevarer|^vin\b", shelf)
    kind = drink_words.kind(name, details, category) if drinks else None
    if not drinks:
        return []
    lower = f"{name} {details}".lower()
    if kind == "beer" or "> oel" in shelf and kind != "soda":
        dry = bool(_DRY.search(both))
        kinds = [k for k, rx in _BEER if rx.search(both)]
        return [
            "ol", *(kinds or ([] if dry else ["ol-andre"])),
            *(["ol-alkoholfri"] if dry else []), *(["ol-glutenfri"] if says_gluten_free(lower) else []),
        ]  # fmt: skip
    for key, rx in _DRINK_SHELVES:
        if rx.search(shelf):
            return [key]
    if kind == "soda" or "> sodavand" in shelf:
        light = drink_words.sugar_free(lower) or "sukkerfri" in shelf
        cola = ["sodavand-cola"] if _COLA.search(text) else []
        return ["sodavand", *cola, "sodavand-sukkerfri" if light else "sodavand-sukker"]
    if kind in _WINE_KIND:
        return ["vin", _WINE_KIND[kind]]
    for key, rx in _WINES:
        if rx.search(shelf):
            return ["vin", key]
    if "> alkoholfri vin" in shelf or shelf == "drikkevarer" and _WINE_BOTTLE.search(text):
        return ["vin"]  # REMA 1000 does not tell the colour
    if kind in ("water", "juice", "cider", "energy"):
        return [{"water": "vand", "energy": "energi"}.get(kind, kind)]
    return ["kaffe"] if _COFFEE_NAME.search(text) else []


def _ready(shelf: str, name: str, text: str) -> list[str]:
    told = _READY_SHELF.search(shelf)
    by_name = ">" not in shelf and re.search(r"^(?:koel|frost|kolonial)$", shelf)
    if _NOT_READY.search(f"{shelf} | {name}"):
        return []
    if not told and not (by_name and _READY_NAME.search(name)):
        return []
    # The name goes first: nemlig's shelf "Middagsretter-og-tilbehoer" says nothing.
    where = shelf.replace("supper og suppeboller", "suppe").replace("lasagne og taerter", "")
    where = re.sub(r"foraarsruller,? (?:og )?snacks?", "foraarsrulle", where)
    where = where.replace("faerdigretter & supper", "")
    first = next(k for k, rx in _READY if rx.search(f"{where} | {name}"))
    return [first, *(["ret-vegetar"] if _VEGETARIAN.search(f"{where} | {text}") else [])]


def _daily(shelf: str, text: str) -> list[str]:
    outer = shelf.split(">")[0].strip()
    if _PETS.search(outer) or outer == "husholdning" and _PETS.search(text):
        return ["dyr"]
    if _BABY.search(outer) or "babypleje" in shelf:
        return ["baby"]
    if outer == "husholdning":
        both = f"{shelf} | {text}"
        if _LAUNDRY.search(both):
            return ["vask"]
        return ["rengoring"] if _CLEANING.search(both) else ["husholdning"]
    if re.search(r"pleje|helse", outer):
        return ["pleje"]
    if outer in ("drikkevarer", "blomster"):
        return []
    if _CEREAL_SHELF.search(outer) and _CEREAL.search(f"{shelf} | {text}"):
        return ["brod"]
    if outer == "kolonial" and _COFFEE_NAME.search(text):
        return ["kaffe"]
    return next(([key] for key, rx in _SHELVES if rx.search(shelf)), [])
