"""Gluten check for products and ingredients.

Celiac disease means no gluten at all, so the rules are cautious:

* ``contains``  the name holds a gluten grain or a food that is normally made from one
  (hvede, rug, byg, spelt, havre, pasta, brød, rasp, sojasauce, øl ...).
* ``safe``      the name says it is gluten-free ("glutenfri"), or it is a plain food that is
  gluten-free by nature (fresh vegetables, plain meat and fish, eggs, milk, rice, potatoes ...)
  and the name has no sign of processing (marineret, paneret, sauce, pølse ...).
  Every word in the name must be one we know (see ``_FOOD`` and ``_NEUTRAL``), so an unknown
  word ("grissini", "ciappa", "pad thai") can never slip through because of another word.
* ``uncertain`` everything else. We only see the store's product name, category and size text, not the
  label, so a processed product is never called safe on a guess. The household checks the
  label once and approves the product (see ``Profile.approved_products``); after that it
  counts as safe.

When the store's ingredient list is known (``declarations.py``), ``classify_product`` uses it too
(``ingredients.py``). A gluten grain in it always rules the product out, whatever the name says. A
whole list without one settles an uncertain product, but never one whose name says gluten, and not
flour, groats and flakes: they are milled next to wheat and must be labelled gluten-free.

Oats count as ``contains`` unless they are sold as gluten-free, as the Danish celiac
association advises.

Trace warnings ("kan indeholde spor af gluten, hvede, byg ...") are not gluten in the product:
Sundhedsstyrelsen says they have no practical meaning for people with celiac disease. So the
warning is taken out before the check, and the verdict carries ``trace=True`` so the app can show
a small note. A real gluten word elsewhere still means ``contains``, and a trace warning never
makes an unknown or processed product safe by itself. That holds for bread and starch too: the
household asked for it. Who wants to be asked about traces turns that on for a member.
"""

from __future__ import annotations

import hashlib
import re
from enum import StrEnum
from functools import lru_cache
from typing import Any, NamedTuple

from pydantic import BaseModel, Field

from . import drink_words
from .ingredients import Finding, is_whole, read, says_too_little
from .short_lists import wine_with_sulfites

PLAIN = "Naturligt glutenfri råvare."
DRINK = "Drik uden korn."
BEER = "Øl er brygget på malt."


class GlutenStatus(StrEnum):
    SAFE = "safe"
    UNCERTAIN = "uncertain"
    CONTAINS = "contains"


class GlutenVerdict(BaseModel):
    status: GlutenStatus
    reason: str
    trace: bool = False  # the label only says "kan indeholde spor af gluten"
    declared: bool = False  # it rests on the ingredient list on the store's website
    names: str | None = None  # the gluten grain that the ingredient list names
    withdrawn: bool = False  # the household approved it, but the ingredient list names gluten
    # The household's other allergens that it holds, or that the label must be read for. Only set
    # by ``allergy.rate``, which can make a verdict stricter and never milder.
    allergens: list[str] = Field(default_factory=list)
    # Only for ordinary goods: the gluten check would not have called it a plain food. A sausage
    # with garlic is no reason to worry then, but still not what "kylling" means.
    mixed: bool = False


# "Glutenfri" on the label: under 20 mg/kg by EU law.
class _Claim:
    """A gluten-free claim in a name or size. "Ikke glutenfri" is none."""

    _says = re.compile(r"gluten\s*-?\s*fri|uden gluten|fri for gluten|glutenfree|gluten free")
    _not = re.compile(
        r"\b(?:ikke|not)\s+(?:\w+\s+){0,2}?(?:gluten\s*-?\s*fr(?:i\w*|ee)|uden gluten)"
    )

    def search(self, text: str) -> re.Match[str] | None:
        return self._says.search(self._not.sub(" ", text))

    def sub(self, new: str, text: str) -> str:
        return self._says.sub(new, text)


_GLUTEN_FREE = _Claim()

# Safe compounds that hold a gluten word inside them: removed before the gluten check.
_SAFE_COMPOUNDS = [
    "boghvede",  # buckwheat is not wheat
    "rismel",
    "majsmel",
    "majsstivelse",
    "kartoffelmel",
    "kikærtemel",
    "mandelmel",
    "kokosmel",
    "tapiokamel",
    "risnudler",
    "glasnudler",
    "rispapir",
    "majstortilla",
    "majs tortilla",
    "tamarindpasta",  # a fruit paste. Before "tamari", which it begins with
    "tamari",
    # Spice pastes, not pasta. Only as one word: "karry pasta" can be a dish with pasta. They
    # still ask for the label unless the ingredient list is read and has no gluten.
    "karrypasta",
    "misopasta",
    "wasabipasta",
    "majsrasp",  # crumbs of corn. See _MUST_BE_LABELLED
    "risengrød",
    "polenta",
    "hirseflager",
    "quinoaflager",
    "rugeæg",  # not rye
    "musling",  # not "musli"
    "byggeri",
    "malteserkors",  # a brand of yeast
    "isomalt",  # a sugar
]

# Words that mean gluten. Short words only match at the start of a word or compound part.
_CONTAINS_PATTERNS: list[tuple[str, str]] = [
    (r"hvede|hvedmel", "hvede"),
    (r"(?:^|[\s\-])rug|rugbrød|rugmel|rugkerner|fuldkornsrug", "rug"),
    (r"(?:^|[\s\-])byg|bygmel|byggryn|perlebyg|bygmalt", "byg"),
    (r"spelt", "spelt"),
    (r"emmer|enkorn|kamut|khorasan|durum|semulje|mannagryn", "hvedesort"),
    (r"havre|müsli|musli|granola", "havre"),
    (r"seitan", "seitan (hvedegluten)"),
    (r"couscous|bulgur|freekeh", "hvedeprodukt"),
    (
        (
            r"pasta|spaghetti|penne|fusilli|lasagne|tagliatelle|makaroni|farfalle|tortellini"
            r"|ravioli|gnocchi|orzo"
        ),
        "pasta",
    ),
    (r"nudler|(?<!ris)(?<!glas)nudel|ramen|udon", "nudler"),
    (
        r"brød|bolle|rundstykke|baguette|ciabatta|flute|toast|pita(?!haya)|naan|wrap|tortilla|burgerbolle",
        "brød",
    ),
    (r"rasp(?!berr)|panko|paneret|paneer?ing", "rasp/panering"),
    (r"(?:^|[\s\-])mel(?:et)?(?:$|[\s\-,])|hvedemel|fuldkornsmel|grahamsmel", "mel"),
    (
        (
            r"æbleskive|honninghjerte|peber\s?nød(?!\w* krydderi)|vaniljekrans|klejne|"
            r"kiks|digestive|knækbrød|(?<!\bs)kage|kringle|wienerbrød|croissant|vaffel|vafler|"
            r"pandekage|pizza|tærte"
        ),
        "bagværk",
    ),
    (r"malt|(?:^|[\s\-])øl(?:let|len)?(?:$|[\s\-,])|ølbrød", "malt/øl"),
    (r"soja\s*sauce|sojasovs|ketjap|teriyaki|hoisin|østerssauce|østerssovs", "sojasauce"),
    (r"cornflakes|cheerios|krymmel", "morgenmad med malt/hvede"),
    (r"gluten(?!\s*-?\s*fri)", "gluten"),
    (
        (
            r"grissini|ciap+a|crouton|crostini|bruschetta|cracker|focaccia|bagel|panini|pretzel"
            r"|muffin|cookie|scone|donut|brownie|cheesecake|butterdej|filodej|(?:^|\s)\w*dej(?:$|\s)"
            r"|strudel|quiche|calzone|biscuit|tempura|cordon bleu|gyoza|for[åa]rsrulle|vafler|snurre|brioche|foc+ac+ia|krustade|frøsnapper|mysli"
            r"|(?:^|\s)oat(?:s|\W|$)"
        ),
        "bagværk/dej",
    ),
]
_CONTAINS = [(re.compile(p), why) for p, why in _CONTAINS_PATTERNS]

