"""The icon beside a drink: from what the server knows it is, else from its name. Names and shelves
as REMA 1000, nemlig and BilkaToGo write them. An icon says nothing about gluten."""

import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from madplan import drink_words, drinks
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.drink_words import look
from madplan.groceries import GroceryBook
from madplan.offers import parse_offers
from madplan.offers_tab import Section, view
from madplan.profile import Profile

WEB = Path(drink_words.__file__).parent / "web"
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


@pytest.mark.parametrize(
    ("kind", "product"),
    [
        ("beer", ("Hazy IPA 5,5%", "33 cl Mikkeller", "Drikkevarer > Specialøl")),
        ("beer", ("Harboe Pilsner", "6 x 0,33 l / Harboe", "Drikke")),
        ("soda", ("FAXE KONDI", "1.5 LTR. 0 KCAL", "Drikkevarer > Sodavand, vand, smoothies m.v.")),
        ("cola", ("Coca-Cola Zero", "1,5 l", "Drikke")),
        ("cola", ("Pepsi Max", "1,5 l", "Drikke")),
        ("water", ("Danskvand m. citrus", "1,5 l", "Drikke")),
        ("juice", ("ÆBLEJUICE", "1 LTR. REMA 1000", "Drikkevarer > Juice m.v.")),
        ("juice", ("ØRSKOV FRUGT", "1 LTR. ÆBLEMOST INGRID MARIE", "Drikkevarer > Saft m.v.")),
        ("cordial", ("HINDBÆR/APPELSIN", "1 LTR. REMA 1000", "Drikkevarer > Saft m.v.")),
        ("cordial", ("Blandet saft", "1 l / First Price", "Drikke")),
        ("red", ("Lu´Li Appassite", "Italien / Puglia / 2024 / 0,75 l / rødvin", "VIN")),
        ("red", ("EL SENVINO 13%", "37.5 CL. TEMPRANILLO MERLOT", "Drikkevarer > Rødvin")),
        ("red", ("Barbera d'Asti", "75 cl", "Drikkevarer > Vin > Rødvin > Italien > Rødvin")),
        ("white", ("Santa Rita 120", "75 CL.", "Drikkevarer > Hvidvin")),
        # Sold as rosé, though both grapes are dark.
        ("rose", ("Grenache-Merlot", "75 cl", "Drikkevarer > Vin > Rosé > Frankrig > Rosé")),
        ("rose", ("White Zinfandel", "75 cl", "Drikkevarer > Vin > Rosé > USA > Rosé")),
        ("bubbles", ("Asti", "75 cl Canti", "Drikkevarer > Mousserende vin")),
        ("bubbles", ("Moët & Chandon Impérial Brut", "Frankrig / Champagne / 0,75 l", "VIN")),
        ("cider", ("Somersby Apple", "0,33 l", "Drikke")),
        ("energy", ("Red Bull", "0,25 l", "Drikke")),
        # Port may be white, and the shelf does not say. Food is not a drink.
        (None, ("Statement Tawny", "Portugal / Douro / 0,75 l / portvin", "VIN")),
        (None, ("Hvidvinseddike", "250 ml", "Kolonial > Eddike & balsamico > Hvidvinseddike")),
        (None, ("Sennep m. øl", "200 g", "Kolonial > Sennep")),
        (None, ("Muslinger i hvidvin", "450 g", "Fisk & skaldyr")),
    ],
)
def test_the_server_knows_what_a_drink_looks_like(kind, product):
    assert look(*product) == kind


def test_a_red_wine_from_asti_is_not_among_the_bubbles():
    drink = drinks.describe("Barbera d'Asti", "75 cl", "Drikkevarer > Vin > Rødvin > Rødvin")
    assert drinks.find_group("rodvin", Profile()).holds(drink)
    assert not drinks.find_group("bobler", Profile()).holds(drink)


