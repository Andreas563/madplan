"""What goes well beside a dinner: parmesan for pasta, bread for soup, salsa for tacos.

Only a suggestion under the dish. Nothing is bought before the household taps it, and then it is an
everyday good that goes through the gluten check like any other. A ready meal may lack the rice or
the potatoes it is eaten with: ``needed`` reads that from its name and ingredient list.
"""

from __future__ import annotations

import re

from . import allergy
from .omit import found_in
from .ordinary import term
from .profile import Profile
from .recipes import Recipe

MOST = 4
RICE, POTATOES, PASTA = "ris", "kartofler", "glutenfri pasta"

# The first that fits decides, so the special dishes stand before the wide kinds.
_GOES_WITH: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = tuple(
    (re.compile(words), sides)
    for words, sides in (
        (r"nachos", ("mozzarella", "salsa", "guacamole", "creme fraiche 9%")),
        (r"taco|burrito|fajita|enchilada|quesadilla|chili (?:sin|con)|mexicansk",
         ("salsa", "guacamole", "creme fraiche 9%", "glutenfri tortillachips")),
        (r"suppe\b|gazpacho", ("glutenfrit brød", "creme fraiche 9%")),
        (r"pizza", ("hvidløgsdressing", "salatblanding", "parmesan")),
        (r"pasta|lasagne|spaghetti|bolognese|carbonara|gnocchi|risotto", ("parmesan", "salatblanding")),
        (r"fiskefrikadelle|fiskefilet|fish and chips", ("glutenfri remoulade", "citron")),
        (r"frikadelle|hakkebøf|medister", ("syltede agurker", "rødbeder")),
        (r"burger|grill|spareribs", ("coleslaw", "glutenfri barbecuesauce", "glutenfri remoulade")),
        (r"karry|curry|masala|korma|\bdal\b|indisk", ("mango chutney", "yoghurt naturel")),
        (r"græsk|falafel|kebab|shawarma|mellemøst", ("tzatziki", "hummus")),
        (r"wok|asiatisk|thai|kinesisk|vietnam|forårsrulle", ("sweet chilisauce", "cashewnødder")),
        (r"salat\b", ("dressing", "glutenfrit brød")),
        (r"gullasch|gryderet|ragout|bou?rguignon", ("glutenfrit brød", "creme fraiche 9%")),
        (r"ovnret kartofler|kartoffelbåde|fritter", ("aioli", "salatblanding")),
    )
)  # fmt: skip

_SOUP = re.compile(r"supper?\b|gazpacho")
_HAS_BASE = re.compile(
    r"\b(?:(?:jasmin|basmati|brune? |vilde? )?ris|parboiled ris|risnudler|\w*nudler|\w*pasta|penne|fusilli"
    r"|spaghetti|tagliatelle|lasagne\w*|gnocchi|kartof(?:fel|ler)|kartoffel(?:mos|både|tern|skiver)"
    r"|mos|quinoa|bulgur|couscous|risotto|paella|biksemad|pizza|tærte|omelet)\b"
)
_NEEDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"bolognese|kødsovs|carbonara"), PASTA),
    (re.compile(r"gullasch|bou?rgui?gnon|frikassé|bearnaise|mørbradgryde"), POTATOES),
    (
        re.compile(
            r"karry|curry|masala|korma|panang|butter chicken|tikka|teriyaki|sweet & sour|stroganoff"
            r"|chili (?:con|sin)|gryde|wok"
        ),
        RICE,
    ),
)


def is_soup(recipe: Recipe) -> bool:
    return recipe.dish == "suppe" or bool(_SOUP.search(recipe.name.lower()))


def needed(name: str, declaration: str | None) -> str | None:
    """The rice, pasta or potatoes a ready meal is eaten with, when there is none in the box."""
    if _SOUP.search(name.lower()) or _HAS_BASE.search(f"{name} {declaration or ''}".lower()):
        return None
    return next((side for words, side in _NEEDS if words.search(name.lower())), None)


def for_dish(recipe: Recipe, profile: Profile) -> list[str]:
    """What to suggest beside it, best first. Never what they avoid or what is in the dish."""
    if recipe.kind != "aftensmad" or recipe.dish == "smørrebrød":
        return []
    text = " ".join(
        filter(None, [recipe.name, recipe.kitchen, *recipe.tags, recipe.dish, recipe.base])
    ).lower()
    found = next((sides for words, sides in _GOES_WITH if words.search(text)), ())
    lacks = recipe.ready.needs if recipe.ready else None
    inside = " ".join(f"{i.name} {i.shop_name}" for i in recipe.ingredients).lower()
    unwanted = [*profile.omitted(), *profile.all_dislikes()]
    asked = [*profile.allergies(), *profile.avoids()]
    out = []
    for name in dict.fromkeys([*([lacks] if lacks else []), *found]):
        core = term(name).split()[0].lower()
        if core in inside or found_in(name, unwanted) or allergy.check({"name": name}, asked).has:
            continue
        out.append(term(name) if profile.ordinary else name)
    return out[:MOST]