# These words name the grain itself, so no list can make "Hvedemel" or "Müslibar" fine.
_GRAIN_ITSELF = frozenset({
    "hvede", "rug", "byg", "spelt", "hvedesort", "havre", "seitan (hvedegluten)", "hvedeprodukt",
    "mel", "malt/øl", "gluten",
})  # fmt: skip
# What a product goes with, tastes of or looks like, and not what it is: sauce for pasta, spice for
# pizza, marzipan "bread". Only the whole ingredient list can clear one of these, never the name.
_ONLY_NAMED_SO = re.compile(
    r"(?:pizza|pasta|nudel|lasagne|burger|pita|bruschetta|toast)(?:-? og (?:pita|burger))?[\s-]*"
    r"(?:sauce|sovs|topping|krydderi|ost(?=\b|er)|dressing|farve|pesto)\w*"
    r"|\btil (?:for[åa]rsruller|pasta|pizza|nudler|burgere?|toast)\b|krydderiblanding pasta"
    r"|(?:karry|chili|ansjos|reje|vanilje|peber|peberrods|suppe)[\s-]?pasta"
    r"|tortilla[\s-]*(?:chips|strips)|marcipanbrød|krymmel|islagkage|(?:ris|majs)(?:- og majs)?\s?kiks|riskage"
    r"|(?:fiske|fløde|kød|køds)bolle\w*|(?:pebernød|kage)(?:krydderi|creme|mousse|glaze)\w*"
    r"|teriyaki|hoisin|østers(?:sauce|sovs)"
)

# Signs of processing: a product with one of these is never safe on a guess.
_PROCESSED = re.compile(
    r"(?:kartoffel|rødbede|gulerods?|kåls?|bønne|broccoli|linse|tomat|agurke|majs|kikærte)salat|"
    r"marine|krydre|paner|sauce|sovs|dressing|pølse|frikadelle|færdig|pålæg|rullepølse|"
    r"leverpostej|postej|bouillon|fond|mix|blanding|krydderiblanding|kebab|gyros|nuggets|"
    r"burger|bøf med|fyld|gratin|lasagne|suppe|dip|pesto|chips|snack|slik|chokolade|(?:^|\s)is(?:$|\s)|"
    r"yoghurt med|skyr med|müsli|granola|smagt|smag|aroma|medister|bacon|skinke i tern|"
    r"forårsrulle|dumpling|tærte|fiskefrikadelle|riste|sprød|indbagt|røget|fiskefilet i|fiskepinde|panerede"
)

# "with something": the something can hold gluten. Skin, bones and top are fine.
_WITH = re.compile(
    r"(?:^|[\s/])(?:m\.|m/(?=\s*\w{2})|med\b)(?!\s*(?:skind|ben\b|rygben|top\b|stilk|sten\b|blade|bimørbrad))|tilsat (?!vand|sukker)|vegan"
)

# Plain foods that are gluten-free by nature (when not processed), as parts of a compound word.
_FOOD = (
    r"kartof+el|kartofler|ris|risotto|risottoris|quinoa|amarant|gulerod|gulerødder|løg|porre|"
    r"selleri|pastinak|rødbede|kål|broccoli|blomkål|spinat|salat|agurk|tomat|peberfrugt|squash|"
    r"aubergine|ært|bønne|bønner|linse|kikært|edamame|champignon|svampe|avocado|ingefær|chili|"
    r"citron|lime|kirse|drue|haricots?|verts?|æble|pære|banan|appelsin|klementin|mandarin|bær|jord|blå|hind|vindrue|melon|"
    r"kiwi|ananas|mango|blomme|nektarin|fersken|persille|dild|basilikum|koriander|purløg|timian|"
    r"rosmarin|asparges|radise|oliven|sukker|sugarsnap|majs|hjerte|iceberg|spids|hvid|cherry|"
    r"kylling|kalkun|and|okse|kalv|kalve|svin|gris|grise|lam|kød|mørbrad|filet|bryst|lår|over|under|"
    r"kotelet|steg|culotte|cuvette|entrecote|striploin|ribeye|chateaubriand|bøf|bøffer|steak|"
    r"tykkam|tyksteg|grydesteg|laks|torsk|sej|rødspætte|kuller|makrel|sild|tun|reje|musling|"
    r"ørred|pangasius|æg|mælk|let|mini|sød|skummet|kærne|fløde|piske|madlavning|creme|fraiche|"
    r"smør|yoghurt|skyr|ylette|hytte|ost|skive|mozzarella|halloumi|feta|parmesan|raps|solsikke|olie|eddike|"
    r"salt|honning|nød|nødder|mandel|mandler|cashew|valnød|hasselnød|hasselnødder|valnødder|"
    r"græskar|kerne|kerner|hørfrø|chiafrø|kokos|puré|passata|rosin|dadler|abrikos|tofu|bagekartofler|"
    r"kidney|clementin|blad|forår|skole|roastbeef|kølle|flæske|ribben|nakke|bov|skank|poussin|"
    r"flanksteak|"
    # Fresh fruit, vegetables and herbs: "kinakål", "rosenkål", "granatæble", "bønnespirer".
    r"kinakål|rosenkål|knoldselleri|granatæble|tranebær|bønnespirer|spirer|pak|choi|okra|"
    r"citrongræs|mynte|fennikel|jordskok|"
    r"persillerod|persillerødder|majroe|rucola|papaya|rabarber|portobello|shiitake|hokkaido|butternut"
)
# Words that say how a plain food is cut, packed, graded or grown. No recipe information.
_NEUTRAL = (
    r"øko|økologisk|økologiske|dansk|danske|frisk|friske|frost|frosne|frossen|dåse|bundt|naturel|"
    r"stor|store|lille|små|baby|røde?|rødt|grøn|grønne|gul|gule|hvide|sorte|brune?|søde?|"
    r"hakkede?|hakket|flåede|pillede|skrællede|skåret|skåren|hel|hele|halve|revet|kogte|"
    r"strimler|tern|stykke|stykker|skiver|skind|ben|top|formodne(?:t|de)|moden|kæmpe|cara|creta|star|kasse|mørk|split|courgette|bleg|sten|stilk|blade|rygben|zittauer|roscoff|"
    r"vaskede|runde|lange|royal|nashi|lucas|doyenne|katrine|navel|kernefri|stenfrie?|net|pose|krus|"
    r"bredbladet|buketter|mini|boskoop|belle|snittet|løse|kogepose|parboiled|tricolore|fine|"
    r"kogt|pastinakker|skal|koldtvands|koldvands|grønlandske|vannamei|portioner|"
    r"ridset|xl|bov|"
    r"frilands|frilandsæg|skrabeæg|fritgående|"
    r"jersey|angus|hereford|wagyu|basmati|jasmin|mild|mellemlagret|lagret|jomfru|ekstra|"
    r"conference|pink|lady|golden|delicious|gala|elstar|granny|smith|ball|tip|gammeldags|usaltede?"
)
# Short words, only allowed on their own (never as a piece of a longer word).
_SHORT = r"vand|af|i|og|med|u|uden|str|s|m|l|stk|g|kg|cl|dl|ml|pk|ca|mm"
_WORD = re.compile(rf"(?:{_SHORT})|(?:(?:{_FOOD}|{_NEUTRAL})(?:er|en|ne|e|r|n|s)?)+")
_HAS_FOOD = re.compile(_FOOD)