def icons(goods):
    """goodsIconName for each (name, aisle, drink)."""
    script = (
        f"{(WEB / 'icons.js').read_text()}\n"
        f"console.log(JSON.stringify({json.dumps(goods)}.map((g) => goodsIconName(...g))))"
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@needs_node
def test_every_kind_of_drink_has_its_own_icon():
    kinds = get_args(drink_words.Look)
    found = dict(
        zip(kinds, icons([("Santa Rita 120", "drikkevarer", k) for k in kinds]), strict=True)
    )
    assert len(set(found.values())) == len(kinds) and "wine" not in found.values()
    assert found["red"] == "red-wine" and found["white"] == "white-wine"
    assert found["cola"] == "soda" and found["cordial"] == "syrup"
    drawn = re.search(r"GOODS_ICONS = `([^`]+)`", (WEB / "icons.js").read_text())[1].split()
    assert {*found.values(), "wine"} <= set(drawn)
    # As many rows in the picture as the stylesheet says, or every icon is off.
    columns = int(re.search(r"GOODS_COLUMNS = (\d+)", (WEB / "icons.js").read_text())[1])
    rows = -(-len(drawn) // columns)
    assert f"/ {columns}00% {rows}00% " in (WEB / "app.css").read_text()
    # A kind it does not know, or an old good without one: from the name.
    assert icons([("Merlot", "", "constructor"), ("Merlot",)]) == ["red-wine"] * 2


@needs_node
@pytest.mark.parametrize(
    ("icon", "names"),
    [
        ("red-wine", [
            "Rødvin", "Cabernet Sauvignon", "Merlot", "Syrah", "Shiraz", "Malbec", "Ripasso",
            "Amarone della Valpolicella", "Barolo", "Pinot Noir", "Cabernet Franc", "Bourgogne rouge",
            "Barbera d'Asti", "Cabernet Sauvignon/Merlot",
        ]),
        ("white-wine", [
            "Hvidvin", "Chardonnay", "Riesling", "Sauvignon Blanc", "Pinot Grigio", "Pinot Gris",
            "Pinot Blanc", "Chablis", "Chenin Blanc", "Grüner Veltliner", "Gewürztraminer",
            "Bourgogne blanc", "Tempranillo blanco", "Pinot Noir Blanc de Noirs",
        ]),
        ("rose-wine", ["Rosévin", "Rosevin", "Pinot Noir Rosé", "Rosato", "White Zinfandel"]),
        # Never a guess: no colour, or two.
        ("wine", [
            "Vin", "Portvin", "Rioja", "Bourgogne", "Sauvignon", "Pinot", "Gløgg",
            "Cabernet Sauvignon, Sauvignon Blanc", "Merlot Chardonnay",
        ]),
        ("bottle-with-popping-cork", ["Champagne", "Prosecco rosé", "Cava", "Bobler", "Crémant"]),
        ("beer-mug", ["Glutenfri øl", "Pilsner"]),
        ("cider", ["Somersby", "Pærecider", "Æblecider"]),
        ("energy", ["Energidrik", "Red Bull"]),
        ("soda", ["Cola", "Pepsi Max"]),
        ("fizz", ["Sodavand", "Faxe Kondi"]),
        ("water", ["Danskvand"]),
        ("juice", ["Appelsinjuice", "Æblenektar"]),
        ("syrup", ["Blandet saft", "Hyldeblomstdrik"]),
        # Not wine at all.
        ("vinegar", ["Hvidvinseddike", "Rødvinseddike", "Æblecidereddike"]),
        ("candy", ["Vingummi"]),
    ],
)  # fmt: skip
def test_a_name_alone_gives_the_right_icon(icon, names):
    assert dict(zip(names, icons([(n,) for n in names]), strict=True)) == dict.fromkeys(names, icon)


@needs_node
def test_the_shelf_gives_the_colour_when_the_name_does_not():
    assert icons([
        ("Santa Rita 120", "Drikkevarer > Hvidvin"), ("Santa Rita 120", "Drikkevarer > Rødvin"),
        ("Santa Rita 120", "VIN"), ("Santa Rita 120", "Drikkevarer > Alkoholfri øl/vin"),
    ]) == ["white-wine", "red-wine", "wine", "beverage-box"]  # fmt: skip


@pytest.fixture
def app(tmp_path):
    made = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(made, headers={"Authorization": "Bearer t"}) as c:
        yield c


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def test_the_kind_follows_the_good_to_the_list(app):
    ok(app.post("/plans", json={"seed": 1, "week_start": date.today().isoformat()}))
    found = ok(app.get("/groceries/drinks/hvidvin", params={"store": "nemlig"}))["products"]
    wine = next(p for p in found if "Santa Rita" in p["title"])
    assert wine["drink"] == "white"
    hits = ok(app.get("/groceries/search", params={"q": "hvidvin"}))["products"]
    assert {h["drink"] for h in hits} == {"white"}

    chosen = {k: wine[k] for k in ("store", "id", "name", "size", "brand", "category")}
    body = {"name": wine["good"], "query": wine["query"], "product": chosen}
    answer = ok(app.post("/groceries", json={**body, "drink": "white"}))
    item = next(i for i in answer["items"] if i["name"] == wine["good"])
    assert item["drink"] == "white" and answer["regulars"][0]["drink"] == "white"
    # Bought again by name: still known. Another product: what that one is.
    assert ok(app.post("/groceries", json={"name": wine["good"]}))["items"][0]["drink"] == "white"
    change = ok(app.patch(f"/groceries/{item['id']}", json={"product": chosen, "drink": "red"}))
    assert change["items"][0]["drink"] == change["regulars"][0]["drink"] == "red"
    # Only the kinds we know.
    assert app.post("/groceries", json={**body, "drink": "glutenfri"}).status_code == 422


def test_a_list_from_before_still_opens():
    old = {"id": "a", "name": "Merlot", "query": "merlot", "quantity": 1, "pins": {}}
    book = GroceryBook.model_validate({"weeks": {"2026-12-21": [old]}, "regulars": [old]})
    assert book.weeks["2026-12-21"][0].drink is None and book.regulars[0].drink is None


def test_the_kind_changes_nothing_in_the_gluten_check(app):
    beer = {"store": "nemlig", "id": "1", "name": "Pilsner 4,6%", "category": "Drikkevarer > Øl"}
    res = app.post("/groceries", json={"name": "Pilsner", "product": beer, "drink": "red"})
    assert res.status_code == 422


def test_an_offer_knows_its_drink():
    raw = [
        {"id": "1", "name": "Santa Rita 120", "price": "40", "category": "Drikkevarer > Rødvin"},
        {"id": "2", "name": "Laks i hvidvin", "price": "40", "category": "Fisk"},
    ]
    products = parse_offers({"rema1000": raw}, Profile())[0]
    assert [view(o, Section.OTHER).drink for o in products] == ["red", None]
