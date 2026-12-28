"""Which ingredients each step of a recipe uses, read from the words in the step.

Only for showing them under the step while cooking. What cannot be placed is shown by itself, so
no ingredient disappears."""

from __future__ import annotations

import re
from collections.abc import Sequence

from .recipes import Ingredient

# Endings of a Danish noun, longest first.
_ENDINGS = ("erne", "ene", "ens", "ets", "ne", "en", "et", "er", "es", "e", "n")
# Words in a name that say how, not what.
_HOW = {"glutenfri", "glutenfrie", "hakket", "hakkede", "frisk", "friske", "tørret", "røget",
        "brune", "rød", "røde", "grøn", "grønne", "hvid", "hvide", "sorte", "med", "uden", "til"}  # fmt: skip
# The cut says nothing: a step says "laksen", not "laksefileten".
_CUTS = ("filet", "fileter", "bryst", "brystfilet", "overlår", "lår", "strimler", "tern")
# The last part of a long name, as a step may call it: "risnudler" are "nudlerne".
_HEADS = ("kød", "nudler", "ris", "olie", "løg", "bønner", "linser", "tomater", "kål", "ost",
          "fløde", "mælk", "sauce", "tortillas", "brød", "kartofler", "peber", "pasta", "bouillon",
          "pølser", "svampe", "ærter", "eddike", "saft", "mel", "boller", "bund", "dej")  # fmt: skip
# Words for several at once, only for what no step names by itself.
_GROUPS = {
    "grønt": ("grøntsag", "grønt", "grønsag", "rodfrugt", "urter"),
    "fisk": ("fisk",),
    "fjerkræ": ("kød",),
    "rødt kød": ("kød",),
    "smag": ("krydr", "krydderi"),
}


def _stem(word: str) -> str:
    word = word.replace("rødder", "rod")
    for end in _ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[: -len(end)]
            break
    # "kartofl(er)" and "kartoffel", "tomat" and "tomatt".
    word = re.sub(r"(.)\1$", r"\1", word)
    return re.sub(r"([^aeiouyæøå])(\1?)el$", r"\1l", word)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zæøåé]+", text.lower())


def _keys(name: str) -> tuple[set[str], set[str]]:
    """(what names it, what may name it when nothing else is called that)."""
    words = [w for w in _words(re.sub(r"\(.*?\)", " ", name)) if len(w) > 1]
    what = [w for w in words if w not in _HOW] or words
    own = {_stem(w) for w in what}
    loose: set[str] = set()
    for w in what:
        for cut in _CUTS:
            if w.endswith(cut) and len(w) - len(cut) >= 3:
                part = w[: -len(cut)]
                own |= {_stem(part), _stem(part.removesuffix("e"))}
        loose |= {_stem(h) for h in _HEADS if w.endswith(h) and len(w) > len(h)}
    return own, loose - own


def by_step(steps: Sequence[str], ingredients: Sequence[Ingredient]) -> list[list[str]]:
    """The names of the ingredients in each step, in the recipe's order."""
    said = [{_stem(w) for w in _words(s)} for s in steps]
    keys = [_keys(i.name) for i in ingredients]
    # A one-word name claims its word: "løg" in a step is the onion, not also the red one.
    single = (own for (own, _), i in zip(keys, ingredients, strict=True) if " " not in i.name)
    claimed = set().union(*single)
    taken = [claimed & words for words in said]
    found: list[set[int]] = [set() for _ in steps]
    for n, words in enumerate(said):
        for k, (own, loose) in enumerate(keys):
            free = words - taken[n]
            # "limebåde", "gulerodsstave": the word starts with the ingredient.
            names = own | {w for w in _words(ingredients[k].name) if w not in _HOW}
            starts = any(w.startswith(o) for w in free for o in names if len(o) >= 4)
            if own & words or loose & free or starts:
                found[n].add(k)
    placed = set().union(*found) if found else set()
    for k, i in enumerate(ingredients):
        if k in placed:
            continue
        for n, step in enumerate(steps):
            if any(w.startswith(g) for w in _words(step) for g in _GROUPS.get(i.group, ())):
                found[n].add(k)
                break
    return [[ingredients[k].name for k in sorted(f)] for f in found]