def _only_plain_food(text: str) -> bool:
    """Every word is a plain food or a neutral word, and at least one is a food."""
    words = re.findall(r"[^\W\d_]+", text)
    if "smør" in words:  # only salted butter: other salted food is often seasoned too
        words = [w for w in words if w != "saltet"]
    return any(_HAS_FOOD.search(w) for w in words) and all(_WORD.fullmatch(w) for w in words)


# One food is plain, two together are a recipe: "Hvidløgssmør", "Flødeost purløg", "Laks citron".
# The seasoning can hold gluten and the store's name does not tell, so the label must be read.
_KINDS = {
    "herb": r"hvidløg|purløg|persille|dild|basilikum|koriander|timian|rosmarin|chili|ingefær|citron|"
    r"lime",
    "sweet": r"sukker|honning",
    "salt": r"salt",
    "dairy": r"mælk|fløde|creme|fraiche|smør|yoghurt|skyr|ylette|hytte|ost|mozzarella|feta|parmesan",
    "meat": r"kylling|kalkun|and|okse|kalve?|svine?|grise?|lam|kød|mørbrad|kotelet|steg|culotte|"
    r"cuvette|entrecote|striploin|ribeye|chateaubriand|bøf|bøffer|steak|tykkam|roastbeef|ribben|"
    r"poussin|flanksteak|laks|torsk|sej|rødspætte|kuller|makrel|sild|tun|reje|musling|ørred|"
    r"pangasius",
    "egg": r"æg",
    "oil": r"olie|raps",
    "vinegar": r"eddike",
    "nut": r"nødder|nød|mandel|mandler|cashew|solsikke|hørfrø|chiafrø",
    "grain": r"ris|risotto|quinoa|amarant",
    "tofu": r"tofu",
    "produce": r"kartof+el|kartofler|gulerod|gulerødder|løg|porre|selleri|pastinak|rødbede|kål|"
    r"broccoli|spinat|salat|agurk|tomat|peberfrugt|squash|aubergine|ært|bønner?|linse|kikært|"
    r"edamame|champignon|svampe|avocado|æble|pære|banan|appelsin|klementin|clementin|mandarin|bær|"
    r"drue|haricot|vindrue|melon|kiwi|ananas|mango|blomme|nektarin|fersken|asparges|radise|oliven|majs|"
    r"græskar|kokos|rosin|dadler|abrikos|sugarsnap|spirer|okra|citrongræs|mynte|fennikel|jordskok|"
    r"persillerod|persillerødder|majroe|rucola|papaya|rabarber|portobello|shiitake|hokkaido|butternut|"
    r"granatæble",
}
# One food whose name holds two: olive oil, coconut milk, sugar snaps.
_ONE_FOOD = [
    (re.compile(r"(?:oliven|raps|solsikke|kokos|ris|majs|vindrue\w*|græskarkerne|valnødde?)olie"), "olie"),
    (re.compile(r"kokos(?:mælk|fløde)"), "kokos"),
    (re.compile(r"æbleeddike"), "eddike"),
    (re.compile(r"sukker(?=ært|majs)|honning(?=melon)|smør(?=bønne|salat)|okse(?=hjertetomat)"), ""),
    (re.compile(r"(?<=blomkåls)ris|(?<=blomkål)ris"), ""),
]  # fmt: skip
# Longest first, and with the neutral words, so "frost" is not cheese and "mandarin" is not duck.
_PIECES = re.compile(
    "|".join(
        f"(?P<{kind}{n}>{word})"
        for word, kind, n in sorted(
            (
                (w, kind, n)
                for kind, words in {
                    **_KINDS,
                    "none": "frost|frosne|frossen|dansk|danske|islandsk|grønlandske|frilands",
                }.items()
                for n, w in enumerate(words.split("|"))
            ),
            key=lambda t: -len(t[0]),
        )
    )
)


def _kinds(text: str) -> set[str]:
    """The kinds of food a text names, e.g. {"herb", "dairy"} for "hvidløgssmør"."""
    for pattern, one in _ONE_FOOD:
        text = pattern.sub(one, text)
    kinds = {(m.lastgroup or "").rstrip("0123456789") for m in _PIECES.finditer(text)}
    return kinds - {"none"}


_ADDED = {"herb", "sweet", "salt", "produce"}
_ADDED_WORD = re.compile(
    r"\burter?\b|krydderurt|\bpeber\b|paprika|karry|barbecue|\bbbq|trøffel|vanilje|ramsløg"
)


def _something_added(name: str, details: str) -> bool:
    """Seasoned, flavoured or mixed. The size text may be the only place that says so:
    "Flødeost", "200 g / purløg / Buko"."""
    kinds = _kinds(name)
    if len(kinds) > 1 or _ADDED_WORD.search(details):
        return True
    words = [w for w in re.findall(r"[^\W\d_]+", details) if _WORD.fullmatch(w)]
    return bool((_kinds(" ".join(words)) & _ADDED) - kinds)


# Meat and fish from another aisle than the meat, fish or freezer one is cold cuts, ready food or
# canned: "Kyllingebryst" in the chilled aisle is sliced for bread and can hold gluten.
_MEAT = re.compile(
    r"kylling|kalkun|andebryst|roastbeef|okse|kalv|svin|gris|lam|kød|mørbrad|laks|torsk|sej|makrel|sild|"
    r"tun|reje|musling|ørred"
)


# The shelf with fruit and vegetables: a name there is mostly a sort or a place ("Fuji æbler",
# "Samsø kartofler"), so it need not be a word we know. But it must name the fruit or vegetable, and
# nothing may show that it is made into something.
# Only as the aisle itself: "Konserveret frugt & grønt" is tins and jars.
_PRODUCE_SHELF = re.compile(r"^\s*frugt (?:&|og) grønt")
_PRODUCE = re.compile(
    rf"{_KINDS['produce']}|{_KINDS['herb']}|frugt|tomat|peber|mynte|estragon|oregano|salvie|merian|karse|"
    r"gurkemeje|rucola|pak ?choi|portobello|shiitake|østershat|kantarel|hokkaido|butternut|fennikel|"
    r"jordskok|persillerod|\bbeder\b|majroe|\bkart\b|batat|artiskok|sugar ?snaps?|spirer|skud\b|"
    r"rabarber|\bribs\b|granat|papaya|\bkaki\b|physalis|litchi|lychee|figen|figner|golden delicious|"
    r"pink lady|cantaloupe|galia"
)
_PREPARED = re.compile(
    r"rist|røst|sprød|stuve|ringe\b|hasselback|både\b|fritter|krokett|kompot|chutney|relish|ketchup|"
    r"karamel|sirup|lage\b|røge[dt]|langkål|honning(?! ?melon)|"
    r"måltid|menu|bowl|\bkit\b|c(?:æ|ae)sar|falafel|hummus|fars\b|deller\b|spread|creme|\bmos\b|mosede|"
    r"kartoffelmos|bund\b|bunde\b|rösti|røsti|pandekage|\bwok|tørre[dt]|syltet|syltede|pickle|kimchi|"
    r"krydder(?!urt)|stegt|bagt|grill|gratin|puré|smoothie|juice|grød|\bret\b|færdig|ovnklar|"
    r"flødekartof|frugt(?:stæng|stang|snack|læder)|dyppe|tapenade|guacamole|salsa|coleslaw|råkost|bar\b|chips|kugler|bites|\bret\w*mix"
)
# Not a sign of anything made there: "Snack gulerødder" are small, "Salat mix" is leaves.
_PRODUCE_SIZE = re.compile(
    r"\bsnack(?=\s?(?:agurk|peber|gulerød|gulerod|tomat|æble|pære))|\s*mix\b"
)


