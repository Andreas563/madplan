"""More recipes for the same dish, from the cooking sites the household can choose between.

A dish keeps its id and its name. A variant only changes what goes in it, how long it takes and
what to do, so "at most once a month", favourites and the lists by country work as before::

    @it-lasagne                                       the dish
    valdemarsro https://www.valdemarsro.dk/... | 180 r   source, the page, minutes, protein letter
    400 hakket oksekød, 2 løg                         amounts for 4, names from world/varer.txt
    Brun kødet ... / Kog ...                          steps, with " / " between
    Pladerne er glutenfri ...                         what we changed, shown in the app

Only facts come from the page: ingredients, amounts, times and temperatures. The steps are our own
words, there are no pictures, and the app links to the page. Open the page before a recipe is
added. Leave out sites that ask for permission first.

The names go through ``varer.txt`` like the other dishes, so nobody can add an ingredient that is
not checked for gluten. A variant with gluten stops the app from starting. The server never
fetches any of these pages.

The easy version of a dish (less to peel, cut and shape) is in ``nem.txt``, one per dish, keyed
"nem". It is our own and only used when the household ticks "Nem mad"::

    @fiskefrikadeller-kartofler
    25 f                                              minutes, protein letter
    600 færdige fiskefrikadeller, 300 snittet hvidkål
    Kog ... / Varm ...
    Købt færdigt eller skåret: ...

What it buys ready is listed in ``madplan/easy.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..world import _PROTEIN, _ingredient

FILE = Path(__file__).parent / "retter.txt"
OURS = "madplan"  # the app's own recipe
EASY_FILE = Path(__file__).parent / "nem.txt"
EASY = "nem"  # the key of the easy version
FIRST = "valdemarsro"  # what a household gets until it chooses something else

# {key: (name, the only host its links may go to)}, in the order they are tried.
SOURCES: dict[str, tuple[str, str]] = {
    "valdemarsro": ("Valdemarsro", "www.valdemarsro.dk"),
    "arla": ("Arla", "www.arla.dk"),
    "rema": ("REMA 1000", "madogdrikke.rema1000.dk"),
    "meny": ("MENY", "meny.dk"),
    "madensverden": ("Madens Verden", "madensverden.dk"),
    "mummum": ("Mummum", "mummum.dk"),
}


def source_of(key: str) -> str:
    """ "valdemarsro2" is a second recipe from the same source."""
    return key.rstrip("0123456789")


def _variant(head: str, ingredients: str, steps: str, changes: str) -> tuple[str, dict[str, Any]]:
    page, _, facts = head.partition(" | ")
    key, url = page.split()
    minutes, letter = facts.split()
    name, host = SOURCES[source_of(key)]
    link = urlsplit(url)
    if link.scheme != "https" or link.netloc != host:
        raise ValueError(f"{url} hører ikke til {name}")
    return key, {
        "minutes": int(minutes), "protein": _PROTEIN[letter],
        "ingredients": [_ingredient(i.strip()) for i in ingredients.split(",")],
        "steps": [s.strip() for s in steps.split(" / ")],
        "source": {"name": name, "url": url, "changes": changes},
    }  # fmt: skip


def _read(text: str) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    lines = iter([s for ln in text.splitlines() if (s := ln.strip()) and not s.startswith("#")])
    dish = ""
    for line in lines:
        if line.startswith("@"):
            dish = line[1:]
            if dish in out:
                raise ValueError(f"retter.txt: {dish} står der to gange")
            out[dish] = {}
            continue
        try:
            key, data = _variant(line, next(lines), next(lines), next(lines))
        except (ValueError, KeyError, StopIteration) as exc:
            raise ValueError(f"retter.txt: {dish}: {line}: {exc}") from exc
        if key in out[dish]:
            raise ValueError(f"retter.txt: {dish}: {key} står der to gange")
        out[dish][key] = data
    return out


def _read_easy(text: str) -> tuple[dict[str, dict[str, Any]], frozenset[str]]:
    """The easy versions, and the dishes that are already easy (the lines with "!")."""
    out: dict[str, dict[str, Any]] = {}
    already: set[str] = set()
    lines = iter([s for ln in text.splitlines() if (s := ln.strip()) and not s.startswith("#")])
    for line in lines:
        if line.startswith("!"):
            already.update(line[1:].split())
            continue
        dish = line.removeprefix("@")
        try:
            if not line.startswith("@") or dish in out:
                raise ValueError("forventede en ny ret")
            minutes, letter = next(lines).split()
            out[dish] = {
                "minutes": int(minutes), "protein": _PROTEIN[letter],
                "ingredients": [_ingredient(i.strip()) for i in next(lines).split(",")],
                "steps": [s.strip() for s in next(lines).split(" / ")],
                "source": None, "easy": next(lines),
            }  # fmt: skip
        except (ValueError, KeyError, StopIteration) as exc:
            raise ValueError(f"nem.txt: {dish}: {exc}") from exc
    return out, frozenset(already)


VARIANTS_DATA = _read(FILE.read_text(encoding="utf-8"))
EASY_DATA, ALREADY_EASY = _read_easy(EASY_FILE.read_text(encoding="utf-8"))
