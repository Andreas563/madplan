"""Who makes a product, from what the store writes. None when the store does not say it."""

from __future__ import annotations

import re

# REMA uses its brand field for other facts too: "DANMARK KL. 1", "STR. M/L", "DANSK SALTET".
_REMA_FACT = re.compile(
    r"\bkl\.|danmark|^dansk|overflade|saltet|reducere|lagret|^str\b|^klassisk|^salt$|tartelet|"
    r"sønderjy|\bselv\b|ovnklar|^frilands|^øko|glutenfri|mælkefri|laktosefri|^med\b|\d"
)
# The last part of nemlig's size text is the brand, unless it is a fact like these.
_NEMLIG_FACT = re.compile(r"\d|frost|glutenfri|parfume|tilsat|^(?:m|u|t)\. ")


def maker(store: str, brand: str | None, size: str | None) -> str | None:
    """The brand. nemlig's offers have it last in the size text: "44 stk. / Ultra / Neophos"."""
    brand = (brand or "").strip()
    if store == "rema1000":
        for part in re.split(r",|\sm/", brand, flags=re.IGNORECASE):
            text = part.strip()
            if text.lower().startswith("rema 1000"):
                return "REMA 1000"
            if len(text) > 1 and not _REMA_FACT.search(text.lower()):
                return text.title() if text.isupper() else text
        return None
    if brand:
        return brand
    if store != "nemlig":
        return None
    last = (size or "").split(" / ")[1:][-1:]
    text = last[0].strip() if last else ""
    return text if text[:1].isupper() and not _NEMLIG_FACT.search(text.lower()) else None