def _fresh_produce(text: str, details: str, category: str) -> bool:
    if not _PRODUCE_SHELF.search(category):
        return False
    text = (
        _PRODUCE_SIZE.sub(" ", text)
        if re.search(r"snack|salat|svampe|tomat|chili|peber|druer", text)
        else text
    )
    both = f"{text} / {details}"
    # Only the words we know: "and" is no duck in "Lammefjordskartofler, land se vare".
    words = [w for w in re.findall(r"[^\W\d_]+", text) if _WORD.fullmatch(w)]
    return bool(
        _PRODUCE.search(text)
        and not _MADE_OF_PLAIN.search(text)
        and not _PREPARED.search(both)
        and not _PROCESSED.search(both)
        and not re.search(
            r"(?:^|[\s/])(?:m\.|m/)(?!\s*(?:top|stilk|blade|sten))|\bmed\b(?!\s+(?:top|stilk|blade|sten))|tilsat",
            both,
        )
        and not (_kinds(" ".join(words)) - {"produce", "herb", "sweet"})
    )


_GRAIN_FREE = {"soda", "water", "juice", "red", "white", "rose", "bubbles"}


# Words of plain food that together name something made: rolls, biscuits, minced and mixed goods.
_MADE_OF_PLAIN = re.compile(
    # A salad is mixed with a dressing, unless it is the plant: "icebergsalat".
    r"\b(?!(?:iceberg|hjerte|smør|hoved|feldt?|romaine|spids|baby|blad|pluk|krøl|rucola|mini|grøn)\w*salat)"
    r"\w+salat(?:er|en)?\b|"
    r"\b(?:kartof|rødbede|gulerod|gulerød|\w*kål|bønne|broccoli|linse|tomat|agurk|majs|kikært|æble|squash|"
    r"avocado|melon|frugt|selleri)\w*[\s-]salat\b|"
    # "Kernestykker" are rolls and "mandelstykker" are biscuits. Meat, fish and cheese are cut so.
    r"(?:kerne|mandel|honning|rosin|smør|mælke?|fløde|sukker|æble|bær|abrikos|kokos|yoghurt|majs|"
    r"ært|bønne|linse|nødd?e?|cashew|solsikke|græskar|hjerte)\w{0,3}[\s-]?(?:stykke|snitte)|"
    r"(?:kerne|mandel|honning|mælke?|smør|rosin|bær|sukker|yoghurt|majs|citron|æble)\w{0,3}[\s-]?skive|"
    # Minced: often with crumbs, and made of peas or wheat protein too.
    r"(?:kylling|kalkun|svin|gris|lam|kød|mini|laks|torsk|sej|tun)\w{0,3}[\s-]?bøf|"
    # Mash, and beans in sauce.
    r"\b(?!tomat|æble|frugt)\w+puré|bønner i tomat|"
    # Biscuits, chocolates and bread are shaped as hearts: "Mandelhjerter", "Søde hjerter".
    r"(?:mandel|nødde?|sukker|honning|smør|abrikos|dadel|kokos|ris|mælke?|\w*bær|søde?|mini|røde?|hvide?)"
    r"[\s-]?hjerter|"
    # Roasted with soy sauce, and a risotto that only needs water.
    r"salat[\s-]?kerner|\bkerner og\b|\bog kerner\b|\brisotto\b|(?:smør|oste?|fløde ?ost)[\s-]?creme|"
    r"(?:ært|bønne|linse|kikært|soja|tofu)\w{0,3}[\s-]?(?:filet|bøf|steak)"
)
# Wheat hides in these although the name is only the plain food. Danish cooking cream is thickened
# with wheat flour or starch, so it must be proved by its ingredient list or a gluten-free mark.
_THICKENED = re.compile(r"(?:mad)?lavnings?fløde|fløde\b.*\bmadlavning")
CREAM = "Madlavningsfløde er ofte jævnet med hvede: tjek etiketten for gluten."
# And REMA 1000's frozen "Rødspættefileter" are breaded: only the ingredient list says so. So fish
# in pieces from an unknown shelf, and all meat and fish in the freezer, are not safe while the
# list could not be read.
_FISH_PIECES = re.compile(
    r"(?:laks|torsk|\bsej|rødspætte|kuller|makrel|sild|\btun|ørred|pangasius|fiske?)\w*[\s-]?"
    r"(?:filet|stykke|portion|loin|strimler|tern)"
)
# Sliced for bread, sweets and dried fruit rolled in wheat starch: only the shelf or the list tells.
_TOLD_BY_SHELF = re.compile(r"roastbeef|kokostern|\bstrimler\b.*bær|bær.*\bstrimler\b")
# Shelves where the plain name is only the taste or the main thing in it: "Gule ærter" among the
# ready meals is a soup, and "Pære & banan" among the yoghurts is a yoghurt.
_MADE_SHELF = re.compile(
    r"brød|\bkager?\b|æbleskive|bager|kiks|\bdej\b|færdigret|måltid|pizza|kødpålæg|\bpålæg\b|pålægs|"
    r"\bchips\b|snacks?\b|slik|dessert|konfekt|morgenmad|müsli|grød|chokolade|marmelade|pastil|bolsje|sauce|sovs|dressing|suppe|"
    r"vegetar|vegansk|plantebas|kødfri|kartoffeltilbehør|kartoffelsalat|(?:^|> *)is(?: |$)|ispind"
)
# Dried fruit, nuts, seeds and honey keep their place among the snacks and the spreads.
_DRY = re.compile(r"nød|mandel|mandler|cashew|rosin|dadler|abrikos|kerne|frø|honning")
# Plain foods that none of ``_KINDS`` names.
_PLAIN_TOO = re.compile(
    r"halloumi|iceberg|lagret|nakke|passata|græskarkerne|skank|kølle|hjerter af|rabarber|mynte|fennikel|"
    r"jordskok|persillerod|persillerødder|majroe|rucola|papaya|portobello|shiitake|okra|pak ?choi|"
    r"spirer|hokkaido|butternut|granat"
)
# "Hvide bønner", "420 g / i tomat": the size text is the only place that tells.
_IN_SAUCE = re.compile(r"\bi (?:tomat|chili|karry|sennep|lage|marinade|dild)")
_CULTURED_SHELF = re.compile(r"yoghurt|skyr|kvark|koldskål")


