"""Every product in the three stores, fetched at night, so nobody waits for a store to search.

One SQLite file that all households share. It holds public facts about products only: name, price,
offer, link to the picture and ingredient list. Never a login, a profile or a plan.

What it is not used for: whether a product is in stock when it is put in a cart. That is asked in
the store at that moment, as before.

The gluten verdict is worked out from the ingredient lists of the night, by the same rules as
everywhere else (``gluten.py``). A list older than ``FRESH`` counts only when it names gluten.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import Lock
from typing import Any, NamedTuple

from . import fields
from .gluten import list_finding
from .ingredients import Finding
from .matching import NameIndex

FRESH = 36 * 3600  # one night may fail; after two, a list must be read again before it clears
SHOWN = 7 * 24 * 3600  # older prices are not shown at all

# What people look for, the same for all three stores. The first that fits the store's own aisle.
SECTIONS: tuple[tuple[str, str], ...] = (
    ("Baby", r"baby|børn"),
    ("Dyr", r"dyremad|kæledyr"),
    ("Frost", r"^frost"),
    ("Husholdning", r"husholdning|rengøring|blomster|kiosk|have & fritid"),
    ("Pleje", r"pleje|helse"),
    ("Drikkevarer", r"drikke|^vin|spiritus|\bøl\b"),
    ("Slik & snacks", r"slik|snack|chips|chokolade|nødder"),
    ("Brød & kager", r"brød|bavinchi|kiks"),
    ("Pålæg & ost", r"pålæg|^ost|tapas|bacon|^køl\b"),
    ("Frugt & grønt", r"frugt|grønt"),
    ("Kød & fisk", r"kød|fisk"),
    ("Mejeri & æg", r"mejeri|plantebaseret"),
    ("Færdigretter", r"nemt|færdig"),
    ("Kolonial", r"kolonial|konserves|ris, pasta|bagning|morgenmad|hele verden"),
)
OTHER = "Andet"
SECTION_NAMES = [name for name, _ in SECTIONS] + [OTHER]
_SECTION = [(name, re.compile(rx, re.IGNORECASE)) for name, rx in SECTIONS]


def section_of(category: str | None) -> str:
    """By the outermost aisle first: "Mejeri & køl > Pålæg" says more with both parts."""
    parts = [p.strip() for p in (category or "").split(">")]
    if len(parts) > 1 and re.search(r"pålæg|tapas|bacon|\bost\b", parts[1], re.IGNORECASE):
        return "Pålæg & ost"
    return next((name for name, rx in _SECTION if rx.search(parts[0])), OTHER)


class Product(NamedTuple):
    """As handle-mcp writes a product, so the rest of the app can read it."""

    store: str
    id: str
    name: str
    price: str
    brand: str | None = None
    size: str | None = None
    before_price: str | None = None
    offer_text: str | None = None
    offer_until: str | None = None
    category: str | None = None
    image: str | None = None
    available: bool = True
    labels: tuple[str, ...] = ()
    # The store's own shelves, finer than the category. For the menus only (fields.py).
    place: str | None = None


class List(NamedTuple):
    text: str
    gluten_free: bool
    read: int  # seconds since 1970


class Run(NamedTuple):
    """The last time the night fetched something from a store."""

    started: int
    ended: int | None  # None: still at it
    ok: bool
    done: int | None  # the last time all of it succeeded


_SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
  store TEXT, id TEXT, name TEXT, price TEXT, brand TEXT, size TEXT, before_price TEXT,
  offer_text TEXT, offer_until TEXT, category TEXT, image TEXT, available INTEGER, labels TEXT,
  section TEXT, words TEXT, place TEXT, fields TEXT, PRIMARY KEY (store, id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_section ON products (section, store);
CREATE TABLE IF NOT EXISTS lists (
  store TEXT, id TEXT, text TEXT, gluten_free INTEGER, read INTEGER,
  PRIMARY KEY (store, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS nutrition (
  store TEXT, id TEXT, data TEXT, PRIMARY KEY (store, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stores (store TEXT PRIMARY KEY, fetched INTEGER);
CREATE TABLE IF NOT EXISTS nights (
  store TEXT, what TEXT, started INTEGER, ended INTEGER, ok INTEGER, done INTEGER,
  PRIMARY KEY (store, what)) WITHOUT ROWID;
"""
_SHOWN = Product._fields[:-1]  # all but the place
_COLUMNS = ", ".join(f"p.{c}" for c in _SHOWN)
_FORGET_LISTS = 60 * 24 * 3600  # of products no store sells any more


