"""What a drink is, from the store's text. For the gluten check and for the list of drinks.

Beer is brewed from barley or wheat, so it holds gluten unless it is labelled gluten-free, also
when it is without alcohol. The stores often leave the word out ("Guld Tuborg (dåse)", "GOLDEN
IPA"), so it is known by its kind, its brewery or the store's own shelf.

Soda, water, juice and wine hold no grain. They are only called so when nothing in the text points
to something else: malt, oats, milk, cocoa, a smoothie, or sweets that taste of cola.
"""

from __future__ import annotations

import re
from typing import Literal, get_args

_SODA = re.compile(
    r"sodavand\b|\b(?:coca[\s-]?)?cola\b|\bpepsi\b|\bfanta\b|\bsprite\b|\bfaxe kondi\b|\bsquash\b|"
    r"\b7[\s-]?up\b|mountain dew|dr\.? pepper|\bschweppes\b|\btonic(?:\s?water)?\b|\btopform\b|\bginger ale\b|"
    r"\blimonade\b|\blemonade\b|\w*brus\b|\bcitronvand\b|\bappelsinvand\b|\bnikoline\b|"
    r"\bjolly\b|\bsport cola\b"
)
_WATER = re.compile(
    r"danskvand|kildevand|mineralvand|\bramlösa\b|\begekilde\b|\bblue keld\b|\biskilde\b|\bsan pellegrino\b"
)
_JUICE = re.compile(r"\w*juice\b|\w*frugtsaft\b|\bsaft\b|\w*(?:æble|pære)most\b|\bnektar\b")
# On the shelf for juice and cordial, a name must still say what it is.
_FRUIT = re.compile(
    r"(?:frugt|læske|bær|hyldeblomst|cool)\w*drik|drik (?:m\.|til)|\w+drik til|saft|lemonade|kokosvand|\w*most\b"
)
_WINE = {
    "red": re.compile(r"\brødvin\b"),
    "white": re.compile(r"\bhvidvin\b"),
    "rose": re.compile(r"\bros[eé]\s?vin\b|\bros[eé]\b"),
    "bubbles": re.compile(
        r"\bmousserende\b|\bchampagne\b|\bprosecco\b|\bcava\b|\bcr[eé]mant\b|\bsparkling\b|"
        r"\bsekt\b|(?<!d['’´])\basti\b|\bspumante\b|\bbobler\b"
    ),
}
# All a plain drink may say besides what it is. One word more, and we do not know it: "Cola popkorn".
_TASTE = re.compile(
    r"(?:blod)?appelsin|orange|citron|lemon|lime|citrus|æble|pære|ananas|mango|exotic|tropisk|fersken|"
    r"abrikos|passionsfrugt|passion|grapefrugt|grape|rabarber|hyldeblomst|(?:hind|jord|sol|blå|tyrke|tyt|"
    r"trane|hylde|kirse|skov)bær|multifrugt|druer?|tomat|gulerod"
)
_PLAIN_WORD = re.compile(
    r"original|classic|cloudy|pink|nul|zero|light|max|diet|uden|u|sukker|sukkerfri[t]?|b?free|kcal|kalorier|"
    r"øko|økologiske?|pk|pak|stk|dåser?|flasker?|pet|pant|ex|l|ltr|liter|cl|ml|x|m|med|og|af|frugtkød|bland|"
    r"blandet|selv|koncentrat|koncentreret|friskpresset|alkoholfri|rød|hvid|tør|sød|halvtør|vand|brus|b|"
    r"rema|harboe|nornir|ego|ribena|fevertree|tuborg|innocent|god|morgen|rynkeby"
)
_CIDER = re.compile(r"cider\b|\bsomersby\b|\bbreezer\b|\bshaker\b|\bsmirnoff ice\b")
_ENERGY = re.compile(r"energidrik|\benergy\b|\bred bull\b|\bmonster\b|\bbooster\b")