def _made(text: str, category: str) -> bool:
    """Whether plain words are not enough: the name must clearly be the plain food itself."""
    kinds = _kinds(text)
    if _MADE_OF_PLAIN.search(text) or not (kinds or _PLAIN_TOO.search(text)):
        return True
    if _MADE_SHELF.search(category):
        # Oil and vinegar stand next to the dressings, and prawns next to the cold cuts.
        return not (_DRY.search(text) or kinds and kinds <= {"oil", "vinegar"} or "reje" in text)
    return bool(_CULTURED_SHELF.search(category) and kinds != {"dairy"})


def _normalise(text: str) -> str:
    text = text.lower()
    for compound in _SAFE_COMPOUNDS:
        text = text.replace(compound, " ")
    return " ".join(text.split())


# "Kan indeholde spor af gluten, byg, rug, hvede, etc." up to the end of the sentence or field.
# It stops at "indeholder" or "ingredienser", so a real ingredient after it is still read.
_UNTIL_END = r"(?:(?!\bindeholder\b|ingrediens)[^./;:()\n])*"
_TRACE = re.compile(
    rf"(?:kan\s+)?(?:indeholde\s+)?(?:små\s+)?spor\s+af\s*:?{_UNTIL_END}"
    rf"|(?:produceret|fremstillet|pakket)\s+(?:på|i)\s+{_UNTIL_END}"
    rf"\b(?:som|der)\s+(?:også\s+)?(?:håndterer|bruger|anvender|forarbejder){_UNTIL_END}"
    rf"|may\s+contain{_UNTIL_END}|traces?\s+of{_UNTIL_END}"
)
# The warning is about gluten (not only nuts or milk).
_TRACE_GRAIN = re.compile(
    r"gluten|hvede|rug|byg|havre|spelt|kamut|korn|cereal|wheat|barley|rye|oat"
)


def _strip_trace(text: str) -> tuple[str, bool]:
    """The text without trace warnings, and whether a warning about gluten was there."""
    found = False

    def cut(m: re.Match[str]) -> str:
        nonlocal found
        found = found or bool(_TRACE_GRAIN.search(m[0]))
        return " "

    return _TRACE.sub(cut, text), found


# BilkaToGo writes "Letmælk 1,5% fedt" and "Hakket grisekød 8-12% fedt": a fact, not a food.
_FAT = re.compile(r"[\d.,-]+\s*%\s*fedt\b")


# Things that are not food: we never ask to have their label checked for gluten. Gluten that the
# product's own name or list states is still told. When in doubt whether it is food, we ask.
_NOT_FOOD_NAME = re.compile(
    r"bleer\b|\bble\b|blepose|blebukser|\blibero\b|vådservietter|vaskeklude|karklude|ammeindlæg|"
    r"tamponer|trusseindlæg|shampoo|hårbalsam|deodorant|bodylotion|body lotion|shower ?gel|"
    r"badeskum|håndsæbe|flydende sæbe|håndcreme|zinksalve|solcreme|barberskum|barberskraber|"
    r"tandpasta|tandbørste|tandtråd|mundskyl|toiletpapir|køkkenrulle|vaskemiddel|vaskepulver|"
    r"skyllemiddel|opvaskemiddel|opvasketabs|opvaskebørste|rengøringsmiddel|universalrengøring|"
    r"affaldsposer|kaffefilt|drikkedunk|drikkeflaske|sutteflaske|flaskesut|hundeskål|hundekiks|"
    r"kattegodbid|cigaret|tobak|skrabelod|multivitamin|vitaminpiller|håndsprit|voltaren|"
    r"^sut\b|suttekæde|vaskeserviet|bomuldspads|vatpinde|tefilt|børnesikring|"
    r"vitamin.*(?:tabletter|tabl\b|kapsler)|(?:tabletter|kapsler).*vitamin"
)
# Shelves with nothing to eat on them.
_NOT_FOOD_SHELF = re.compile(
    r"^\s*(?:husholdning|kæledyr|dyremad|blomst)|>[^>]*legetøj|"
    r"\b(?:bleer|rengøring|toiletpapir|hårpleje|tandpleje|hudpleje|babypleje|babyservice|"
    r"børnesikring)\b"
)
# Shelves of vitamins and supplements, where food is sold as health too. nemlig calls it "Pleje".
_SUPPLEMENT_SHELF = re.compile(r"^\s*(?:pleje|helse)|helse|\b(?:vitaminer|kosttilskud)\b")
_CARE_SHELF = re.compile(r"^\s*personlig")  # make-up, soap and the like
_FOOD_THERE = re.compile(
    r"pulver|mel\b|bær\b|frø|skaller|pollen|eddike|bar\b|\bgel\b|topping|whey|protein(?:drik|shake)|"
    r"vaf|shot\b|natulax|smoothie|\bzero\b|elektro|\bhusk\b|spirulina|chlorella|moringa|matcha|"
    r"tigernødder|collagen|creatine|pastil|tyggegummi|bolsje|lakrids|drik|shake|müsli|knækbrød|"
    r"kiks|chokolade"
)
_BARLEY = re.compile(r"ølgær|brewer|\bbyg\b|bygg?malt|maltekstrakt")
# Two shelves hold food and drink beside other things. There only these names count as not food.
_KIOSK_SHELF = re.compile(r"^\s*kiosk")
_KIOSK_THING = re.compile(  # tobacco, magazines, scratch cards and medicine
    r"^(?:(?:blå|grå|grøn|gul|rød|orange) )?(?:kings?\b|king's|la\b|pall mall|skjold|winston|camel|"
    r"prince|marlboro|escort|cecil|bugler|viking|l&m\b|bali shag|home roll)|"
    r"^(?:terea|vuse|velo no|lyft no|epok no|scroll|orlik|manitou|smoking|bellman|special dublin|"
    r"extra gas|piberens|rolle red)|cerutter|"
    r"blade?t\b|journalen|^hjemmet|^se (?:og|&) hør|^her (?:og|&) nu|^alt for damerne|^anders and|"
    r"^søndag|^ude (?:og|&) hjemme|tv.dage|kryds og|^hendes verden|skrab$|"
    r"tabletter|næsespray|^(?:panodil|pamol|ipren|imodium|ibumetin|kodimagnyl|balancid|benadryl|"
    r"nicorette|klorhexidin|magnesia|treo|strepsils)\b"
)
_CHILD_SHELF = re.compile(r"baby|børn|legetøj")
_CHILD_THING = re.compile(  # toys, dummies, tableware, nappies and care
    r"^(?:nat )?sut(?:ter)? \d|legetøj|ansigtsmaling|bestiksæt|bordtennisbold|børnesaks|gadekridt|"
    r"tusser\b|voksfarver|blyanter|vandfarve|puslespil|malebog|modellervoks|lufttørrende ler|"
    r"^sorteper|^spillekort|^yatzy|^uno kortspil|^fiskespil|^vendespil|^vandspil|tegnesæt|perlesæt|"
    r"forklædesæt|hoppebold|klæbehænder|pruttepude|sjippetov|^gå-fjeder|^stickers|støbeform|"
    r"hårkridt|glow (?:pynt|dancing)|skeer\b|starter cup|sengelagen|drynites|huggies swimmers|"
    r"\bpants\b|^sov trygt|badeolie|badesæbe|\blotion\b|\bsalve\b|zinkcreme|^bad \(baby\)|"
    r"^all-over vask|balsamspray|skifteunderlag|vatrondeller"
)
NOT_FOOD = "Ikke en madvare eller et vitamintilskud, så vi beder ikke om et glutentjek."