def _forget_changed(db: sqlite3.Connection, store: str, rows: dict[str, Product]) -> None:
    """A product with a new name, brand or size may have new ingredients: a list read before
    tonight no longer clears it (it still counts if it names gluten), and it is read again."""
    old = db.execute("SELECT id, name, brand, size FROM products WHERE store=?", (store,))
    changed = [
        pid for pid, *had in old if (p := rows.get(pid)) and had != [p.name, p.brand, p.size]
    ]
    began = db.execute(
        "SELECT started FROM nights WHERE store=? AND what='products'", (store,)
    ).fetchone()
    before = began[0] if began else int(time.time())
    db.executemany(
        "UPDATE lists SET read=0 WHERE store=? AND id=? AND read<?",
        [(store, pid, before) for pid in changed],
    )


def plain(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def _searched(*texts: str | None) -> str:
    """Small letters with a space around every word, to search in. Not "Køl", which half of the
    goods are marked with: it is no word to look for, and it ends like "øl"."""
    words = re.findall(r"[^\W_]+", plain(" ".join(filter(None, texts))))
    return f" {' '.join(w for w in words if w != 'køl')} "


def _day() -> str:
    from .offers import today_here

    return today_here().isoformat()


# nemlig's "2 stk. 57,-" is on most of its goods all year: a price for buying more, not an offer.
_BULK = "(p.store='nemlig' AND p.offer_text IS NOT NULL AND p.before_price IS NULL)"
_OFFER = f"(p.offer_text IS NOT NULL AND NOT {_BULK})"


class Catalogue:
    """Safe to use from several threads: each call opens the file for itself."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._indexing = Lock()
        self._indexes: dict[str, tuple[int, list[str], NameIndex]] = {}
        with self._open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            self._sort_again(db)
        path.chmod(0o600)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=20)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _sort_again(db: sqlite3.Connection) -> None:
        """Put what we have in the menus' fields, when the file is older than their rules."""
        if db.execute("PRAGMA user_version").fetchone()[0] == fields.VERSION:
            return
        have = {row[1] for row in db.execute("PRAGMA table_info(products)")}
        for column in (c for c in ("place", "fields") if c not in have):  # in the schema's order
            db.execute(f"ALTER TABLE products ADD COLUMN {column} TEXT")
        rows = db.execute(
            "SELECT name, size, brand, category, place, store, id FROM products"
        ).fetchall()
        db.executemany(
            "UPDATE products SET fields=? WHERE store=? AND id=?",
            [(_fields(*r[:5]), *r[5:]) for r in rows],
        )
        db.execute(f"PRAGMA user_version={int(fields.VERSION)}")

    def without_places(self) -> bool:
        """Whether nemlig's products were fetched before we kept its shelves."""
        with self._open() as db:
            had, places = db.execute(
                "SELECT count(*), count(place) FROM products WHERE store='nemlig'"
            ).fetchone()
        return bool(had and not places)

    # Writing: the night's work --------------------------------------------------------------

    def replace(self, store: str, products: Iterable[Product]) -> int:
        """All of a store's products at once. Refuses an answer that has lost most of them: then
        the store has changed something, and what we had is better."""
        rows = {p.id: p for p in products if p.store == store and p.id and p.name}
        with self._open() as db:
            had = db.execute("SELECT count(*) FROM products WHERE store=?", (store,)).fetchone()[0]
            if not rows or len(rows) < had // 2:
                raise ValueError(f"{store}: only {len(rows)} products, had {had}")
            _forget_changed(db, store, rows)
            db.execute("DELETE FROM products WHERE store=?", (store,))
            db.executemany(
                f"INSERT INTO products VALUES ({', '.join('?' * 17)})",
                [
                    (*p[: len(_SHOWN) - 1], json.dumps(p.labels, ensure_ascii=False), section_of(p.category),
                     _searched(p.name, p.brand, p.size, p.category, *p.labels), p.place,
                     _fields(p.name, p.size, p.brand, p.category, p.place))
                    for p in rows.values()
                ],
            )  # fmt: skip
            now = int(time.time())
            db.execute("INSERT OR REPLACE INTO stores VALUES (?, ?)", (store, now))
            db.execute(
                "DELETE FROM lists WHERE store=? AND read<? AND id NOT IN "
                "(SELECT id FROM products WHERE store=?)", (store, now - _FORGET_LISTS, store),
            )  # fmt: skip
            db.execute(
                "DELETE FROM nutrition WHERE store=? AND id NOT IN "
                "(SELECT id FROM products WHERE store=?)", (store, store),
            )  # fmt: skip
        return len(rows)

    def put_nutrition(self, store: str, found: dict[str, dict[str, float]]) -> None:
        """Nutrition tables just read. An unchanged one is not written again, and one the store
        no longer prints is forgotten."""
        rows = [
            (store, pid, json.dumps(v, sort_keys=True)) for pid, v in found.items() if v
        ]  # fmt: skip
        gone = [(store, pid) for pid, v in found.items() if not v]
        with self._open() as db:
            db.executemany(
                "INSERT INTO nutrition VALUES (?, ?, ?) ON CONFLICT (store, id) "
                "DO UPDATE SET data=excluded.data WHERE data IS NOT excluded.data", rows,
            )  # fmt: skip
            db.executemany("DELETE FROM nutrition WHERE store=? AND id=?", gone)

    def nutrition_of(self, wanted: str) -> list[dict[str, float]]:
        """The nutrition tables of the products, in any store, that are this food."""
        found = []
        with self._open() as db:
            for store in self.fetched():
                ids = self.same_food(store, wanted)[:500]
                marks = ", ".join("?" * len(ids))
                query = f"SELECT data FROM nutrition WHERE store=? AND id IN ({marks})"
                found += [json.loads(r[0]) for r in db.execute(query, (store, *ids))]
        return found

    def put_lists(self, store: str, found: dict[str, tuple[str, bool]]) -> None:
        """Ingredient lists just read. One that named gluten stays until there is a new one that
        can be read: an empty answer must never make the product fine again."""
        now, rows = int(time.time()), []
        old = self.lists(store, found)
        for pid, (text, free) in found.items():
            had = old.get(pid)
            if (
                had
                and had.text != text
                and list_finding(text, free) == Finding.UNREADABLE
                and list_finding(had.text, had.gluten_free) == Finding.GLUTEN
            ):
                continue
            rows.append((store, pid, text, int(free), now))
        with self._open() as db:
            db.executemany("INSERT OR REPLACE INTO lists VALUES (?, ?, ?, ?, ?)", rows)

    def started(self, store: str, what: str) -> None:
        """``what``: "products" or "lists". Remembers when it last succeeded."""
        with self._open() as db:
            db.execute(
                "INSERT INTO nights VALUES (?, ?, ?, NULL, 0, NULL) ON CONFLICT (store, what) "
                "DO UPDATE SET started=excluded.started, ended=NULL, ok=0",
                (store, what, int(time.time())),
            )

    def ended(self, store: str, what: str, ok: bool) -> None:
        now = int(time.time())
        with self._open() as db:
            db.execute(
                "UPDATE nights SET ended=?, ok=?, done=CASE WHEN ? THEN ? ELSE done END "
                "WHERE store=? AND what=?", (now, ok, ok, now, store, what),
            )  # fmt: skip

    def interrupted(self) -> None:
        """The server starts: what was going on when it stopped did not finish."""
        with self._open() as db:
            db.execute("UPDATE nights SET ended=started, ok=0 WHERE ended IS NULL")

    # The food on a shopping list ---------------------------------------------------------------

    def same_food(self, store: str, wanted: str) -> list[str]:
        """The numbers of the products that are this food (``matching.same_food``)."""
        ids, names = self._index(store)
        return [ids[n] for n in names.fitting(wanted)]

    def _index(self, store: str) -> tuple[list[str], NameIndex]:
        """Kept until the store's products are fetched again."""
        with self._indexing:
            at = self.fetched().get(store, 0)
            if store not in self._indexes or self._indexes[store][0] != at:
                with self._open() as db:
                    rows = db.execute(
                        "SELECT id, name FROM products WHERE store=? ORDER BY id", (store,)
                    ).fetchall()
                names = NameIndex(r[1] for r in rows)
                for name in ("kartofler", "tun i vand"):  # take the names apart now, in both
                    names.fitting(name)  # ways, and not when somebody waits
                self._indexes[store] = (at, [r[0] for r in rows], names)
            return self._indexes[store][1:]

    def prepare(self) -> None:
        """Make the first look at the prices ready, so nobody waits for it."""
        for store in self.fetched():
            self._index(store)

    # Reading --------------------------------------------------------------------------------

    def fetched(self) -> dict[str, int]:
        with self._open() as db:
            return dict(db.execute("SELECT store, fetched FROM stores"))

    def nights(self) -> dict[tuple[str, str], Run]:
        with self._open() as db:
            rows = db.execute("SELECT store, what, started, ended, ok, done FROM nights").fetchall()
        return {(r[0], r[1]): Run(r[2], r[3], bool(r[4]), r[5]) for r in rows}

    def without_a_list(self, store: str, older_than: float) -> tuple[int, list[tuple]]:
        """How many products a store has, and (name, category, read) of those with no ingredient
        list, an empty one, or one that is older. ``read``: it was looked up, and was empty."""
        with self._open() as db:
            n = db.execute("SELECT count(*) FROM products WHERE store=?", (store,)).fetchone()[0]
            rows = db.execute(
                "SELECT p.name, p.category, coalesce(l.read, 0)>=? FROM products p "
                "LEFT JOIN lists l USING (store, id) "
                "WHERE p.store=? AND (coalesce(l.read, 0)<? OR trim(l.text)='')",
                (older_than, store, older_than),
            ).fetchall()
        return n, rows

    def lists(self, store: str, ids: Iterable[str]) -> dict[str, List]:
        ids, found = list(ids), {}
        with self._open() as db:
            for n in range(0, len(ids), 500):
                part = ids[n : n + 500]
                found.update(
                    (r[0], List(r[1], bool(r[2]), r[3]))
                    for r in db.execute(
                        "SELECT id, text, gluten_free, read FROM lists WHERE store=? AND id IN "
                        f"({', '.join('?' * len(part))})", (store, *part),
                    )
                )  # fmt: skip
        return found

    def with_lists(self, store: str, products: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The same products, with the night's ingredient list on those that have one."""
        lists = self.lists(store, [str(p.get("id")) for p in products if "declaration" not in p])
        return [
            _with_list({**p, "labels": [*(p.get("labels") or [])]}, found)
            if (found := lists.get(str(p.get("id")))) else p
            for p in products
        ]  # fmt: skip

    def to_read(self, store: str, first: list[str], older_than: float) -> list[dict[str, Any]]:
        """The products whose list is older: those in ``first``, then offers, then the oldest.

        A price for buying more is no offer here: most of nemlig has one, and the same products
        would take the whole night, every night."""
        place = {pid: n for n, pid in enumerate(first)}
        with self._open() as db:
            rows = db.execute(
                f"SELECT p.id, p.name, p.category, NOT {_OFFER}, coalesce(l.read, 0) "
                "FROM products p LEFT JOIN lists l USING (store, id) "
                "WHERE p.store=? AND coalesce(l.read, 0)<?", (store, older_than),
            ).fetchall()  # fmt: skip
        rows.sort(key=lambda r: (place.get(r[0], len(place)), r[3], r[4]))
        return [{"id": r[0], "name": r[1], "category": r[2]} for r in rows]

    def _products(self, where: str, values: list[Any], order: str, most: int) -> list[dict]:
        with self._open() as db:
            rows = db.execute(
                f"SELECT {_COLUMNS}, l.text, l.gluten_free, l.read FROM products p "
                f"LEFT JOIN lists l USING (store, id) WHERE {where} ORDER BY {order} LIMIT ?",
                (*values, most),
            ).fetchall()
        return [_as_product(r) for r in rows]

    def links(self, store: str, ids: list[str]) -> dict[str, str]:
        """Where the stores have the pictures. Never sent to the app."""
        ids = ids[:200]
        with self._open() as db:
            return dict(db.execute(
                "SELECT id, image FROM products WHERE image IS NOT NULL AND store=? AND id IN "
                f"({', '.join('?' * len(ids))})", (store, *ids),
            ))  # fmt: skip

    def get(self, store: str, ids: list[str]) -> dict[str, dict[str, Any]]:
        """These products, by their number."""
        ids = ids[:200]
        found = self._products(
            f"p.store=? AND p.id IN ({', '.join('?' * len(ids))})", [store, *ids], "p.id", 200
        )
        return {p["id"]: p for p in found}

    def fields_of(self, store: str, ids: Iterable[str]) -> dict[str, list[str]]:
        """The fields that these products stand under. Those it does not know are left out."""
        ids, found = list(ids), {}
        with self._open() as db:
            for n in range(0, len(ids), 500):
                some = ids[n : n + 500]
                found |= dict(db.execute(
                    "SELECT id, fields FROM products WHERE store=? AND id IN "
                    f"({', '.join('?' * len(some))})", (store, *some),
                ))  # fmt: skip
        return {pid: (keys or "").split() for pid, keys in found.items()}

    def in_fields(self, store: str, wanted: Iterable[str], most: int = 4000) -> list[dict]:
        """The products of one store that stand under any of these fields, offers first."""
        wanted = list(wanted)
        if not wanted or time.time() - self.fetched().get(store, 0) >= SHOWN:
            return []
        under = " OR ".join(["instr(p.fields, ?)"] * len(wanted))
        found = self._products(
            f"p.store=? AND ({under})", [store, *(f" {f} " for f in wanted)],
            f"NOT {_OFFER}, p.available DESC, p.name, p.id", most,
        )  # fmt: skip
        with self._open() as db:
            told = dict(db.execute("SELECT id, fields FROM products WHERE store=?", (store,)))
        return [{**p, "fields": told.get(p["id"]) or " "} for p in found]

    def find(
        self,
        stores: list[str],
        words: Sequence[Sequence[str]] = (),
        section: str | None = None,
        offers: bool = False,
        most: int = 500,
        bulk: bool = False,
    ) -> list[dict[str, Any]]:
        """Products with every one of the words, in one of its forms, also inside a longer word.

        ``offers``: only what is on offer. ``bulk``: only what is cheaper when you buy more."""
        now = time.time()
        stores = [s for s, at in self.fetched().items() if s in stores and now - at < SHOWN]
        if not stores:
            return []
        where, values = [f"p.store IN ({', '.join('?' * len(stores))})"], list(stores)
        for forms in words:
            # A short word must begin or end one: "øl" is in "specialøl", but not in "pølser".
            parts = [
                part for f in map(_searched, forms)
                for part in ([f.strip()] if len(f) > 5 else [f[:-1], f[1:]])
            ]  # fmt: skip
            where.append("(" + " OR ".join(["instr(p.words, ?)"] * len(parts)) + ")")
            values += parts
        if section:
            where.append("p.section=?")
            values.append(section)
        if offers:
            where.append(f"{_OFFER} AND coalesce(substr(p.offer_until,1,10), ?)>=?")
            values += [_day()] * 2
        if bulk:
            where.append(_BULK)
        if not words:
            order = f"NOT {_OFFER}, p.available DESC, p.name, p.id"
            return self._products(" AND ".join(where), values, order, most)
        first = _searched(words[0][0])[:-1]
        # The word at the start of the name, then as a word of its own, then anywhere.
        order = (
            "CASE instr(p.words, ?) WHEN 1 THEN 0 WHEN 0 THEN 2 ELSE 1 END, "
            f"p.available DESC, NOT {_OFFER}, length(p.name), p.id"
        )
        return self._products(" AND ".join(where), [*values, first], order, most)


def _fields(*product: str | None) -> str:
    name, size, brand, category, place = product
    found = fields.fields_of(name or "", f"{size or ''} {brand or ''}", category, place)
    return f" {' '.join(found)} "


def on_offer(p: dict[str, Any]) -> bool:
    """The same as ``_OFFER``: a lower price for buying more is no offer."""
    return bool(p["offer_text"] and not (p["store"] == "nemlig" and p["before_price"] is None))


def _as_product(row: tuple) -> dict[str, Any]:
    p = dict(zip(_SHOWN, row, strict=False))
    p["available"] = bool(p["available"])
    p["labels"] = json.loads(p["labels"])
    if p["offer_until"] and p["offer_until"][:10] < _day():  # the offer ended since last night
        p.update(offer_text=None, offer_until=None, price=p["before_price"] or p["price"])
        p["before_price"] = None
    text, free, read = row[len(_SHOWN) :]
    return p if read is None else _with_list(p, List(text, bool(free), read))


def _with_list(p: dict[str, Any], found: List) -> dict[str, Any]:
    fresh = time.time() - found.read < FRESH
    if fresh or list_finding(found.text, found.gluten_free) == Finding.GLUTEN:
        p["declaration"] = found.text
        if found.gluten_free:
            p["labels"].append("Glutenfri")
    if fresh:
        p["checked"] = datetime.fromtimestamp(found.read, UTC).isoformat()
    return p


# Reading the stores' answers ---------------------------------------------------------------
# Each gives None for a product without a price, and raises on another shape than we know.


def _kr(ore: Any) -> str | None:
    return None if ore is None else f"{Decimal(int(ore)) / 100:.2f}"


def _money(value: Any) -> str | None:
    try:
        return None if value is None or isinstance(value, bool) else f"{Decimal(str(value)):.2f}"
    except InvalidOperation:
        return None


def _said(amount: str) -> str:
    return amount.replace(".", ",").removesuffix(",00")


def _https(link: Any) -> str | None:
    return link if isinstance(link, str) and link.startswith("https://") else None


def from_rema(hit: dict[str, Any], department: str, today: str | None = None) -> Product | None:
    today = today or _day()
    prices = [p for p in hit.get("prices") or [] if isinstance(p, dict)]
    now = next(
        (n for n, p in enumerate(prices)
         if str(p.get("starting_at") or "")[:10] <= today <= str(p.get("ending_at") or "9")[:10]),
        None,
    )  # fmt: skip
    if now is None or (price := _money(prices[now].get("price"))) is None:
        return None
    period = prices[now]
    size, _, brand = str(hit.get("underline") or "").partition(" / ")
    labels = [x for x in hit.get("labels") or [] if isinstance(x, dict) and x.get("name")]
    text = before = until = None
    if period.get("is_campaign"):
        text = "Avisvare" if any(x.get("id") == 9001 for x in labels) else "Tilbud"
        most, over = period.get("max_quantity"), _money(period.get("price_over_max_quantity"))
        if most and over:
            text += f", maks {int(most)} stk. (derefter {_said(over)} kr)"
        later = next((p for p in prices[now + 1 :] if not p.get("is_campaign")), {})
        before = _money(later.get("price"))
        if before is not None and Decimal(before) <= Decimal(price):
            before = None
        until = str(period.get("ending_at") or "")[:10] or None
    pictures = [i for i in hit.get("images") or [] if isinstance(i, dict)]
    return Product(
        "rema1000", str(hit["id"]), str(hit["name"]), price, brand.strip() or None,
        size.strip() or None, before, text, until, department,
        _https(pictures[0].get("medium")) if pictures else None, True,
        tuple(str(x["name"]) for x in labels),
    )  # fmt: skip


_MULTI = re.compile(r"^(?:Mix )?\d+ stk\.")
_NUTS = "Tørret frugt og nødder"


def from_nemlig(p: dict[str, Any], aisle: str) -> Product | None:
    price, before = _kr(p.get("price")), _kr(p.get("priceOriginal"))
    if price is None:
        return None
    if before is not None and Decimal(before) <= Decimal(price):
        before = None
    lines = [str(x.get("text") or "") for x in p.get("campaignLines") or []]
    text = next((x for x in lines if _MULTI.match(x)), None)
    text = text or (f"Tilbud, før {_said(before)} kr" if before else None)
    if text and p.get("labelMaxQuantity"):
        text += f" (max {int(p['labelMaxQuantity'])} stk.)"
    # Dried fruit and nuts lie under fresh fruit. They are not fresh, also for the gluten check.
    told = p.get("tracking") or {}
    shelves = [str(told.get(k) or "") for k in ("item_category2", "item_category3")]
    dried = "toerret" in shelves[0].lower()
    return Product(
        "nemlig", str(p["id"]), str(p["title"]), price, None, p.get("description") or None, before,
        text, None, _NUTS if dried else aisle, _https((p.get("image") or {}).get("source")),
        (p.get("availability") or {}).get("type") == "Available",
        tuple(str(c["text"]) for c in p.get("certificates") or [] if c.get("text")),
        " > ".join(filter(None, [aisle, *shelves])),
    )  # fmt: skip


def from_bilka(hit: dict[str, Any]) -> Product | None:
    """The price most of the stores ask: a few goods cost something else in some of them."""
    stores = [s for s in (hit.get("storeData") or {}).values() if s.get("price")]
    if not stores:
        return None
    asked = [int(s["price"]) for s in stores]
    price = max(sorted(set(asked)), key=asked.count)
    store = next(s for s in stores if int(s["price"]) == price)
    normal = int(hit.get("price") or 0)
    offer = store.get("offerDescription") or None
    before = _kr(normal) if offer and normal > price else None
    if offer == "Se Her":  # a leaflet offer with no text of its own
        offer = f"Tilbud, før {_said(before)} kr" if before else "Tilbud"
    path = [hit.get("deepestCategoryPath"), hit.get("productType")]
    marks = [a for a in hit.get("attributes") or [] if isinstance(a, dict)]
    return Product(
        "bilkatogo", str(hit["objectID"]), str(hit["name"]), _kr(price) or "",
        hit.get("brand") or None, hit.get("netcontent") or None, before, offer, None,
        " > ".join(str(x) for x in path if x) or None, _https(next(iter(hit.get("images") or []), None)),
        any(s.get("inStock") for s in stores),
        tuple(str(a["attributeName"]) for a in marks if a.get("attributeName")),
    )  # fmt: skip
