"""Gluten check for products and ingredients.

Celiac disease means no gluten at all, so the rules are cautious:

* ``contains``  the name holds a gluten grain or a food that is normally made from one
  (hvede, rug, byg, spelt, havre, pasta, brød, rasp, sojasauce, øl ...).
* ``safe``      the name says it is gluten-free ("glutenfri"), or it is a plain food that is
  gluten-free by nature (fresh vegetables, plain meat and fish, eggs, milk, rice, potatoes ...)
  and the name has no sign of processing (marineret, paneret, sauce, pølse ...).
* ``uncertain`` everything else. We only see the store's product name and category, not the
  label, so a processed product is never called safe on a guess. The household checks the
  label once and approves the product (see ``Profile.approved_products``); after that it
  counts as safe.

Oats count as ``contains`` unless they are sold as gluten-free, as the Danish celiac
association advises.
"""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel


class GlutenStatus(StrEnum):
    SAFE = "safe"
    UNCERTAIN = "uncertain"
    CONTAINS = "contains"


class GlutenVerdict(BaseModel):
    status: GlutenStatus
    reason: str


# "Glutenfri" on the label: under 20 mg/kg by EU law.
_GLUTEN_FREE = re.compile(r"gluten\s*-?\s*fri|uden gluten|fri for gluten|glutenfree|gluten free")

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
    "tamari",
    "risengrød",
    "polenta",
    "hirseflager",
    "quinoaflager",
    "rugeæg",  # not rye
    "byggeri",
]

# Words that mean gluten. Short words only match at the start of a word or compound part.
_CONTAINS_PATTERNS: list[tuple[str, str]] = [
    (r"hvede", "hvede"),
    (r"(?:^|[\s\-])rug|rugbrød|rugmel|rugkerner|fuldkornsrug", "rug"),
    (r"(?:^|[\s\-])byg|bygmel|byggryn|perlebyg|bygmalt", "byg"),
    (r"spelt", "spelt"),
    (r"emmer|enkorn|kamut|khorasan|durum|semulje", "hvedesort"),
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
    (r"nudler|ramen|udon", "nudler"),
    (r"brød|bolle|baguette|ciabatta|flute|toast|pita|naan|wrap|tortilla|burgerbolle", "brød"),
    (r"rasp|panko|paneret|paneer?ing", "rasp/panering"),
    (r"(?:^|[\s\-])mel(?:$|[\s\-,])|hvedemel|fuldkornsmel|grahamsmel", "mel"),
    (r"kiks|knækbrød|kage|kringle|wienerbrød|croissant|vaffel|pandekage|pizza|tærte", "bagværk"),
    (r"malt|(?:^|[\s\-])øl(?:$|[\s\-,])|ølbrød", "malt/øl"),
    (r"soja\s*sauce|sojasovs|ketjap|teriyaki|hoisin|østerssauce|østerssovs", "sojasauce"),
    (r"cornflakes|cheerios|krymmel", "morgenmad med malt/hvede"),
    (r"gluten(?!\s*-?\s*fri)", "gluten"),
]
_CONTAINS = [(re.compile(p), why) for p, why in _CONTAINS_PATTERNS]

# Signs of processing: a product with one of these is never safe on a guess.
_PROCESSED = re.compile(
    r"marine|krydre|paner|sauce|sovs|dressing|pølse|frikadelle|færdig|pålæg|rullepølse|"
    r"leverpostej|postej|bouillon|fond|mix|blanding|krydderiblanding|kebab|gyros|nuggets|"
    r"burger|bøf med|fyld|gratin|lasagne|suppe|dip|pesto|chips|snack|slik|chokolade|(?:^|\s)is(?:$|\s)|"
    r"yoghurt med|skyr med|müsli|granola|smagt|smag|aroma|medister|bacon|skinke i tern|"
    r"forårsrulle|dumpling|tærte|fiskefrikadelle|fiskefilet i|fiskepinde|panerede"
)

# Plain foods that are gluten-free by nature (when not processed).
_NATURALLY_GLUTEN_FREE = re.compile(
    r"kartof|søde kartof|ris\b|ris |basmati|jasmin|risotto|quinoa|hirse|boghvede|amarant|majs|"
    r"gulerod|gulerød|løg|hvidløg|porre|selleri|pastinak|rødbede|kål|broccoli|blomkål|spinat|"
    r"salat|agurk|tomat|peberfrugt|squash|aubergine|ærter|bønner|linser|kikært|edamame|"
    r"champignon|svampe|avocado|ingefær|chili|citron|lime|æble|pære|banan|appelsin|klementin|"
    r"mandarin|bær|jordbær|blåbær|hindbær|vindrue|melon|kiwi|ananas|mango|blomme|nektarin|"
    r"fersken|krydderurt|persille|dild|basilikum|koriander|purløg|timian|rosmarin|"
    r"kylling|kalkun|and |andebryst|okse|kalv|svin|gris|lam|hakket|fars|mørbrad|filet|bryst|"
    r"lår|kotelet|steg|tykkam|culotte|entrecote|"
    r"laks|torsk|sej|rødspætte|kuller|makrel|sild|tun|rejer|muslinger|ørred|pangasius|"
    r"æg\b|æg |mælk|letmælk|minimælk|sødmælk|kærnemælk|fløde|creme fraiche|smør|"
    r"yoghurt naturel|skyr naturel|ylette naturel|hytteost|ost|mozzarella|feta|parmesan|"
    r"olivenolie|rapsolie|solsikkeolie|olie|eddike|salt|peber|sukker|honning|"
    r"nødder|mandler|cashew|valnød|hasselnød|peanut|jordnød|græskarkerner|solsikkekerner|"
    r"hørfrø|chiafrø|sesam|kokosmælk|tomatpuré|hakkede tomater|flåede tomater|passata|"
    r"rosiner|dadler|abrikos|tofu|hummus|tahin"
)


def _normalise(text: str) -> str:
    text = text.lower()
    for compound in _SAFE_COMPOUNDS:
        text = text.replace(compound, " ")
    return " ".join(text.split())


def classify(name: str, category: str | None = None) -> GlutenVerdict:
    """The gluten status of a product or ingredient from its name (and store category)."""
    lowered = name.lower()
    if _GLUTEN_FREE.search(lowered):
        return GlutenVerdict(status=GlutenStatus.SAFE, reason="Mærket glutenfri.")
    text = _normalise(lowered)
    for pattern, why in _CONTAINS:
        if pattern.search(text):
            return GlutenVerdict(status=GlutenStatus.CONTAINS, reason=f"Indeholder {why}.")
    if _PROCESSED.search(text):
        return GlutenVerdict(
            status=GlutenStatus.UNCERTAIN,
            reason="Forarbejdet vare: tjek etiketten for gluten og 'kan indeholde spor'.",
        )
    cat = (category or "").lower()
    if _NATURALLY_GLUTEN_FREE.search(text) or "frugt" in cat or "grønt" in cat:
        return GlutenVerdict(status=GlutenStatus.SAFE, reason="Naturligt glutenfri råvare.")
    return GlutenVerdict(
        status=GlutenStatus.UNCERTAIN, reason="Ukendt vare: tjek etiketten før den bruges."
    )


def product_key(store: str, product_id: str) -> str:
    """The key a product is approved or blocked under: ``store:id``."""
    return f"{store}:{product_id}"