def _not_food(name: str, shelf: str, declaration: str) -> bool:
    name, shelf = name.lower(), shelf.lower()
    if _NOT_FOOD_NAME.search(name) or _NOT_FOOD_SHELF.search(shelf):
        return True
    if _KIOSK_SHELF.search(shelf):
        return "%" not in name and bool(_KIOSK_THING.search(name))  # "%": spirits
    if _CHILD_SHELF.search(shelf) and _CHILD_THING.search(name):
        return True
    if _BARLEY.search(f"{name} {declaration.lower()}"):
        return False
    if _SUPPLEMENT_SHELF.search(shelf):
        return not _FOOD_THERE.search(name)
    return bool(_CARE_SHELF.search(shelf))


def _no_check_of_non_food(
    verdict: GlutenVerdict, name: str, shelf: str, declaration: str = ""
) -> GlutenVerdict:
    if verdict.status == GlutenStatus.UNCERTAIN and _not_food(name, shelf, declaration):
        return GlutenVerdict(status=GlutenStatus.SAFE, reason=NOT_FOOD)
    return verdict


def classify(name: str, category: str | None = None, details: str | None = None) -> GlutenVerdict:
    """The gluten status of a product or ingredient.

    ``details`` is the store's size text. nemlig puts facts there that are not in the name,
    e.g. "300 g / glutenfri / frost" or "320 g / m. nudler".
    """
    lowered, trace_in_name = _strip_trace(_FAT.sub(" ", name.lower()))
    details, trace_in_details = _strip_trace((details or "").lower())
    trace = trace_in_name or trace_in_details
    if _GLUTEN_FREE.search(lowered) or _GLUTEN_FREE.search(details):
        return GlutenVerdict(status=GlutenStatus.SAFE, reason="Mærket glutenfri.", trace=trace)
    verdict = _classify(lowered, category, details)
    if trace and verdict.status != GlutenStatus.CONTAINS:
        note = "Kan indeholde spor af gluten: det er i orden ifølge Sundhedsstyrelsen."
        reason = note if verdict.status == GlutenStatus.SAFE else f"{verdict.reason} {note}"
        return GlutenVerdict(status=verdict.status, reason=reason, trace=True)
    return _no_check_of_non_food(verdict, name, category or "")


def labelled_gluten_free(product: dict[str, Any]) -> bool:
    """The store's own mark: "Glutenfri" at nemlig and BilkaToGo, "Gluten fri" at REMA 1000."""
    labels = product.get("labels")
    return isinstance(labels, list) and any(
        isinstance(x, str) and re.fullmatch(r"gluten\s*-?\s*fri(?:t|e)?", x.strip().lower())
        for x in labels
    )


# Short ingredient lists may also use these words: "Formalet kaffe 100% Arabica".
_DECLARED_WORDS = re.compile(
    r"\b(?:formalet|formalede|ristede?|hele|ren|rent|tørrede?|uraffineret|ubehandlet|filtreret|"
    r"(?:arabica|robusta)?-?kaffe(?:bønner)?|arabica|robusta|havsalt|vand|"
    r"(?:majs|kartoffel|tapioka)stivelse|kartoffelmel|\w*løgspulver)\b"
)


def _plain_list(text: str) -> bool:
    rest = " ".join(_DECLARED_WORDS.sub(" ", text).split())
    return not re.search(r"[^\W\d_]", re.sub(r"\b(?:og|af|i)\b", " ", rest)) or (
        _only_plain_food(rest) and not _PROCESSED.search(rest)
    )


# Flour, groats, flakes and oats: milled next to wheat, so the ingredient list is not enough.
# Starch is washed out of the corn or potato.
# Only grain and the like: caramel, "Gammel Ingstrup", chili flakes and flaked salt are not milled.
_NOT_MILLED = re.compile(
    r"\w*[kc]aramel\b|krymmel|\bactimel\b|\b(?:gam|ham)mel\b|(?:chili|chilipeber|kokos|salt|frugt|mandel|hasselnødde|gær)\s?flager|(?:mandel|kokos)mel\b|\(i flager\)|\bsalt i flager|havsalt i flager"
)
_MUST_BE_LABELLED = re.compile(
    r"(?<!kartoffel)mel(?:$|[\s\-,])|havre|gryn|flager|hirse|boghvede|quinoamel|bagemix|majsrasp|"
    r"(?:bage|mel|brød|pandekage)blanding"
)


_READ_BY_THE_CHECK = ("name", "category", "aisle", "size", "brand", "declaration")

# Another source (Open Food Facts, 2026-12-30) lists wheat or barley in these, while the store's
# own list names none. It may be an old recipe there; until the package is read, we ask.
# By the store's number and name, so a number given to another product does not follow along.
_DISPUTED = {
    ("123539", "lys jævner"),  # BilkaToGo
    ("410148", "pålægsmix"),  # REMA 1000
    ("42102", "kart.dippers m/peber"),  # REMA 1000
}


def classify_product(product: dict[str, Any]) -> GlutenVerdict:
    """The gluten status of a product from a store's answer, with its ingredient list
    (``declaration``) when we have it.

    The answer is remembered for exactly these texts, so another list of ingredients is always
    another check. Whether a list is too old is decided before (``catalogue.FRESH``)."""
    texts = tuple(product.get(k) for k in _READ_BY_THE_CHECK)
    if not all(t is None or isinstance(t, str) for t in texts):
        verdict = _classify_product(product)
    else:
        verdict = _remembered(texts, labelled_gluten_free(product)).model_copy()
    which = (str(product.get("id")), str(product.get("name")).strip().lower())
    if which in _DISPUTED and verdict.status == GlutenStatus.SAFE:
        return verdict.model_copy(
            update={
                "status": GlutenStatus.UNCERTAIN,
                "reason": "En anden kilde nævner hvede eller byg i varen: tjek pakken.",
            }
        )
    shelf = str(product.get("category") or product.get("aisle") or "")
    declaration = str(product.get("declaration") or "")
    return _no_check_of_non_food(verdict, str(product.get("name") or ""), shelf, declaration)


@lru_cache(maxsize=12_000)
def _remembered(texts: tuple[str | None, ...], labelled: bool) -> GlutenVerdict:
    product: dict[str, Any] = dict(zip(_READ_BY_THE_CHECK, texts, strict=True))
    return _classify_product({**product, "labels": ["Glutenfri"] if labelled else []})