# The kinds of beer. Safe in any of the store's texts.
_BEER_KIND = re.compile(
    r"\bøl\b|\b(?:frokost|jule|påske|årgangs|julehvidt|pilsner|special|hvidt|hvede|fad|skibs|guld|sommer|craft)øl\b|"
    r"\bpilsner\b|\bpils\b|\b[nd]?ipa\b|\bpale ale\b|(?<!ginger )\bale\b|\bstout\b|(?<!trans)porter\b|"
    r"weissbier|weizen|\bwitbier\b|\bbi[eè]re\b|(?:jule|påske)bryg\b|\bbryghus\b|\bradler\b|\bshandy\b|\bpanach[eé]\b|\bbrewery\b|\bbrewing\b"
)
# Breweries. Some of them make soda too, which ``_SODA`` finds first.
_BREWER = re.compile(
    r"\bcarls(?:berg| jul| special)\b|\btuborg\b|\bheineken\b|\bguinness\b|\berdinger\b|"
    r"\bbenediktiner\b|\bcorona\b(?! ris)|\b1664\b|\bkronenbourg\b|\bmikkeller\b|\bjacobsen\b|"
    r"\balbani\b|\bskovlyst\b|\bbrewdog\b|\bleffe\b|\bgrimbergen\b|\bhoegaarden\b|\bstella artois\b|"
    r"\bperoni\b|\bbudweiser\b|\bsan miguel\b|\bstaropramen\b|\bkilkenny\b|\bnewcastle brown\b|"
    r"\broyal (?:export|classic|økologisk|pilsner)\b|\bgrøn tuborg\b|\bestrella\b|\bdamm\b"
)
# Brewed to be gluten-free. When the store does not say so, the label must be read.
FREE_BEER = re.compile(r"\bdaura\b")
# Not a plain drink, whatever else the text says.
_OTHER = re.compile(
    r"malt|\bøl|\bhard\b|\bgær|sirup|hvirvler|cola\s?flasker|gumm|trøf|truf|snack|sennep|popkorn|"
    r"snegle|salami|\bfond\b|harissa|hummus|fritter|salat|\blage\b|pulver|brusetab|grillet|kalv|"
    r"(?:ginger|root) beer|barley|wheat|\brye\b|\bsake\b|gl[øö]gg|ornament|\bte\b|\btea\b|\bbyg\b|havre|\boats?\b|\bkorn|kvass?\b|fuldkorn|spritz|gave|\bkurv|smoothie|shake\b|\bshots?\b|\w*shot\b|protein|"
    r"kakao|mælk|kaffe|latte|cappuccino|espresso|kombucha|kefir|yoghurt|\bris|soja|mandel|grød|kiks|"
    r"eddike|sauce|sovs|gel[eé]|vingummi|\b(?:is|vandis|softice)\b|ispind|sodavandsis|kylling|okse|gris|svin|\bkød|skinke|laks\b|pølse|gryde|marine|chokolade|slik|haribo|"
    r"bolsje|pastil|tyggegummi|slush|popcorn|chips|kage|glas\b|flaskehold|\blys\b|bloklys|vodka|\bgin\b|\brom\b|\brum\b|"
    r"whisky|likør|\bmos\b|marmelade|grapefrugt \d"
)
# nemlig's search only says "Drikke", "VIN" or "Køl".
_SHELF = re.compile(r"drikke|^vin$")
_COLD = re.compile(r"^køl$")  # juice, and much that is not a drink
_JUST_WATER = re.compile(r"^vand\b(?!\s?-)")
_BEER_SHELF = re.compile(r"(?:^|>\s*|special)øl\s*$|(?:^|>\s*)øl\s*(?:>|&)")
_VOLUME = re.compile(r"[\d.,]*\d\s*(?:l|cl|ml|dl|ltr)\b", re.IGNORECASE)
_WEIGHT = re.compile(r"\d\s*(?:g|gr|kg)\b", re.IGNORECASE)
_NO_SUGAR = re.compile(
    r"sukkerfri|\bzero\b|\bnul$|\bnul\b(?! alkohol)|\bmax\b|\blight\b|\bdiet\b|(?:uden|nul|0)\s+sukker|\bsugar\s*free\b|"
    r"\b(?:0|nul)\s+(?:kalorier|kcal|sukker)|\bno sugar\b"
)
_NO_ALCOHOL = re.compile(r"alkoholfri|\b0[.,][0-5]\s*%?|\b0\s*%|non[\s-]?alcoholic")


