"""The easy versions of dishes: what they buy ready, and whether the store has it.

Ready-made food often holds wheat, so a ready product is only put in the cart when the gluten check
says it is safe (``basket._fitting``), and the easy version is only planned when the household's
store has such a product for every ready thing in it. Otherwise the dish is cooked as usual.
"""

from __future__ import annotations

from .basket import usable_products
from .catalogue import Catalogue
from .profile import Profile
from .recipes import EASY, VARIANTS

# What to search the stores for (``varer.txt``).
READY = frozenset({
    "revet gulerod", "snittet hvidkål", "salatmix", "wokblanding", "broccolibuketter",
    "hakkede løg", "skrællede kartofler", "frikadeller", "fiskefrikadeller", "tzatziki",
    "guacamole",
})  # fmt: skip


def needed() -> set[str]:
    """The ready things the easy versions use."""
    return {
        i.shop_name
        for found in VARIANTS.values()
        if EASY in found
        for i in found[EASY].ingredients
        if i.shop_name in READY
    }


def available(goods: Catalogue | None, profile: Profile) -> frozenset[str]:
    """The ready things that can be bought safely in the household's store, by last night's goods."""
    if goods is None:
        return frozenset()
    stores = [profile.home_store] if profile.home_store else list(profile.stores)
    found = set()
    for name in needed():
        words = [[word] for word in name.split()]
        for store in stores:
            products = goods.find([store], words)
            if usable_products(name, products, profile, store):
                found.add(name)
                break
    return frozenset(found)