def _classify_product(product: dict[str, Any]) -> GlutenVerdict:
    verdict = _from_the_name(product)
    name = (product.get("name") or "").lower()
    labelled = labelled_gluten_free(product) or bool(
        _GLUTEN_FREE.search(f"{name} {(product.get('size') or '').lower()}")
    )
    if labelled and verdict.status != GlutenStatus.SAFE:
        verdict = GlutenVerdict(
            status=GlutenStatus.SAFE, reason="Mærket glutenfri.", trace=verdict.trace
        )
    found = read(product.get("declaration"), _plain_list, labelled)
    trace = verdict.trace or found.trace

    def because(status: GlutenStatus, reason: str) -> GlutenVerdict:
        names = found.word if found.finding == Finding.GLUTEN else None
        return GlutenVerdict(
            status=status, reason=reason, trace=trace, declared=True, names=names
        )  # fmt: skip

    if found.finding == Finding.GLUTEN:
        if labelled:
            return because(
                GlutenStatus.UNCERTAIN,
                f"Mærket glutenfri, men butikkens varedeklaration nævner {found.word}: "
                "tjek etiketten.",
            )
        return because(
            GlutenStatus.CONTAINS, f"Indeholder {found.word} ifølge butikkens varedeklaration."
        )
    if (
        verdict.status == GlutenStatus.CONTAINS
        and verdict.reason != BEER
        and verdict.reason.removeprefix("Indeholder ").removesuffix(".") not in _GRAIN_ITSELF
        and found.finding == Finding.CLEAN
        and not labelled
    ):
        return because(*_list_against_name(product, trace))
    if verdict.status == GlutenStatus.CONTAINS or labelled:
        return verdict.model_copy(update={"trace": trace})
    if found.finding == Finding.UNSURE:
        return because(
            GlutenStatus.UNCERTAIN,
            f'Butikkens varedeklaration nævner "{found.word}": tjek etiketten for gluten.',
        )
    milled = _NOT_MILLED.sub(" ", name)
    if found.finding != Finding.CLEAN:
        if verdict.status == GlutenStatus.UNCERTAIN and wine_with_sulfites(
            product.get("declaration") or "", name, str(product.get("category") or "").lower()
        ):
            return because(GlutenStatus.SAFE, "Vin: butikken nævner kun sulfitter.")
        if verdict.status == GlutenStatus.SAFE and needs_the_list(product):
            return GlutenVerdict(
                status=GlutenStatus.UNCERTAIN, trace=trace,
                reason="Varedeklarationen er ikke læst, og varen kan være paneret: tjek etiketten.",
            )  # fmt: skip
        return verdict
    if verdict.status == GlutenStatus.UNCERTAIN and _MUST_BE_LABELLED.search(milled):
        return because(
            GlutenStatus.UNCERTAIN,
            "Mel, gryn og flager skal være mærket glutenfri: de males ofte sammen med hvede.",
        )
    if "flødebolle" in name:
        return because(
            GlutenStatus.UNCERTAIN,
            "Flødeboller har ofte en bund med hvede, og butikkens liste nævner ingen bund: "
            "tjek etiketten.",
        )
    if verdict.status == GlutenStatus.SAFE and not trace:
        return verdict
    if verdict.status == GlutenStatus.UNCERTAIN and says_too_little(
        product.get("declaration"),
        " ".join(str(product.get(k) or "").lower() for k in ("name", "size", "brand")),
    ):
        return because(
            GlutenStatus.UNCERTAIN,
            "Butikkens varedeklaration er for kort til at sige alt: tjek etiketten for gluten.",
        )
    note = " Kan indeholde spor: det er i orden ifølge Sundhedsstyrelsen." if trace else ""
    return because(GlutenStatus.SAFE, f"Ingen gluten ifølge butikkens varedeklaration.{note}")


# In the list of a cake or a "flødebolle" this is what it stands on, mostly baked with wheat.
_BAKED_PART = re.compile(
    r"\bbunden?\b|\w*bunde?\b|krumme|crumble|sprøde? (?:stykker|kugler|perler|lag)|\bdej\w*|\w+dej\b|bagt"
)


def _list_against_name(product: dict[str, Any], trace: bool) -> tuple[GlutenStatus, str]:
    """The name has a word for a food with gluten, but the whole ingredient list has none. Sauce
    for pasta is then fine. A pizza, bread or biscuit is still asked about: the list may be
    for only a part of it, and such food must be labelled."""
    name = _NOT_MILLED.sub(" ", str(product.get("name") or "").lower())
    rest = {k: _ONLY_NAMED_SO.sub(" ", str(product.get(k) or "").lower()) for k in ("name", "size")}
    if (
        _contains(_normalise(f"{rest['name']} / {rest['size']}"))
        or "flødebolle" in name  # the list often leaves out the base, which is a wafer
        or _MUST_BE_LABELLED.search(name)
        or _BAKED_PART.search(str(product.get("declaration") or "").lower())
        or says_too_little(
            product.get("declaration"),
            " ".join(str(product.get(k) or "").lower() for k in ("name", "size", "brand")),
        )
    ):
        return (
            GlutenStatus.UNCERTAIN,
            "Varedeklarationen nævner ikke gluten, men den slags har ofte hvede: tjek etiketten.",
        )
    note = " Kan indeholde spor: det er i orden ifølge Sundhedsstyrelsen." if trace else ""
    return GlutenStatus.SAFE, f"Ingen gluten ifølge butikkens varedeklaration.{note}"


def needs_the_list(product: dict[str, Any]) -> bool:
    """Whether plain fish or meat can be breaded without the name telling, and no text says what
    it is. A text that only describes it ("Rødspættefileter med skind") is enough: it would have
    named the wheat."""
    if str(product.get("declaration") or "").strip():
        return False
    name, shelf = (str(product.get(k) or "").lower() for k in ("name", "category"))
    if "frost" in f"{shelf} {str(product.get('size') or '').lower()}":
        return bool(_MEAT.search(name) or _FISH_PIECES.search(name))
    if "tofu" in name:  # often fried or seasoned with soy sauce, on any shelf
        return True
    return not shelf and bool(_FISH_PIECES.search(name) or _TOLD_BY_SHELF.search(name))


_FRESH_MIX = re.compile(
    r"\b(chili|tomat(?:er)?|peberfrugt(?:er)?)\s+(?:snack)?mix\b", re.IGNORECASE
)


def _from_the_name(product: dict[str, Any]) -> GlutenVerdict:
    """The verdict without the ingredient list.

    The brand text can only make it stricter: REMA 1000 writes what is added there, such as
    "REMA 1000 M/KRYDDERI" on a product named just "HAKKEDE TOMATER"."""
    name, category = product.get("name") or "", product.get("category") or ""
    if "grønt" in category.lower().split(">")[0]:  # "Chili mix" there is fresh chilies
        name = _FRESH_MIX.sub(r"\1", name)
    # What handle-mcp was asked for; nemlig says no more. "" is a search, where nothing is known.
    shelf = category or str(product.get("aisle") or "")
    if re.search(r"frugt og grønt|drikkevarer", shelf):
        category = category or shelf
    size, maker = product.get("size") or "", product.get("brand") or ""
    verdict = classify(name, category, size)
    if verdict.reason == BEER and drink_words.FREE_BEER.search(maker.lower()):
        return _beer(maker.lower())
    if verdict.status == GlutenStatus.UNCERTAIN or verdict.reason == DRINK:
        # REMA 1000 writes what kind it is in the brand text: "ROYAL 4,6%", "IPA 6 PK."
        drink = drink_words.kind(name, f"{size} {maker}", shelf)
        free = _GLUTEN_FREE.search(maker.lower())
        if drink == "beer" and not free:
            return _beer(f"{name} {size} {maker}".lower())
        if drink in _GRAIN_FREE and verdict.status == GlutenStatus.UNCERTAIN:
            if not _contains(_normalise(maker.lower())):
                verdict = GlutenVerdict(status=GlutenStatus.SAFE, reason=DRINK, trace=verdict.trace)
        elif drink is None and verdict.reason == DRINK:
            verdict = GlutenVerdict(
                status=GlutenStatus.UNCERTAIN, trace=verdict.trace,
                reason="Ukendt vare: tjek etiketten før den bruges.",
            )  # fmt: skip
    labelled = _GLUTEN_FREE.search(f"{product.get('name')} {product.get('size')}".lower())
    name = re.sub(r"\bsaltet\b", " ", (product.get("name") or "").lower())
    brand = (product.get("brand") or "").lower()
    if (
        verdict.status == GlutenStatus.SAFE
        and not labelled
        and verdict.reason != DRINK
        and (
            _WITH.search(brand)
            or not _fresh_produce(name, "", category.lower())
            and _something_added(name, brand)
        )
    ):
        return GlutenVerdict(
            status=GlutenStatus.UNCERTAIN,
            reason="Forarbejdet vare: tjek etiketten for gluten.",
            trace=verdict.trace,
        )
    return verdict