def kind(name: str, details: str = "", shelf: str | None = None) -> str | None:
    """beer, soda, water, juice, red, white, rose, bubbles, cider or energy. None: something else,
    or nothing we are sure of. ``details``: the size and brand text. ``shelf``: the store's
    category."""
    name, details, shelf = name.lower(), details.lower(), (shelf or "").lower()
    text = " ".join(f"{name} {details}".split())
    in_shelf = bool(_SHELF.search(shelf))
    if not in_shelf and _WEIGHT.search(details) and not _VOLUME.search(details):
        return None  # sweets that taste of cola, cheese with beer
    if _CIDER.search(text) and "eddike" not in text:
        return "cider"
    soda = _SODA.search(text)
    beer = _BEER_KIND.search(text) or _BREWER.search(text) or _BEER_SHELF.search(shelf)
    if beer and not soda and not _WATER.search(text):
        return "beer"
    if _BEER_KIND.search(text):  # beer mixed with soda, or soda from a brewery: read the label
        return None
    if _OTHER.search(_VOLUME.sub(" ", text)):
        return None
    if _COLD.search(shelf):
        # Ready meals stand there too: "Ribbensteg i æblemost". The name may hold nothing else.
        plain = _JUICE.search(name) and _VOLUME.search(details) and _nothing_else(name)
        return "juice" if plain else None
    if shelf and not in_shelf and "juice" not in shelf:
        return None  # chicken in cola
    if not in_shelf and not _VOLUME.search(details) and re.search(r"\b(?:i|med|m|på|til)\b", name):
        return None
    if _ENERGY.search(text) or "energidrik" in shelf:
        return "energy"
    if not in_shelf and not _VOLUME.search(text) and not _nothing_else(text):
        return None  # only a name to go by, and it says more than the drink
    # "Vand m. brus citrus" is no soda.
    if in_shelf and _JUST_WATER.search(name) and ("> vand" in shelf or _nothing_else(name)):
        return "water"
    # The shelf alone is not enough: other drinks stand there too. "Blodappelsin" there is soda.
    if soda or "sodavand" in shelf and _only_a_taste(text):
        return "soda"
    if _WATER.search(text):
        return "water"
    if (
        _JUICE.search(text)
        or in_shelf
        and re.search(r"> (?:juice|saft)", shelf)
        and (_FRUIT.search(name) or _only_a_taste(text))
    ):
        return "juice"
    order = ("bubbles", "rose", "red", "white")
    for found in order:
        if _WINE[found].search(text):
            return found
    if in_shelf:
        for found, word in zip(order, ("mousserende", "rosevin", "rødvin", "hvidvin"), strict=True):
            if word in shelf.replace("é", "e"):
                return found
    return None


# What a drink looks like: for the icon only, and never for the gluten check.
Look = Literal[
    "beer", "soda", "cola", "water", "juice", "cordial",
    "red", "white", "rose", "bubbles", "cider", "energy",
]  # fmt: skip
_COLA = re.compile(r"cola\b|\bpepsi\b")
_CORDIAL = re.compile(r"\bsaft\b|saftevand|drik\b|opblanding|koncentreret|> saft")
_DRINK_SHELF = re.compile(r"drikke|^vin$|\bøl\b")
_WINE_SHELF = re.compile(r"^vin$|^drikkevarer\b.*(?:vin\b|ros[eé])")
_TOLD = {
    "bubbles": re.compile(r"mousserende|\bchampagne\b|\bcava\b"),
    "rose": re.compile(r"\bros[eé]\s?vin\b|\bros[eé]\b"),
    "red": re.compile(r"rødvin\b"),
    "white": re.compile(r"hvidvin\b"),
}


def look(name: str, details: str = "", shelf: str | None = None) -> Look | None:
    """Which icon a drink gets. ``kind``, but the store's own shelf decides the colour of a wine,
    also when we are not sure enough of the product to list it."""
    found, shelf = kind(name, details, shelf), (shelf or "").lower()
    details = details.lower()
    if found in ("beer", "cider") and shelf and not _DRINK_SHELF.search(shelf):
        return None  # mustard with beer
    if found in (None, "red", "white", "rose") and _WINE_SHELF.search(shelf):
        told = [k for k, words in _TOLD.items() if words.search(f"{shelf} | {details}")]
        found = told[0] if told else found
    text = f"{name.lower()} {details}"
    if found == "soda" and _COLA.search(text):
        return "cola"
    if found == "juice" and not re.search(r"juice|nektar|most\b", text):
        return "cordial" if _CORDIAL.search(f"{text} {shelf}") else "juice"
    return found if found in get_args(Look) else None


def _nothing_else(text: str) -> bool:
    """Whether a text names a plain drink and no more: "Hvidvin", "Coca-Cola zero"."""
    for pattern in (_SODA, _WATER, _JUICE, *_WINE.values(), _ENERGY):
        text = pattern.sub(" ", text)
    return all(
        _PLAIN_WORD.fullmatch(w) or _TASTE.fullmatch(w) for w in re.findall(r"[^\W\d_]+", text)
    )


def _only_a_taste(text: str) -> bool:
    return bool(_TASTE.search(text)) and _nothing_else(text)


def sugar_free(text: str) -> bool:
    return bool(_NO_SUGAR.search(text.lower()))


def without_alcohol(text: str) -> bool:
    return bool(_NO_ALCOHOL.search(text.lower()))
