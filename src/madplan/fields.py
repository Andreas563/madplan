"""Which fields a product stands under in the menus: Drikkevarer, Dagligvarer,
Færdigretter, and Sødt og salt.

Only for finding goods. What is said here never reaches the gluten check, so a product in the wrong
field is a nuisance and not a danger.

nemlig and BilkaToGo tell their own shelves ("Oel > Pilsner-og-lager"). REMA 1000 only tells the
department, so there the name decides. The names of the fields are close to nemlig's.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import NamedTuple

from . import drink_words

VERSION = 3  # raise it when a rule here changes: the products are then sorted again at the start

DRINKS, DAILY, READY = "drikkevarer", "dagligvarer", "faerdigretter"
SWEETS = "soedtogsalt"
CHILD = "boern"  # only for a household with a baby or a child
STAPLES = "basisvarer"  # by name, from the recipes (menus.py): no product carries it


class Field(NamedTuple):
    key: str
    name: str
    icon: str  # a good whose icon the app shows (web/icons.js)
    kinds: tuple[Field, ...] = ()  # to narrow it down with
    ages: tuple[str, ...] = ()  # under CHILD: the age groups of the household it is shown for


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
        Field("frost", "Frost", "Frosne ærter"),
        Field("kaffe", "Kaffe og te", "Kaffe"),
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
    SWEETS: (
        Field("guf-slik", "Slik", "Vingummi"),
        Field("guf-chokolade", "Chokolade", "Mælkechokolade"),
        Field("guf-chips", "Chips og popcorn", "Chips"),
        Field("guf-noedder", "Nødder og barer", "Nødder"),
        Field("guf-is", "Is", "Vaniljeis"),
        Field("guf-kager", "Kager og kiks", "Glutenfri kiks"),
        Field("guf-dessert", "Dessert", "Budding"),
    ),
    CHILD: (  # "baby" is under 1 year, "småbarn" from 1 year, "barn" older
        Field("barn-bleer", "Bleer", "Bleer", ages=("baby", "småbarn")),
        Field("barn-erstatning", "Modermælkserstatning", "Mælk", ages=("baby",)),
        Field("barn-groed", "Grød og vælling", "Havregryn", ages=("baby", "småbarn")),
        Field("barn-mos", "Mos og smoothie", "Æbler", ages=("baby", "småbarn")),
        Field("barn-snacks", "Snacks til børn", "Riskiks", ages=("baby", "småbarn", "barn")),
        Field("barn-yoghurt", "Yoghurt og børneost", "Yoghurt", ages=("småbarn", "barn")),
        Field("barn-pleje", "Pleje og vask", "Shampoo", ages=("baby", "småbarn", "barn")),
        Field("barn-tand", "Tandpleje", "Tandpasta", ages=("baby", "småbarn", "barn")),
        Field("barn-vitaminer", "Vitaminer", "Vitaminer", ages=("baby", "småbarn", "barn")),
        Field("barn-udstyr", "Sutter og spiseting", "Sutter", ages=("baby", "småbarn")),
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
    ("brod", _rx(r"^broed")),
    ("kolonial", _rx(r"^kolonial|^ris, pasta|^bagning|^mad fra|^plantebaseret")),
)  # fmt: skip


# Sweets and snacks. The shelves of nemlig and BilkaToGo first, then the names at REMA 1000.
_NOT_SWEET = _rx(
    r"isterning|knust is|bunde?\b|tarteletter|blinis|crouton|poelsehorn|madpandekage|paalaegschokolade|"
    r"tebirkes|froesnapper|croissant|baby|boernemad|til boern|bagemarcipan|raa marcipan|pizza"
)
_SWEET_OUTER = _rx(r"^(?:slik|chips)|chokolade is og dessert|^plantebaseret > (?:is|chokolade)\b")
_SWEET_SHELVES = (  # the first that fits, also outside the shelf for sweets
    ("guf-dessert", _rx(r"> desserter\b|> (?:kolde )?desserts?\b|risengroed og desserter")),
    ("guf-is", _rx(r"> is(?: >|$)|> (?:frys selv is|ispinde|is i )")),
    ("guf-kager", _rx(
        r"> kager(?! og dej > pizza)|> kiks(?! & knaekbroed)|"
        r"bagerens kager|wienerbroed og kage"
    )),
)  # fmt: skip
_SWEET_KINDS = (  # on the shelf for sweets
    ("guf-noedder", _rx(r"noedder|toerret frugt|frugtsnack|m[uü]slibar|proteinbar")),
    ("guf-chips", _rx(r"chips|popcorn|snack|\bdip|nachos|flaeskesvaer")),
    ("guf-chokolade", _rx(r"chokolade")),
)
_BARS = _rx(
    r"m(?:ue?|ü)sli ?bar|proteinbar|frugtstaeng|frugtstang|frugttern|nutbar|noeddebar|\bbars\b|risbar"
)
_CHOCOLATE = _rx(
    r"choko|chocol|nougat|marcipan|floedebolle|skildpadde|dronning ?mandler|kongemandler|kitkat|snickers|"
    r"\btwix|\bmars\b|\bdaim|bounty|toblerone|toffifee|yankie|smarties|after eight|aften mint|kinder|excellence|conditor plade|dukatos|\b\d\d ?%"
)
_ICE = _rx(
    r"\bis\b|floedeis|limonadeis|islagkage|isvaf|isbaade|cookie dough|\w+pind$|passion pind|choco bananas|"
    r"salted caramel|belgian chocolate|vanilla strawberry|strawberries & cream"
)
_CAKES = _rx(
    r"hindbaersnit|makronsnit|kanelsn|kanelstang|julestang|spandauer|troefler|cremesneg|romkugle|"
    r"wienerpekan|brownie|muffin|\b(?:droemme|chokolade|marmor|gulerods)kage|smaakage|cookie|\boreo\b|"
    r"kiks(?!bund)|digestive|vaf(?:fel|ler)(?!mix)|majskager|havrekager|kammerjunker"
)
_SNACKS = _rx(
    r"chips(?! chokolade)|popcorn|majssnack|snack (?:mix|hjerter|rolls)|rugbroedssnack|bacon snack|"
    r"saltstaenger|dip ?mix|\b(?:dild|bbq) dip"
)
_NUTS = _rx(
    r"noedder salt|noeddemix|pistacie|\bpeanuts?\b(?! butter)|saltmandler|frugtsnack|banan ?chips"
)
_DESSERTS = _rx(
    r"ris ?a ?la ?mande|risalamande|risdessert|fromage|budding(?!pulver)|tiramisu|mousse\b|panna cotta|"
    r"dessert ?pandekage|cheesecake|(?:jordbaer|abrikos|svedske|sveske|aeble|baer)groed"
)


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
    found = _ready(shelf, plain(name), text) or _sweet(shelf, plain(name))
    found = found or _daily(shelf, text)
    return [*found, *_child(shelf, plain(name))]


# Baby and child goods. The store's shelf first, then the name (REMA 1000 tells no shelf).
_CHILD_SHELF = _rx(r"^baby|boerneyoghurt|boerneost|baby(?: og)? ?boerne ?mad|til boern")
_CHILD_SHELVES = (  # the first that fits, by the innermost shelves
    ("barn-tand", _rx(r"tand")),
    ("barn-vitaminer", _rx(r"vitamin")),
    ("barn-yoghurt", _rx(r"boerneyoghurt|boerneost")),
    ("barn-erstatning", _rx(r"modermaelk|tilskudsbland")),
    ("barn-groed", _rx(r"babygroed")),
    ("barn-snacks", _rx(r"> snacks")),
    ("barn-mos", _rx(r"boerne ?mad")),
    ("barn-udstyr", _rx(r"sut|andet babypleje|andet tilbehoer|udstyr")),
    ("barn-bleer", _rx(r"ble")),
    ("barn-pleje", _rx(r"pleje|shampoo|creme|serviet")),
)  # fmt: skip
_CHILD_NAMES = (  # the first that fits
    ("barn-udstyr", _rx(r"\bsut\b|sutte|flaskesut|\bskeer\b|\bkop\b|tallerken")),
    ("barn-erstatning", _rx(r"\bnan\b|babysemp|modermaelk|tilskudsbland|\bsupreme [123]\b")),
    ("barn-bleer", _rx(r"bleer|\bbleposer|\bpants\b|sov trygt")),
    ("barn-pleje", _rx(r"shampoo|saebe|lotion|olie\b|salve|klude|serviet|pads|ammeindlaeg|vatpind")),
    ("barn-mos", _rx(r"smoothie|puree|\bmos\b|pasta|lasagne|ragout|risotto|\bris\b|tex mex")),
    ("barn-groed", _rx(r"groed")),
    ("barn-snacks", _rx(r"linser|majs|kiks|snack|puffs|\bbar\b")),
)  # fmt: skip


def _child(shelf: str, name: str) -> list[str]:
    """The field under Baby og barn, beside where the product otherwise stands. Toys are none."""
    shelf = " ".join(shelf.split())
    if not _CHILD_SHELF.search(shelf) or "legetoej" in shelf.split(">", 1)[-1]:
        return []
    if ">" in shelf:
        # Not the outermost shelf: "Baby, børn og legetøj" and "Baby & børn" say nothing more.
        inner = shelf if shelf.startswith(("mejeri", "pleje", "person")) else shelf.split(">", 1)[1]
        inner = f"> {inner.strip()}"
        if "groedsmoothie" in name:
            return ["barn-mos"]
        if "proteindrik" in name:
            return []  # on the shelf with the children's yoghurt, but not for them
        return next(([key] for key, rx in _CHILD_SHELVES if rx.search(inner)), ["barn-udstyr"])
    return next(([key] for key, rx in _CHILD_NAMES if rx.search(name)), ["barn-udstyr"])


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


def _sweet(shelf: str, name: str) -> list[str]:
    """What is eaten as a snack or for dessert, and is not cooked with."""
    outer = shelf.split(">")[0].strip()
    if re.search(
        r"^(?:dyremad|baby|husholdning|person|pleje|helse|drikke|blomst|koed|fisk)", outer
    ):
        return []
    mine = bool(_SWEET_OUTER.search(shelf))
    if not mine and _NOT_SWEET.search(f"{shelf} | {name}"):
        return []
    for key, rx in _SWEET_SHELVES:
        if rx.search(shelf):
            if _BARS.search(name):
                return ["guf-noedder"]
            return ["guf-is"] if key == "guf-dessert" and _ICE.search(name) else [key]
    if mine:
        if _BARS.search(name):
            return ["guf-noedder"]
        # The innermost shelf first: "Chips, snacks og nødder > Popcorn". REMA 1000 has only one.
        inner = [p for p in shelf.split(" > ")[:0:-1] if p != "slik og chokolade"]
        for part in inner:
            if key := next((k for k, rx in _SWEET_KINDS if rx.search(part)), None):
                return [key]
        if len(inner) < 2:
            if _CHOCOLATE.search(name):
                return ["guf-chokolade"]
            return ["guf-noedder"] if name.endswith(" bar") else ["guf-slik"]
        return ["guf-slik"]
    if ">" in shelf:
        return ["guf-dessert"] if outer.startswith("mejeri") and _DESSERTS.search(name) else []
    if outer == "frost":
        rules = (("guf-dessert", _DESSERTS), ("guf-is", _ICE), ("guf-kager", _CAKES))
    elif outer == "kolonial":
        if _CEREAL.search(name) or re.search(r"krydderi|aroma|\brasp|creme\b|mix$|majs$", name):
            return ["guf-noedder"] if _BARS.search(name) or "noeddemix" in name else []
        rules = (("guf-noedder", _BARS), ("guf-noedder", _NUTS), ("guf-chips", _SNACKS),
                 ("guf-kager", _CAKES), ("guf-dessert", _DESSERTS))  # fmt: skip
    elif outer in ("mejeri", "koel"):
        rules = (("guf-dessert", _DESSERTS),)
    elif outer.startswith("broed"):
        rules = (("guf-kager", _CAKES),)
    else:
        return []
    return next(([key] for key, rx in rules if rx.search(name)), [])


# Bought before, and known by its name only. Wide on purpose: it only decides what is suggested.
_BY_NAME = _rx(
    r"slik|vingummi|lakrids|bols?[cj]h?er|tyggegummi|pastiller|skumfidus|haribo|(?:vanilje|chokolade|jordbaer)is\b|"
    r"is(?:pinde?|kager?)\b|\bkager?\b|\bnoedder\b"
)


def is_sweet(keys: Iterable[str]) -> bool:
    return any(k.startswith("guf-") for k in keys)


def sweet_name(name: str) -> bool:
    """Whether the name alone sounds like something from Sødt og salt."""
    name = plain(name)
    if _NOT_SWEET.search(name) or re.search(r"bagechoko|fisk|\bhunde|\bkatte", name):
        return False
    rules = (_BY_NAME, _CHOCOLATE, _BARS, _ICE, _CAKES, _SNACKS, _NUTS, _DESSERTS)
    return any(rx.search(name) for rx in rules)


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
