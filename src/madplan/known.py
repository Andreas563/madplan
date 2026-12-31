"""Dinners that only come with a recipe from a known site.

``known.txt`` holds them, four lines and a note for each::

    Panang karry | 30 bv asiatisk gryderet/ris | https://madensverden.dk/...
    270 jasminris, 30 olie, 1 løg          amounts for 4, names from world/varer.txt
    Kog risen. / Steg løget ...            steps, with " / " between
    Vi har byttet ...                      optional: what we changed

After the "|": minutes, the protein letter from ``world`` (with ``v`` for vegan), cuisine, then
dish and what goes with it. Only facts come from the page: the steps are our own words. The id
comes from the name. Households save ids: do not rename a dish.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .variants import SOURCES
from .world import _KEEPS, _PROTEIN, _ingredient, slug

FILE = Path(__file__).parent / "known.txt"
_HOSTS = {host: name for name, host in SOURCES.values()}


def _dish(block: list[str]) -> dict[str, Any]:
    head, ingredients, steps, *note = block
    name, facts, url = (part.strip() for part in head.split("|"))
    minutes, letters, cuisine, kind = facts.split()
    dish, _, base = kind.partition("/")
    link = urlsplit(url)
    if link.scheme != "https" or link.netloc not in _HOSTS:
        raise ValueError(f"{url} er ikke en kendt kilde")
    letter, vegan = letters[0], letters[1:] == "v"
    tags = [cuisine, *(["vegetar"] if letter in "bm" else [_PROTEIN[letter]])]
    return {
        "id": f"k-{slug(name)}", "name": name, "minutes": int(minutes), "cuisine": cuisine,
        "protein": _PROTEIN[letter], "tags": [*tags, "vegansk"] if vegan else tags,
        "dish": dish, "base": base or None, "leftovers_ok": dish in _KEEPS,
        "ingredients": [_ingredient(i.strip()) for i in ingredients.split(",")],
        "steps": [s.strip() for s in steps.split(" / ")],
        "source": {"name": _HOSTS[link.netloc], "url": url, "changes": " ".join(note)},
    }  # fmt: skip


def _read(text: str) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for part in text.split("\n\n"):
        block = [ln.strip() for ln in part.splitlines() if ln.strip() and not ln.startswith("#")]
        if not block:
            continue
        try:
            dish = _dish(block)
        except (ValueError, KeyError) as exc:
            raise ValueError(f"known.txt: {block[0]}: {exc}") from exc
        if dish["id"] in out:
            raise ValueError(f"known.txt: {dish['id']} står der to gange")
        out[dish["id"]] = dish
    return list(out.values())


KNOWN_DATA = _read(FILE.read_text(encoding="utf-8"))
