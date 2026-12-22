"""Simple JSON storage in a folder, one folder per household (see ``household_dir``).

Files: ``profile.json``, ``recipes.json`` (the household's own recipes), ``plans/<id>.json``
and ``comparisons/<plan id>.json``. Easy to back up and easy to swap for a database later:
the API only uses the methods below.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

from pydantic import TypeAdapter

from .auth import MAIN
from .basket import CartOrder, Comparison
from .groceries import GroceryBook
from .planner import WeekPlan
from .profile import Profile, new_household
from .recipes import Recipe

_recipes = TypeAdapter(list[Recipe])
_orders = TypeAdapter(dict[str, CartOrder])


def household_dir(data_dir: Path, household: str) -> Path:
    """Where a household's files are: the first one's in the data folder itself, the others' in
    ``households/<id>``."""
    if household == MAIN:
        return data_dir
    if not household.isalnum():
        raise ValueError("Ugyldig husstand.")
    return data_dir / "households" / household


class Storage:
    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "plans").mkdir(parents=True, exist_ok=True)
        (root / "comparisons").mkdir(parents=True, exist_ok=True)
        (root / "orders").mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _write(self, path: Path, text: str) -> None:
        with self._lock:
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)

    def load_profile(self) -> Profile:
        path = self.root / "profile.json"
        if not path.exists():
            # One from before the guide has plans, and is never sent through it.
            return Profile() if any((self.root / "plans").glob("*.json")) else new_household()
        return Profile.model_validate_json(path.read_text(encoding="utf-8"))

    def save_profile(self, profile: Profile) -> None:
        self._write(self.root / "profile.json", profile.model_dump_json(indent=2))

    def load_recipes(self) -> list[Recipe]:
        path = self.root / "recipes.json"
        if not path.exists():
            return []
        return _recipes.validate_json(path.read_text(encoding="utf-8"))

    def save_recipes(self, recipes: list[Recipe]) -> None:
        self._write(self.root / "recipes.json", _recipes.dump_json(recipes, indent=2).decode())

    def remove_recipe(self, recipe_id: str) -> None:
        self.save_recipes([r for r in self.load_recipes() if r.id != recipe_id])

    def load_groceries(self) -> GroceryBook:
        path = self.root / "groceries.json"
        if not path.exists():
            return GroceryBook()
        return GroceryBook.model_validate_json(path.read_text(encoding="utf-8"))

    def save_groceries(self, book: GroceryBook) -> None:
        self._write(self.root / "groceries.json", book.model_dump_json(indent=2))

    def save_plan(self, plan: WeekPlan) -> None:
        self._write(self.root / "plans" / f"{plan.id}.json", plan.model_dump_json(indent=2))

    def load_plan(self, plan_id: str) -> WeekPlan | None:
        if not plan_id.isalnum():
            return None
        path = self.root / "plans" / f"{plan_id}.json"
        return WeekPlan.model_validate_json(path.read_text("utf-8")) if path.exists() else None

    def list_plans(self) -> list[WeekPlan]:
        plans = [
            WeekPlan.model_validate_json(p.read_text("utf-8"))
            for p in (self.root / "plans").glob("*.json")
        ]
        return sorted(plans, key=lambda p: p.created, reverse=True)

    def save_comparison(self, comparison: Comparison) -> None:
        name = comparison.plan_id or "latest"
        self._write(
            self.root / "comparisons" / f"{name}.json", comparison.model_dump_json(indent=2)
        )

    def load_comparison(self, plan_id: str) -> Comparison | None:
        if not plan_id.isalnum():
            return None
        path = self.root / "comparisons" / f"{plan_id}.json"
        return Comparison.model_validate_json(path.read_text("utf-8")) if path.exists() else None

    def load_orders(self, week_start: str) -> dict[str, CartOrder]:
        """{store: what we put in its cart} for the week."""
        path = self.root / "orders" / f"{week_start}.json"
        if not path.exists():
            return {}
        return _orders.validate_json(path.read_text("utf-8"))

    def save_order(self, order: CartOrder) -> None:
        orders = self.load_orders(order.week_start)
        orders[order.store] = order
        self._write(
            self.root / "orders" / f"{order.week_start}.json",
            _orders.dump_json(orders, indent=2).decode(),
        )

    def trim_orders(self, store: str, cart: dict[str, int], but_week: str) -> None:
        """Other weeks' products that are no longer in the store's cart are not ours to take out
        later. Else filling week 2 again would remove the same product bought for week 1."""
        for path in (self.root / "orders").glob("*.json"):
            order = self.load_orders(path.stem).get(store) if path.stem != but_week else None
            if order is None:
                continue
            # Kept with 0, so the check of that week still knows they are missing.
            kept = {p: min(n, cart.get(p, 0)) for p, n in order.added.items()}
            if kept != order.added:
                self.save_order(order.model_copy(update={"added": kept}))

    def forget_orders(self, store: str) -> None:
        """The store's cart was emptied: no week has it filled any more."""
        for path in (self.root / "orders").glob("*.json"):
            orders = self.load_orders(path.stem)
            if orders.pop(store, None) is not None:
                self._write(path, _orders.dump_json(orders, indent=2).decode())

    def dump(self, obj: object) -> str:
        return json.dumps(obj, ensure_ascii=False, indent=2)
