"""Why products with an ingredient list still ask for the label, for one store.

    python scripts/gluten_why.py answers.json nemlig

``answers.json`` comes from ``gluten_diff.py answers``. Only facts about products are used.
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from madplan import gluten, ingredients, short_lists
from madplan.ingredients import Finding


def _unknown(text: str) -> list[str]:
    words = short_lists._WORDS.findall(short_lists._NUMBER.sub(" ", text))
    known = short_lists._FOOD | short_lists._OTHER
    return [w for w in dict.fromkeys(words) if w not in known and not gluten._plain_list(w)]


def why(text: str) -> tuple[str, list[str]]:
    lines = ingredients._lines(ingredients.split_warnings(text)[0])
    kept = "\n".join(lines)
    if not kept:
        return "empty", []
    if not ingredients._nothing_missing(kept):
        return "bracket", []
    if ingredients._CUT_OFF.search(kept):
        return "cut off", []
    if ingredients._only_additives(kept):
        return "additives only", []
    if short_lists._ALLERGEN_LINE.search(kept):
        return "allergen line", []
    items = max(len(ingredients._items(line)) for line in lines)
    unknown = _unknown(kept)
    return f"{min(items, 3)} items, {min(len(unknown), 3)} unknown words", unknown


def main(answers: Path, store: str) -> None:
    groups, words = defaultdict(list), Counter()
    for key, (status, name, reason, text) in json.loads(answers.read_text("utf-8")).items():
        if not key.startswith(f"{store}:") or status != "uncertain" or not text.strip():
            continue
        if ingredients.read(text, gluten._plain_list).finding != Finding.UNREADABLE:
            groups[f"read, but: {reason[:45]}"].append((name, text))
            continue
        group, unknown = why(text)
        groups[group].append((name, text))
        if len(unknown) <= 2:
            words.update(unknown)
    pick = random.Random(1)
    for group, found in sorted(groups.items(), key=lambda g: -len(g[1])):
        print(f"## {len(found)} {group}")
        for name, text in pick.sample(found, min(len(found), 8 if len(found) > 14 else 2)):
            print(f"  {name} | {' / '.join(text.splitlines())[:180]}")
    print("WORDS", " ".join(f"{word}:{n}" for word, n in words.most_common(300)))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
