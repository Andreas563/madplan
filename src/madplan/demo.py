"""A fake handle-mcp with fixed sample data. No stores, no logins, nothing leaves the machine.

Used by the tests and by ``MADPLAN_STORE_MODE=demo``, so the app can be built and tried before
the real server is hosted. Prices are made up.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any

from .units import parse_size

STORES = ["nemlig", "bilkatogo", "rema1000"]
FEES = {"nemlig": {"levering": "35.00"}, "bilkatogo": {"levering": "49.00"}, "rema1000": {}}
CART_URLS = {
    "nemlig": "https://www.nemlig.com/basket",
    "bilkatogo": "https://www.bilkatogo.dk/kurv",
    "rema1000": "https://shop.rema1000.dk/",
}
STORE_FACTOR = {
    "nemlig": Decimal("1.00"),
    "bilkatogo": Decimal("1.04"),
    "rema1000": Decimal("0.97"),
}

OFFERS = [
    ("laksefilet 4 stk", "500 g", "59.00", "kød og fisk"),
    ("Kyllingebryst", "900 g", "65.00", "kød og fisk"),
    ("Hakket oksekød 8-12%", "500 g", "35.00", "kød og fisk"),
    ("Broccoli", "1 stk", "8.00", "frugt og grønt"),
    ("Gulerødder", "1 kg", "8.00", "frugt og grønt"),
    ("Hvedebrød toast", "500 g", "10.00", "brød og kager"),
    ("Røde linser", "500 g", "15.00", "kolonial"),
    ("Kartofler", "2 kg", "15.00", "frugt og grønt"),
]
# The normal price or the offer's own text, for some of them.
OFFERS += [
    ("ØKOLOGISKE GULE LØG 1 KG", "1 kg", "10.00", "frugt og grønt"),
    ("Ekstra jomfru olivenolie", "0,50 l / Glasflaske", "39.00", "kolonial"),
    ("Græsk yoghurt 10% med honning, valnødder og et drys kanel", "1 kg", "24.00", "mejeri og æg"),
    ("Skyr naturel", "1 kg", "20.00", "mejeri og æg"),
    ("Toiletpapir 3-lags uden parfume", "8 ruller", "25.00", "husholdning"),
    ("Køkkenrulle", "4 ruller", "20.00", "husholdning"),
    ("Opvasketabs all in one parfumefri", "40 stk", "35.00", "husholdning"),
    ("Stearinlys hvide", "10 stk", "20.00", "husholdning"),
    ("Flydende håndsæbe Den Blå Krans", "500 ml", "15.00", "pleje"),
    ("Shampoo sensitive", "250 ml", "20.00", "pleje"),
    ("Spegepølse glutenfri", "100 g", "12.00", "pålæg"),
    ("Hamburgerryg", "100 g", "10.00", "pålæg"),
]
BEFORE = {
    "laksefilet 4 stk": "89.00", "Kyllingebryst": "79.00", "Broccoli": "14.00",
    "Ekstra jomfru olivenolie": "65.00", "Toiletpapir 3-lags uden parfume": "40.00",
    "Opvasketabs all in one parfumefri": "60.00", "Shampoo sensitive": "30.00",
    "Græsk yoghurt 10% med honning, valnødder og et drys kanel": "36.00",
}  # fmt: skip
OFFER_TEXT = {"Skyr naturel": "2 for 30", "Flydende håndsæbe Den Blå Krans": "Mix 3 for 30"}

# Sizes we sell an item in, by its first word.
SIZES = {
    "kartofler": "2 kg", "gulerødder": "1 kg", "ris": "1 kg", "brune": "1 kg", "basmati": "1 kg",
    "jasmin": "1 kg", "hakkede": "400 g", "kikærter": "240 g", "kidneybønner": "240 g",
    "sorte": "240 g", "hvide": "240 g", "kokosmælk": "400 ml", "røde": "500 g", "æg": "10 stk",
    "laksefilet": "500 g", "torskefilet": "400 g", "sejfilet": "400 g", "rejer": "200 g",
    "hakket": "500 g", "kyllingebryst": "900 g", "kyllingeoverlår": "800 g", "glutenfri": "500 g",
    "glutenfrit": "500 g", "hytteost": "250 g", "creme": "200 ml", "madlavningsfløde": "250 ml",
    "yoghurt": "1000 ml", "letmælk": "1000 ml", "feta": "150 g", "parmesan": "100 g",
    "mozzarella": "150 g", "svinemørbrad": "600 g", "søde": "1 kg", "bagekartofler": "1500 g",
    "babyspinat": "100 g", "ærter": "450 g", "majs": "300 g", "champignon": "250 g",
    "risnudler": "250 g", "majstortillas": "8 stk", "quinoa": "500 g", "hummus": "200 g",
    "radiser": "150 g", "cherrytomater": "250 g", "cashewnødder": "150 g", "oliven": "200 g",
    "tamari": "150 ml", "pastinak": "500 g", "rødbeder": "750 g", "sukkerærter": "150 g",
    "risotto": "500 g", "makrel": "125 g", "ost": "300 g",
}  # fmt: skip

# Everyday goods with several products to choose from: name, brand, size, price, category.
GOODS = {
    "kaffe": [
        ("Mellemristet kaffe", "Merrild", "400 g", "49.00", "Kolonial > Kaffe"),
        ("Øko kaffe hele bønner", "Peter Larsen", "1 kg", "129.00", "Kolonial > Kaffe"),
        ("Kaffefiltre 1x4", "Melitta", "80 stk", "15.00", "Husholdning"),
    ],
    "mælk": [
        ("Letmælk 1,5% fedt", "Arla", "1 l", "12.50", "Mejeri"),
        ("Minimælk 0,4% fedt", "Arla", "1 l", "11.50", "Mejeri"),
        ("Kokosmælk", "Santa Maria", "400 ml", "14.00", "Kolonial"),
    ],
    "laktosefri mælk": [
        ("Laktosefri letmælk 1,5%", "Arla", "1 l", "18.50", "Mejeri"),
        ("Laktosefri minimælk 0,4%", "Arla", "1 l", "18.00", "Mejeri"),
    ],
    "toiletpapir": [
        ("Toiletpapir 3-lags", "Lambi", "9 ruller", "45.00", "Husholdning"),
        ("Toiletpapir ekstra blødt", "Neutral", "8 ruller", "49.00", "Husholdning"),
    ],
    "rugbrød": [
        ("Solsikkerugbrød", "Kohberg", "950 g", "22.00", "Brød"),
        ("Glutenfri rugbrød", "Schär", "350 g", "34.00", "Brød"),
    ],
    "øl": [
        ("Pilsner 4,6%", "Tuborg", "33 cl", "6.00", "Drikkevarer > Øl"),
        ("Hazy IPA 5,5%", "Mikkeller", "33 cl", "22.00", "Drikkevarer > Specialøl"),
    ],
    "glutenfri øl": [
        ("Pilsner glutenfri 4,6%", "Tuborg", "33 cl", "9.00", "Drikkevarer > Øl"),
        ("Pilsner glutenfri 4,6%", "Tuborg", "6 x 33 cl", "45.00", "Drikkevarer > Øl"),
        ("IPA glutenfri 5,0%", "Mikkeller", "33 cl", "24.00", "Drikkevarer > Specialøl"),
        ("Hvedeøl 5,0%", "Erdinger", "50 cl", "20.00", "Drikkevarer > Specialøl"),
    ],
    "daura": [("Estrella Damm 5,4%", "Daura", "33 cl", "15.00", "Drikkevarer > Specialøl")],
    "sodavand": [
        ("Cola", "Coca-Cola", "1,5 l", "22.00", "Drikkevarer > Sodavand"),
        ("Cola zero", "Coca-Cola", "1,5 l", "22.00", "Drikkevarer > Sodavand"),
        ("Squash", "Tuborg", "1,5 l", "20.00", "Drikkevarer > Sodavand"),
    ],
    "rødvin": [("Primitivo 14% rødvin", "Il Capolavoro", "75 cl", "59.00", "Drikkevarer > Rødvin")],
    "hvidvin": [
        ("Santa Rita 120", "Santa Rita", "75 cl", "49.00", "Drikkevarer > Hvidvin"),
        ("Riesling 11%", "Moselland", "75 cl", "55.00", "Drikkevarer > Hvidvin"),
    ],
    "rosevin": [("Côtes de Provence 13%", "Miraval", "75 cl", "99.00", "Drikkevarer > Rosevin")],
    "mousserende vin": [("Prosecco brut 11%", "Canti", "75 cl", "69.00", "Drikkevarer > Vin")],
}


def _goods(store: str, query: str) -> list[dict[str, Any]]:
    key = query.lower()
    if key not in GOODS:
        key = key.removeprefix("glutenfri ")
    key = key.removeprefix("arla ").replace("letmælk", "mælk")
    key = next((k for k, v in GOODS.items() if key == k or key in {g[0].lower() for g in v}), key)
    return [
        {"store": store, "id": f"{store}-{key}-{n}", "name": name, "brand": brand, "size": size,
         "price": str((Decimal(price) * STORE_FACTOR[store]).quantize(Decimal("0.01"))),
         "before_price": "30.00" if name == "Cola" else None,
         "offer_text": "Tilbud" if name == "Cola" else None,
         "category": category, "available": True}
        for n, (name, brand, size, price, category) in enumerate(GOODS.get(key, []))
    ]  # fmt: skip


def _price(name: str, store: str) -> Decimal:
    digest = int(hashlib.sha256(name.lower().encode()).hexdigest()[:6], 16)
    base = Decimal(8 + digest % 40)
    return (base * STORE_FACTOR[store]).quantize(Decimal("0.01"))


def _split(item: str) -> tuple[str, float | None, str | None]:
    parts = item.rsplit(" ", 2)
    if len(parts) == 3 and parts[2] in ("g", "ml", "stk"):
        return parts[0], float(parts[1]), parts[2]
    return item, None, None


class DemoGateway:
    def __init__(self) -> None:
        self.carts: dict[str, dict[str, int]] = {s: {} for s in STORES}
        self.products: dict[str, dict[str, Any]] = {}
        self.changing = False  # an order placed at nemlig is being changed
        self.short: dict[str, int] = {}  # sold out in the cart at nemlig: {id: how many are left}
        self.orders: dict[str, list[dict[str, Any]]] = {s: [] for s in STORES}  # tests add some

    async def aclose(self) -> None:
        return None

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        handler = getattr(self, f"_{tool}", None)
        if handler is None:
            raise NotImplementedError(tool)
        return handler(**arguments)

    def _get_orders(self, store: str, limit: int = 10) -> dict[str, Any]:
        return {"orders": self.orders.get(store, [])[:limit]}

    def _list_offers(self, stores=None, category=None, limit=None, offset=None):
        out: dict[str, Any] = {}
        for s in stores or STORES:
            out[s] = [
                {"store": s, "id": f"{s}-offer-{n}", "name": name, "size": size,
                 "price": str((Decimal(price) * STORE_FACTOR[s]).quantize(Decimal("0.01"))),
                 "before_price": str((Decimal(BEFORE[name]) * STORE_FACTOR[s]).quantize(
                     Decimal("0.01"))) if name in BEFORE else None,
                 "offer_text": OFFER_TEXT.get(name, "Tilbud"), "category": cat, "available": True}
                for n, (name, size, price, cat) in enumerate(OFFERS)
                if category is None or cat == category
            ]  # fmt: skip
        return out

    def _product(self, store: str, name: str, suffix: str = "") -> dict[str, Any]:
        key = name.split()[0].lower()
        size = SIZES.get(key, "1 stk")
        pid = f"{store}-{hashlib.sha1((name + suffix).lower().encode()).hexdigest()[:8]}"
        product = {
            "id": pid, "name": (name + suffix).strip().capitalize(), "size": size,
            "price": str(_price(name + suffix, store)), "category": None, "available": True,
        }  # fmt: skip
        self.products[pid] = product
        return product

    def _search_products(self, query, stores=None, limit=10, **_):
        out = {}
        for s in stores or STORES:
            out[s] = _goods(s, query) or [self._product(s, query)]
            self.products.update({p["id"]: p for p in out[s]})
        return out

    def _compare_basket(self, items, stores=None, images=False):
        quotes: dict[str, Any] = {}
        for s in stores or STORES:
            lines, missing = [], []
            for item in items:
                name, amount, unit = _split(item)
                if s == "rema1000" and ("tamari" in name or "majstortillas" in name):
                    missing.append(item)  # sold out in this demo store
                    continue
                p = self._product(s, name)
                size = parse_size(p["size"])
                qty = 1
                if amount and size and size[1] == unit:
                    qty = max(1, -(-int(amount) // int(size[0])))
                total = Decimal(p["price"]) * qty
                cand = {**p, "quantity": qty, "line_total": str(total), "suggested": True}
                lines.append({
                    "item": item, "quantity": qty, "product": p, "line_total": str(total),
                    "sure": True, "candidates": [cand],
                })  # fmt: skip
            products_total = sum((Decimal(ln["line_total"]) for ln in lines), Decimal(0))
            fees = FEES[s]
            quotes[s] = {
                "store": s, "lines": lines, "missing": missing,
                "products_total": str(products_total), "fees": fees,
                "total": str(products_total + sum((Decimal(v) for v in fees.values()), Decimal(0))),
                "minimum_order": "300.00" if s != "rema1000" else None,
                "minimum_met": None, "notes": [],
                "delivery_mode": "pickup" if s == "rema1000" else "home",
                "unknown_fee": "pakkegebyr" if s == "rema1000" else None,
            }  # fmt: skip
        return {"stores": quotes, "cheapest": None, "summary": "Demo-data."}

    def _cart(self, store: str) -> dict[str, Any]:
        lines = []
        for pid, qty in self.carts[store].items():
            price = Decimal(self.products.get(pid, {}).get("price", "10.00"))
            lines.append({"product_id": pid, "name": self.products.get(pid, {}).get("name", pid),
                          "quantity": qty, "line_total": str(price * qty)})  # fmt: skip
        total = sum((Decimal(ln["line_total"]) for ln in lines), Decimal(0))
        return {"store": store, "lines": lines, "total": str(total), "url": CART_URLS[store]}

    def _get_cart(self, store=None):
        return self._cart(store)

    def _set_cart_quantities(self, store, items):
        results = []
        for pid, qty in items.items():
            if qty == 0:
                self.carts[store].pop(pid, None)
            else:
                self.carts[store][pid] = qty
            results.append({"product_id": pid, "requested": qty, "applied": qty, "ok": True})
        return {"results": results, "cart": self._cart(store)}

    def _get_cart_short(self):
        lines = [
            {"product_id": pid, "left": left}
            for pid, left in self.short.items()
            if self.carts["nemlig"].get(pid, 0) > left
        ]
        return {"lines": lines, "order": self.changing}

    def _clear_nemlig_cart(self):
        self.carts["nemlig"] = {}
        return {"cleared": True}

    def _get_delivery_info(self, store):
        return {"store": store, "delivery_mode": "pickup" if store == "rema1000" else "home"}
