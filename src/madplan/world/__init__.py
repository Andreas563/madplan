"""Dishes from all over the world, for the recipes tab.

The dishes are text files, so they are cheap to read and easy to add to::

    === Europa                                     area, for the countries that follow
    == IT Italien | italiensk                      country code (gives the flag), name | cuisine
    Lasagne: Kødsovs og plader i lag | 75 r g ovnret/pasta
    500 hakket oksekød, 2 løg, oregano             amounts for 4, in the unit from varer.txt
    Brun kødet ... / Kog mælken ... / Bag ...      steps, with " / " between

After the "|": minutes, then ``f`` fish, ``p`` poultry, ``r`` red meat, ``b`` legumes, ``m`` eggs,
cheese and vegetables, ``d`` dessert or ``t`` side dish, then ``g`` when the dish normally has
gluten and ours does not, then the type of dish and what goes with it (the planner spreads them).
``@id`` puts one of the app's other recipes in that place. The best known dishes come first in
each country. That order is our own judgement and not measured.

``varer.txt`` names every ingredient a dish may use. An unknown one stops the app from starting,
so a typing mistake can never become something nobody has checked for gluten.

The id comes from the country and the name. Households save ids: do not rename a dish.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent
_PROTEIN = {
    "f": "fisk", "p": "fjerkræ", "r": "rødt kød", "b": "bælgfrugter", "m": "æg og mejeri",
    "d": "æg og mejeri", "t": "æg og mejeri",
}  # fmt: skip
_KEEPS = {"gryderet", "suppe", "ovnret", "pastaret", "risret"}
_SPICE = {"g": 5, "ml": 30, "stk": 1}  # when a line has no amount
_AMOUNT = re.compile(r"(\d+(?:\.\d+)?) (.+)")


@dataclass
class Country:
    code: str
    name: str
    cuisine: str
    area: str  # "Europa", "Asien" ...: how the recipes tab groups the countries
    ids: list[str] = field(default_factory=list)  # in order, the best known first


def _lines(name: str) -> list[str]:
    text = (FOLDER / name).read_text(encoding="utf-8")
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]


def _goods() -> dict[str, tuple[str, str, str | None, bool]]:
    """{name: (unit, food group, what to shop for, most households have it)}"""
    out: dict[str, tuple[str, str, str | None, bool]] = {}
    for line in _lines("varer.txt"):
        head, _, names = line.partition("]")
        group, unit = head.strip("[").rsplit(" ", 1)
        for item in names.split(","):
            item = item.strip()
            name, _, shop = item.rstrip("*").partition("=")
            if name in out:
                raise ValueError(f"varer.txt: {name} står der to gange")
            out[name] = (unit, group, shop or None, item.endswith("*"))
    return out


GOODS = _goods()


def slug(text: str) -> str:
    text = text.lower().replace("æ", "ae").replace("ø", "oe").replace("å", "aa").replace("ł", "l")
    text = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("ı", "i"))
    return re.sub(r"[^a-z0-9]+", "-", text.encode("ascii", "ignore").decode()).strip("-")


def _ingredient(text: str) -> tuple[Any, ...]:
    found = _AMOUNT.fullmatch(text)
    name = found[2] if found else text
    if name not in GOODS:
        raise ValueError(f"{name!r} står ikke i varer.txt")
    unit, group, shop, pantry = GOODS[name]
    amount = float(found[1]) if found else _SPICE[unit]
    if not found and not pantry:
        raise ValueError(f"{name!r} mangler en mængde")
    if shop and shop.startswith("glutenfri "):
        name = shop  # also said in the recipe, not only on the shopping list
    # Without an amount it is a matter of taste: a fixed 5 g would be far too much saffron or clove.
    to_taste = not found and unit == "g" and group == "smag"
    return name, amount, unit, group, shop, pantry, to_taste


def _dish(country: Country, head: str, ingredients: str, steps: str) -> dict[str, Any]:
    title, _, facts = head.partition(" | ")
    name, _, about = title.partition(": ")
    minutes, letter, *rest = facts.split()
    swapped = rest[:1] == ["g"]
    kind = rest[1:] if swapped else rest
    dish, _, base = (kind[0] if kind else "").partition("/")
    protein = _PROTEIN[letter]
    tags = [country.name.lower(), country.cuisine]
    if letter in "bm":
        tags.insert(0, "vegetar")
    elif letter in "fpr":
        tags.insert(0, protein)
    return {
        "id": f"{country.code.lower()}-{slug(name)}", "name": name, "about": about,
        "country": country.code, "cuisine": country.cuisine, "minutes": int(minutes),
        "kind": {"d": "dessert", "t": "tilbehør"}.get(letter, "aftensmad"),
        "protein": protein, "tags": tags, "dish": dish or None, "base": base or None,
        "leftovers_ok": dish in _KEEPS and letter != "f", "normally_gluten": swapped,
        "ingredients": [_ingredient(i.strip()) for i in ingredients.split(",")],
        "steps": [s.strip() for s in steps.split(" / ")],
    }  # fmt: skip


def _read() -> tuple[list[Country], list[dict[str, Any]]]:
    countries: list[Country] = []
    dishes: dict[str, dict[str, Any]] = {}
    for file in sorted(FOLDER.glob("[0-9]*.txt")):
        lines = iter(_lines(file.name))
        area = ""
        for line in lines:
            if line.startswith("=== "):
                area = line[4:]
            elif line.startswith("== "):
                if not area:
                    raise ValueError(f"{file.name}: {line}: landet mangler et område")
                place, _, cuisine = line[3:].partition(" | ")
                code, _, name = place.partition(" ")
                countries.append(Country(code, name, cuisine, area))
            elif line.startswith("@"):
                countries[-1].ids.append(line[1:])
            else:
                try:
                    dish = _dish(countries[-1], line, next(lines), next(lines))
                except (ValueError, KeyError, StopIteration) as exc:
                    raise ValueError(f"{file.name}: {line}: {exc}") from exc
                if dish["id"] in dishes:
                    raise ValueError(f"{file.name}: {dish['id']} står der to gange")
                dishes[dish["id"]] = dish
                countries[-1].ids.append(dish["id"])
    return countries, list(dishes.values())


COUNTRIES, WORLD_DATA = _read()