def gluten_word(text: str) -> str | None:
    """The gluten food a free text mentions ("server med brød" -> "brød"), or None."""
    return _contains(_normalise(_GLUTEN_FREE.sub(" ", text.lower())))


def without_safe_words(text: str) -> str:
    """The text without words that only look like gluten ("kartoffelmel", "risnudler")."""
    return _normalise(text)


def _contains(text: str) -> str | None:
    return next((why for pattern, why in _CONTAINS if pattern.search(text)), None)


def _beer(text: str) -> GlutenVerdict:
    if drink_words.FREE_BEER.search(text):
        return GlutenVerdict(
            status=GlutenStatus.UNCERTAIN,
            reason="Brygges glutenfri, men butikken skriver det ikke: tjek etiketten.",
        )
    return GlutenVerdict(status=GlutenStatus.CONTAINS, reason=BEER)


def _classify(lowered: str, category: str | None, details: str) -> GlutenVerdict:
    lowered = lowered.replace("tandpasta", "tandcreme")  # no pasta in it
    text, extra = _normalise(lowered), _normalise(details)
    for part in (text, extra):
        for pattern, why in _CONTAINS:
            if pattern.search(part):
                return GlutenVerdict(status=GlutenStatus.CONTAINS, reason=f"Indeholder {why}.")
    cat = (category or "").lower()
    drink = drink_words.kind(lowered, details, cat)
    if drink == "beer":
        return _beer(f"{lowered} {details}")
    if drink in _GRAIN_FREE:
        return GlutenVerdict(status=GlutenStatus.SAFE, reason=DRINK)
    if _fresh_produce(lowered, details, cat):
        return GlutenVerdict(status=GlutenStatus.SAFE, reason=PLAIN)
    if cat and _MEAT.search(text) and not re.search(r"kød|fisk|frost|slagter", cat):
        return GlutenVerdict(
            status=GlutenStatus.UNCERTAIN,
            reason="Pålæg, færdigret eller dåse: tjek etiketten for gluten.",
        )
    if _THICKENED.search(lowered):
        return GlutenVerdict(status=GlutenStatus.UNCERTAIN, reason=CREAM)
    if any(_PROCESSED.search(t) or _WITH.search(t) for t in (text, extra)):
        return GlutenVerdict(
            status=GlutenStatus.UNCERTAIN,
            reason="Forarbejdet vare: tjek etiketten for gluten.",
        )
    if _only_plain_food(" ".join(lowered.split())):
        if _something_added(re.sub(r"\bsaltet\b", " ", lowered), details):
            return GlutenVerdict(
                status=GlutenStatus.UNCERTAIN,
                reason="Tilsat smag eller blandet: tjek etiketten for gluten.",
            )
        if _made(" ".join(lowered.split()), cat) or _IN_SAUCE.search(extra):
            return GlutenVerdict(
                status=GlutenStatus.UNCERTAIN,
                reason="Kan være en færdig vare: tjek etiketten for gluten.",
            )
        return GlutenVerdict(status=GlutenStatus.SAFE, reason=PLAIN)
    return GlutenVerdict(
        status=GlutenStatus.UNCERTAIN, reason="Ukendt vare: tjek etiketten før den bruges."
    )


def product_key(store: str, product_id: str) -> str:
    """The key a product is approved or blocked under: ``store:id``."""
    return f"{store}:{product_id}"


class Approval(NamedTuple):
    """The household's own check of a label: the grain they knew about, whether they said
    gluten-free in spite of it, and a mark of the ingredient list they saw."""

    known: str | None = None
    despite: bool = False
    seen: str | None = None


def list_mark(declaration: str | None) -> str | None:
    """The same for the same ingredients, whatever the case, spaces and punctuation."""
    words = re.findall(r"[^\W\d_]+", (declaration or "").lower())
    return hashlib.sha256(" ".join(words).encode()).hexdigest()[:16] if words else None


def _list_changed(approval: Approval, mark: str | None) -> bool:
    return bool(approval.seen and mark and mark != approval.seen)


def approval_holds(
    status: GlutenStatus | None, names: str | None, approval: Approval, mark: str | None = None
) -> bool:
    """An approval does not outlive other ingredients than those they saw, nor gluten in the list.
    With gluten in it, it only holds for the grain they knew about, and for a product that is not
    sold as gluten-free only when they said so in spite of it."""
    if _list_changed(approval, mark):
        return False
    return names is None or (
        names == approval.known and (status == GlutenStatus.UNCERTAIN or approval.despite)
    )


def rate_product(
    store: str, product: dict[str, Any], approvals: dict[str, Approval]
) -> GlutenVerdict:
    """``classify_product``, and the household's own check of the label (``Profile.approvals``).
    Traces never undo an approval, and neither does a look-up that failed."""
    verdict = classify_product(product)
    key = product_key(store, str(product.get("id")))
    if key not in approvals:
        return verdict
    mark = list_mark(product.get("declaration"))
    if approval_holds(verdict.status, verdict.names, approvals[key], mark):
        return GlutenVerdict(
            status=GlutenStatus.SAFE, reason="Godkendt af jer efter tjek af etiket."
        )
    if verdict.status == GlutenStatus.SAFE:
        return verdict  # the new list is fine by itself
    if _list_changed(approvals[key], mark):
        reason = f"Ingredienserne er ændret, siden I godkendte varen. {verdict.reason}"
        return verdict.model_copy(update={"withdrawn": True, "reason": reason})
    again = " Tjek etiketten igen." if verdict.status == GlutenStatus.UNCERTAIN else ""
    reason = f"I har godkendt varen, men butikkens varedeklaration nævner {verdict.names}.{again}"
    return verdict.model_copy(update={"withdrawn": True, "reason": reason})


def is_plain_food(product: dict[str, Any]) -> bool:
    """One plain food with nothing added, judged by its name: carrots, chicken breast, rice."""
    if labelled_gluten_free(product):
        product = {**product, "labels": []}
    return _from_the_name(product).reason == PLAIN


def plain_list(text: str) -> bool:
    """Only plain foods, with nothing that is made: "broccoli, spidskål, gulerod"."""
    return _plain_list(text)


def whole_list(declaration: object) -> bool:
    """Whether a store's text reads as a whole ingredient list."""
    return is_whole(declaration, _plain_list)


def list_finding(text: str, labelled: bool) -> Finding:
    """What an ingredient list says, without the product."""
    return read(text, _plain_list, labelled).finding
