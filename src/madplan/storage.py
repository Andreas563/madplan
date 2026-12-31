"""Simple JSON storage in a folder, one folder per household (see ``household_dir``).

Files: ``profile.json``, ``recipes.json`` (the household's own recipes), ``plans/<id>.json``,
``orders/<week>.json``, ``ticks/<plan id>.json`` (the shopping list) and
``comparisons/<plan id>.json.gz``. Easy to back up and easy to swap for a
database later: the API only uses the methods below.

Made for many years of plans. Built-in recipes, icons and offers are never copied here. Prices are
by far the biggest, so they are packed, and ``tidy`` lets those nobody bought from go. Plans, orders
and purchases are never deleted.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import secrets
import shutil
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import TypeAdapter

from .auth import MAIN
from .basket import CartOrder, Comparison
from .files import write_whole
from .groceries import GroceryBook
from .planner import WeekPlan
from .profile import Profile, new_household
from .recipes import Recipe

log = logging.getLogger(__name__)

PRICES_KEPT = timedelta(days=30)  # after the plan's last day, when it was never bought
MAX_TICKS = 500
DELETED = "deleted-"  # folders on their way out
STRAY_AFTER = 24 * 3600  # half-written files from a crash

_recipes = TypeAdapter(list[Recipe])
_ticked = TypeAdapter(list[str])
_orders = TypeAdapter(dict[str, CartOrder])


def household_dir(data_dir: Path, household: str) -> Path:
    """Where a household's files are: the first one's in the data folder itself, the others' in
    ``households/<id>``."""
    if household == MAIN:
        return data_dir
    if not household.isalnum():
        raise ValueError("Ugyldig husstand.")
    return data_dir / "households" / household


def household_dirs(data_dir: Path) -> list[Path]:
    """Every household's folder, the first one's included."""
    return [data_dir, *(p for p in sorted((data_dir / "households").glob("*")) if p.is_dir())]


def remove_household(data_dir: Path, household: str) -> None:
    """Delete everything a household has saved. The folder is moved first, so nothing can be read
    from or written to it from that moment, also by a request that is already running."""
    if household == MAIN:
        raise ValueError("Den første husstand kan ikke slettes.")
    folder = household_dir(data_dir, household)
    with _lock:
        if folder.exists():
            folder.rename(data_dir / f"{DELETED}{secrets.token_hex(8)}")
        _index.pop(str(folder / "plans"), None)
    empty_deleted(data_dir)


def empty_deleted(data_dir: Path) -> None:
    """Also run every day, in case a file could not be deleted the first time."""
    for folder in data_dir.glob(f"{DELETED}*"):
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            log.error("could not delete all files in %s", folder.name)


class PlanInfo(NamedTuple):
    """What we need to know to leave a plan on the disk."""

    id: str
    week_start: date
    last_day: date
    created: datetime
    bought: bool


# {plans folder: {file name: (the file's fingerprint, what is in it)}}. Small, so finding the right
# plans among many years of them does not mean reading them all each time.
_index: dict[str, dict[str, tuple[tuple[int, int, int], PlanInfo]]] = {}
# One for all: ``tidy`` and the requests work on the same files.
_lock = threading.RLock()


def _read_packed(path: Path) -> str | None:
    """``path`` packed (.gz) or as an older version wrote it. After a step back to such a version
    and forward again there may be both: then the newest."""
    packed = path.with_name(path.name + ".gz")
    with _lock:
        found = [p for p in (packed, path) if p.exists()]
        if not found:
            return None
        newest = max(found, key=lambda p: p.stat().st_mtime_ns)
        data = newest.read_bytes()
    return (gzip.decompress(data) if newest is packed else data).decode("utf-8")


class Storage:
    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "plans").mkdir(parents=True, exist_ok=True)
        (root / "comparisons").mkdir(parents=True, exist_ok=True)
        (root / "orders").mkdir(parents=True, exist_ok=True)
        (root / "ticks").mkdir(parents=True, exist_ok=True)

    def _write(self, path: Path, text: str) -> None:
        _write_bytes(path, text.encode())

    def load_profile(self) -> Profile:
        path = self.root / "profile.json"
        if not path.exists():
            # One from before the guide has plans, and is never sent through it.
            return Profile() if any((self.root / "plans").glob("*.json")) else new_household()
        return Profile.model_validate_json(path.read_text(encoding="utf-8"))

    def save_profile(self, profile: Profile) -> None:
        self._write(self.root / "profile.json", profile.model_dump_json())

    def consented(self) -> bool:
        """Whether they have said yes to having allergies and diet stored."""
        return (self.root / "consent.json").exists()

    def consent(self) -> None:
        if not self.consented():
            self._write(self.root / "consent.json", json.dumps({"date": date.today().isoformat()}))

    def new_read_key(self) -> str:
        """The secret part of a key that may only read tonight's dinner. Replaces the old one;
        only its hash is kept, so it is shown only now."""
        secret = secrets.token_urlsafe(32)
        self._write(self.root / "read_key", hashlib.sha256(secret.encode()).hexdigest())
        return secret

    def has_read_key(self) -> bool:
        return (self.root / "read_key").exists()

    def read_key_fits(self, secret: str) -> bool:
        try:
            kept = (self.root / "read_key").read_text(encoding="utf-8")
        except FileNotFoundError:
            return False
        return secrets.compare_digest(kept, hashlib.sha256(secret.encode()).hexdigest())

    def remove_read_key(self) -> None:
        (self.root / "read_key").unlink(missing_ok=True)

    def load_recipes(self) -> list[Recipe]:
        path = self.root / "recipes.json"
        if not path.exists():
            return []
        return _recipes.validate_json(path.read_text(encoding="utf-8"))

    def save_recipes(self, recipes: list[Recipe]) -> None:
        self._write(self.root / "recipes.json", _recipes.dump_json(recipes).decode())

    def remove_recipe(self, recipe_id: str) -> None:
        self.save_recipes([r for r in self.load_recipes() if r.id != recipe_id])

    def load_groceries(self) -> GroceryBook:
        path = self.root / "groceries.json"
        if not path.exists():
            return GroceryBook()
        return GroceryBook.model_validate_json(path.read_text(encoding="utf-8"))

    def save_groceries(self, book: GroceryBook) -> None:
        self._write(self.root / "groceries.json", book.model_dump_json())

    def save_plan(self, plan: WeekPlan) -> None:
        self._write(self.root / "plans" / f"{plan.id}.json", plan.model_dump_json())

    def load_plan(self, plan_id: str) -> WeekPlan | None:
        if not plan_id.isalnum():
            return None
        path = self.root / "plans" / f"{plan_id}.json"
        return WeekPlan.model_validate_json(path.read_text("utf-8")) if path.exists() else None

    def plan_infos(self) -> list[PlanInfo]:
        """Every plan, newest first, read from the disk only when its file has changed."""
        return _plan_infos(self.root)

    def list_plans(self, wanted: Callable[[PlanInfo], bool] | None = None) -> list[WeekPlan]:
        """The plans, newest first. ``wanted`` picks them before they are read."""
        found = (self.load_plan(i.id) for i in self.plan_infos() if wanted is None or wanted(i))
        return [p for p in found if p is not None]

    def periods(self, limit: int, before: date | None = None) -> list[WeekPlan]:
        """The plan that counts (the newest) for each period, the latest period first."""
        newest: dict[date, PlanInfo] = {}
        for i in self.plan_infos():
            if before is None or i.week_start < before:
                newest.setdefault(i.week_start, i)
        plans = (self.load_plan(newest[start].id) for start in sorted(newest, reverse=True)[:limit])
        return [p for p in plans if p is not None]

    def save_comparison(self, comparison: Comparison) -> None:
        name = comparison.plan_id or "latest"
        path = self.root / "comparisons" / f"{name}.json"
        with _lock:
            _write_packed(path, comparison.model_dump_json().encode())
            path.unlink(missing_ok=True)  # from before they were packed

    def load_comparison(self, plan_id: str) -> Comparison | None:
        if not plan_id.isalnum():
            return None
        text = _read_packed(self.root / "comparisons" / f"{plan_id}.json")
        return Comparison.model_validate_json(text) if text is not None else None

    def save_bought(self, bought: Comparison) -> None:
        """What was bought for a plan, so later prices do not change the pictures."""
        path = self.root / "comparisons" / f"bought-{bought.plan_id}.json"
        with _lock:
            _write_packed(path, bought.model_dump_json().encode())

    def load_bought(self, plan_id: str) -> Comparison | None:
        if not plan_id.isalnum():
            return None
        text = _read_packed(self.root / "comparisons" / f"bought-{plan_id}.json")
        return Comparison.model_validate_json(text) if text is not None else None

    def forget_bought(self, plan_id: str) -> None:
        if plan_id.isalnum():
            (self.root / "comparisons" / f"bought-{plan_id}.json.gz").unlink(missing_ok=True)

    def load_orders(self, week_start: str) -> dict[str, CartOrder]:
        """{store: what we put in its cart} for the week."""
        path = self.root / "orders" / f"{week_start}.json"
        if not path.exists():
            return {}
        return _orders.validate_json(path.read_text("utf-8"))

    def filled_plans(self, store: str) -> set[str]:
        """The plans the store's cart was filled for."""
        weeks = (self.load_orders(p.stem) for p in (self.root / "orders").glob("*.json"))
        return {o[store].plan_id for o in weeks if store in o}

    def put_in_cart(self, store: str) -> dict[str, int]:
        """{product: quantity} the app put in the store's cart and that is not paid for yet."""
        ours: dict[str, int] = {}
        for path in (self.root / "orders").glob("*.json"):
            order = self.load_orders(path.stem).get(store)
            if order is None or self.is_paid(order.plan_id):
                continue
            for pid, n in order.ours().items():
                ours[pid] = ours.get(pid, 0) + n
        return ours

    def is_paid(self, plan_id: str) -> bool:
        plan = self.load_plan(plan_id)
        return plan is not None and plan.purchase is not None

    def ticks(self, plan_id: str) -> list[str]:
        """The lines on the plan's shopping list that somebody has ticked."""
        path = self._ticks(plan_id)
        return _ticked.validate_json(path.read_text("utf-8")) if path.exists() else []

    def tick(self, plan_id: str, changes: dict[str, bool]) -> list[str]:
        """Only these lines change, so two phones never undo each other's ticks."""
        with _lock:
            ticked = dict.fromkeys(self.ticks(plan_id))
            for line, on in changes.items():
                if on:
                    ticked[line] = None
                else:
                    ticked.pop(line, None)
            kept = list(ticked)[-MAX_TICKS:]
            self._write(self._ticks(plan_id), _ticked.dump_json(kept).decode())
        return kept

    def _ticks(self, plan_id: str) -> Path:
        if not plan_id.isalnum():
            raise ValueError("Ugyldig plan.")
        return self.root / "ticks" / f"{plan_id}.json"

    def goods_mark(self) -> str:
        """Changes when somebody changes the everyday goods."""
        path = self.root / "groceries.json"
        return str(path.stat().st_mtime_ns) if path.exists() else ""

    def marks(self, plan_id: str | None, today: date) -> dict[str, Any]:
        """What the phones compare to see that another one has changed something. Only the times of
        the files, so it is cheap to ask for again and again."""

        def mark(path: Path) -> str:
            return str(path.stat().st_mtime_ns) if path.exists() else ""

        plans: dict[date, str] = {}
        for i in self.plan_infos():  # newest first: the one that counts for its period
            if i.week_start not in plans and (i.last_day >= today or i.id == plan_id):
                plans[i.week_start] = f"{i.id}:{mark(self.root / 'plans' / f'{i.id}.json')}"
        shown = plan_id if plan_id and plan_id.isalnum() else None
        return {
            "plans": plans, "goods": self.goods_mark(), "orders": mark(self.root / "orders"),
            "prices": mark(self.root / "comparisons" / f"{shown}.json.gz") if shown else "",
            "profile": mark(self.root / "profile.json"),
        }  # fmt: skip

    def save_order(self, order: CartOrder) -> None:
        orders = self.load_orders(order.week_start)
        orders[order.store] = order
        self._write(
            self.root / "orders" / f"{order.week_start}.json",
            _orders.dump_json(orders).decode(),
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
            stuck = {p: min(n, cart[p]) for p, n in order.stuck.items() if cart.get(p)}
            if kept != order.added or stuck != order.stuck:
                self.save_order(order.model_copy(update={"added": kept, "stuck": stuck}))

    def trim_stuck(self, store: str, cart: dict[str, int]) -> None:
        """What could not be removed, and is gone from the cart now, they took out themselves. Put in
        again it is theirs. ``added`` stays, so the check still knows what is missing."""
        for path in (self.root / "orders").glob("*.json"):
            order = self.load_orders(path.stem).get(store)
            if order is None or not order.stuck:
                continue
            left = {p: cart.get(p, 0) - order.added.get(p, 0) for p in order.stuck}
            stuck = {p: min(n, left[p]) for p, n in order.stuck.items() if left[p] > 0}
            if stuck != order.stuck:
                self.save_order(order.model_copy(update={"stuck": stuck}))

    def forget_orders(self, store: str) -> None:
        """The store's cart was emptied: no week has it filled any more."""
        for path in (self.root / "orders").glob("*.json"):
            orders = self.load_orders(path.stem)
            if orders.pop(store, None) is not None:
                self._write(path, _orders.dump_json(orders).decode())

    def dump(self, obj: object) -> str:
        return json.dumps(obj, ensure_ascii=False, indent=2)


def _write_bytes(path: Path, data: bytes) -> None:
    with _lock:
        write_whole(path, data)


def _write_packed(path: Path, data: bytes) -> None:
    _write_bytes(path.with_name(path.name + ".gz"), gzip.compress(data, 6))


def _plan_infos(root: Path) -> list[PlanInfo]:
    folder = root / "plans"
    with _lock:
        before = _index.get(str(folder), {})
        now: dict[str, tuple[tuple[int, int, int], PlanInfo]] = {}
        for file in os.scandir(folder) if folder.is_dir() else ():
            if not file.name.endswith(".json"):
                continue
            st = file.stat()
            mark = (st.st_mtime_ns, st.st_size, st.st_ino)
            known = before.get(file.name)
            if known is None or known[0] != mark:
                plan = WeekPlan.model_validate_json(Path(file.path).read_text("utf-8"))
                days = max(plan.days, len(plan.dinners), 1)
                known = mark, PlanInfo(
                    plan.id, plan.week_start, plan.week_start + timedelta(days=days - 1),
                    plan.created, plan.purchase is not None,
                )  # fmt: skip
            now[file.name] = known
        if now:
            _index[str(folder)] = now
        else:
            _index.pop(str(folder), None)
    return sorted((i for _, i in now.values()), key=lambda i: i.created, reverse=True)


def forget_birth_dates(data_dir: Path) -> None:
    """Birth dates from before the app stopped asking for them go from the disk, and everything
    else the household chose stays. Runs before the app answers anyone, so no save is lost."""
    for root in household_dirs(data_dir):
        path = root / "profile.json"
        try:
            if path.exists() and '"birth_date"' in path.read_text(encoding="utf-8"):
                storage = Storage(root)
                storage.save_profile(storage.load_profile())
        except (OSError, ValueError):  # never with what is in it: it is about a family
            log.warning("could not remove birth dates in one household")


def tidy(data_dir: Path, today: date | None = None) -> int:
    """Pack old prices and drop those that can only be fetched again anyway: the plan was never
    bought and ended more than ``PRICES_KEPT`` ago. Safe to run any time and again. Touches only
    prices, ticks on old lists and half-written files, never a plan, an order or a wish. Returns the bytes freed."""
    empty_deleted(data_dir)
    freed = 0
    for root in household_dirs(data_dir):
        try:
            freed += _tidy_prices(root, today or date.today())
            freed += _tidy_ticks(root, today or date.today())
        except (OSError, ValueError):  # the others still get their turn
            log.warning("could not tidy up in one household", exc_info=True)
    return freed


def _tidy_ticks(root: Path, today: date) -> int:
    """Nobody shops from an old list."""
    current = {i.id for i in _plan_infos(root) if i.last_day + PRICES_KEPT >= today}
    freed = 0
    for path in (root / "ticks").glob("*.json"):
        if path.stem not in current:
            freed += path.stat().st_size
            path.unlink(missing_ok=True)
    return freed


def _tidy_prices(root: Path, today: date) -> int:
    old = {
        i.id for i in _plan_infos(root) if not i.bought and i.last_day + PRICES_KEPT < today
    }  # fmt: skip
    freed = 0
    for path in sorted((root / "comparisons").glob("*")):
        with _lock:
            if not path.exists():
                continue
            size = path.stat().st_size
            if path.suffix == ".tmp":
                if time.time() - path.stat().st_mtime > STRAY_AFTER:
                    path.unlink()
                    freed += size
            elif path.name.split(".")[0] in old:
                path.unlink()
                freed += size
            elif path.suffix == ".json":
                packed = path.with_name(path.name + ".gz")
                if not packed.exists() or packed.stat().st_mtime_ns < path.stat().st_mtime_ns:
                    _write_packed(path, path.read_bytes())
                path.unlink()
                freed += size - packed.stat().st_size
    return freed
