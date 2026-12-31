"""Compare two versions of the gluten, allergy and diet checks on every real product in the night's
catalogue.

    python scripts/gluten_diff.py answers catalogue.sqlite before.json     # on main
    python scripts/gluten_diff.py answers catalogue.sqlite after.json      # on the branch
    python scripts/gluten_diff.py compare before.json after.json

The catalogue is only read, and only facts about products are used. ``compare`` ends with 1 when a
product became safe although its text has a word that can mean gluten, or an allergen or diet that
was found before is not found now: explain each, or fix the check.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

# Wider than the check's own patterns on purpose, and written apart from them.
ALARM = re.compile(
    r"hvede|vete|wheat|weizen|triticum|\brug|råg|\brye|roggen|\bbyg|barley|hordeum|gerste|malt(?!o|i)|"
    r"spelt|durum|semul|havre|\boat|seitan|kamut|triticale|graham|gluten(?! ?fri)|bulgur|couscous|"
    r"(?<!kara)(?<!cara)(?<!brødkerne)(?<!ærte)(?<!soja)(?<!soya)(?<!sennep)(?<!senneps)(?<!ris)(?<!majs)(?<!mandel)(?<!kokos)(?<!kartoffel)mel\b|"
    r"(?<!majs)(?<!kartoffel)(?<!tapioka)(?<!ris)stivelse|stärkelse|starch|rasp\b|panko|soja ?sauce|øl\b"
)
# "Kan indeholde spor af hvede" is no gluten in the product: Andreas has agreed to it.
_TRACE = re.compile(
    r"\(?(?:kan (?:også |även )?(?:indeholde|inn?ehålla|innehälla|inneholde)|spor af|may contain)[^.\n]*",
    re.IGNORECASE,
)


def answers(catalogue: Path, out: Path) -> None:
    from madplan.allergens import RESTRICTIONS
    from madplan.allergy import check
    from madplan.gluten import classify_product
    from madplan.night import is_food

    db = sqlite3.connect(f"{catalogue.resolve().as_uri()}?mode=ro", uri=True)
    rows = db.execute(
        "SELECT p.store, p.id, p.name, p.category, p.size, p.brand, p.labels, l.text, l.gluten_free "
        "FROM products p LEFT JOIN lists l USING (store, id)"
    )
    found = {}
    for store, pid, name, category, size, brand, labels, text, free in rows:
        if not is_food(name, category):
            continue
        product = {"name": name, "category": category, "size": size, "brand": brand,
                   "labels": json.loads(labels or "[]") + (["Glutenfri"] if free else [])}  # fmt: skip
        if text is not None:
            product["declaration"] = text
        verdict = classify_product(product)
        needs = {}
        for need in RESTRICTIONS:
            if need == "gluten":
                continue
            hit = check(product, [need])
            needs[need] = "has" if hit.has else "ask" if hit.unsure else "ok"
        found[f"{store}:{pid}"] = [verdict.status.value, name, verdict.reason, text or "", needs]
    out.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")


def compare(before: Path, after: Path) -> int:
    old, new = (json.loads(p.read_text(encoding="utf-8")) for p in (before, after))
    for label, one in (("before", old), ("after", new)):
        print(label, dict(sorted(Counter((k.split(":")[0], v[0]) for k, v in one.items()).items())))
    left = Counter((k.split(":")[0], re.sub(r'"[^"]*"', '"…"', v[2]), bool(v[3].strip()))
                   for k, v in new.items() if v[0] == "uncertain")  # fmt: skip
    for (store, reason, listed), n in left.most_common(25):
        print(f"left {n:5} {store} {'has a list' if listed else 'no list'}: {reason}")
    changed = [k for k in new if k in old and old[k][0] != new[k][0]]
    print("changed", dict(Counter((k.split(":")[0], old[k][0], new[k][0]) for k in changed)))
    alarms = 0
    for key in sorted(changed):
        _, name, reason, text = new[key][:4]
        step = f"{old[key][0]} -> {new[key][0]}"
        word = ALARM.search(_TRACE.sub(" ", f"{name}\n{text}".lower()))
        alarm = new[key][0] == "safe" and (word or old[key][0] == "contains" or not text.strip())
        alarms += bool(alarm)
        mark = f"ALARM {word[0] if word else 'no list'} " if alarm else ""
        print(f"{mark}{key} {step}: {name} | {' '.join(text.split())!r}")
    looser: Counter[tuple[str, str]] = Counter()
    for key in sorted(k for k in new if k in old):
        for need, now in new[key][4].items():
            was = old[key][4].get(need, now)
            if (was, now) in (("has", "ok"), ("has", "ask"), ("ask", "ok")):
                looser[need, f"{was} -> {now}"] += 1
                alarms += was == "has"
                mark = "ALARM " if was == "has" else ""
                print(
                    f"{mark}{key} {need} {was} -> {now}: {new[key][1]} | {' '.join(new[key][3].split())!r}"
                )
    print("looser", dict(looser))
    print("alarms", alarms)
    return 1 if alarms else 0


if __name__ == "__main__":
    what, first, second = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    sys.exit(compare(first, second) if what == "compare" else answers(first, second))
