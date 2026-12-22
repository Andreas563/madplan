"""The long list, the everyday goods on offer and the icons. Always against the demo store."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from madplan import everyday
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.groceries import Grocery, Pin, Regular, not_food, rate_name
from madplan.offers import parse_offers
from madplan.profile import Member, Profile

WEB = Path(everyday.__file__).parent / "web"
ALL = [g for goods in everyday.GROUPS.values() for g in goods]


def offers(*products, profile=None, store="nemlig"):
    raw = [
        {"id": p["name"], "price": "20", "before_price": "25", "aisle": "kolonial", **p}
        for p in products
    ]
    return parse_offers({store: raw}, profile or Profile())[0]


def suggest(*products, profile=None, items=(), regulars=(), plan=()):
    profile = profile or Profile()
    found = offers(*products, profile=profile)
    return everyday.suggest(found, profile, list(items), list(regulars), list(plan))


def with_choices(**choices):
    return Profile(members=[Member(name="A", **choices)])


# The list -----------------------------------------------------------------------------------


def test_nothing_on_the_list_has_gluten():
    assert [g for g in ALL if (v := rate_name(g, Profile())) and v.status == "contains"] == []


def test_the_list_is_long_and_has_each_good_once():
    assert len(ALL) > 150
    assert len({g.casefold() for g in ALL}) == len(ALL)


def test_goods_for_the_home_are_not_checked_as_food():
    for name in ("Husholdning", "Personlig pleje"):
        assert [g for g in everyday.GROUPS[name] if not not_food(g)] == []
    for name in ("Mejeri og æg", "Brød og morgenmad", "Kolonial", "Drikke", "Slik og snacks"):
        assert [g for g in everyday.GROUPS[name] if not_food(g)] == []


def test_the_list_leaves_out_an_allergen():
    names = {g for group in everyday.groups(with_choices(allergies=["mælk"])) for g in group.goods}
    assert not names & {"Letmælk", "Smør", "Skiveost"}
    assert "Æg" in names


# Offers -------------------------------------------------------------------------------------


def test_only_known_goods_are_suggested():
    found = suggest(
        {"name": "Sukker"}, {"name": "Creme fraiche dressing"}, {"name": "Trylledrik 3000"}
    )
    assert [o.good for o in found] == ["Sukker"]


def test_gluten_is_never_suggested():
    assert suggest({"name": "Hvedemel"}, {"name": "Rugbrød"}, {"name": "Spaghetti"}) == []


@pytest.mark.parametrize("name", ["Boller", "Havregryn", "Knækbrød", "Pasta penne"])
def test_goods_that_must_be_labelled_are_not_suggested_without_it(name):
    assert suggest({"name": name}) == []


def test_what_the_store_leaves_open_is_marked():
    (coffee,) = suggest({"name": "Formalet kaffe", "aisle": "drikkevarer"})
    assert coffee.good == "Kaffe" and coffee.gluten.status == "uncertain"


def test_the_households_allergens_are_not_suggested():
    butter = {"name": "Smør", "aisle": "mejeri og æg"}
    assert len(suggest(butter)) == 1
    assert suggest(butter, profile=with_choices(allergies=["mælk"])) == []
    assert suggest(butter, profile=with_choices(avoids=["mælk"])) == []


def test_soap_needs_an_allergy_label():
    soap = {"name": "Håndsæbe", "aisle": "pleje"}
    assert suggest(soap) == []
    assert suggest({**soap, "brand": "Neutral"})[0].allergy == "Mærke: Neutral"
    assert suggest({**soap, "name": "Håndsæbe uden parfume"})[0].allergy == "Uden parfume"


def test_sold_out_and_blocked_products_are_not_suggested():
    assert suggest({"name": "Sukker", "available": False}) == []
    assert suggest({"name": "Sukker"}, profile=Profile(blocked_products=["nemlig:Sukker"])) == []


def test_what_they_already_get_is_not_suggested():
    sugar = {"name": "Sukker"}
    assert suggest(sugar, items=[Grocery(name="Sukker", query="sukker")]) == []
    pinned = Grocery(name="Det søde", query="xyz", pins={"nemlig": Pin(id="Sukker", name="S")})
    assert suggest(sugar, items=[pinned]) == []
    line = SimpleNamespace(name="sukker")
    assert suggest(sugar, plan=[line]) == []


def test_what_they_have_bought_before_is_first():
    found = suggest(
        {"name": "Sukker", "price": "5"}, {"name": "Rapsolie"},
        regulars=[Regular(name="Olie", query="rapsolie")],
    )  # fmt: skip
    assert [(o.good, o.regular) for o in found] == [("Olie", True), ("Sukker", False)]


def test_one_offer_for_each_good_the_largest_saving():
    (found,) = suggest({"name": "Sukker"}, {"name": "Sukker", "id": "2", "price": "10"})
    assert found.id == "2"


# The app ------------------------------------------------------------------------------------


def test_the_app_can_fetch_them(tmp_path):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    with TestClient(create_app(settings, DemoGateway())) as c:
        assert c.get("/groceries/offers").status_code == 401
        assert c.get("/groceries/everyday").status_code == 401
        c.headers["Authorization"] = "Bearer t"
        assert len(c.get("/groceries/everyday").json()) == len(everyday.GROUPS)
        found = c.get("/groceries/offers").json()["offers"]
        assert found and all(o["gluten"]["status"] != "contains" for o in found)
        first = found[0]
        c.post("/groceries", json={
            "name": first["title"], "product": {k: first[k] for k in ("store", "id", "name")},
        })  # fmt: skip
        again = c.get("/groceries/offers").json()["offers"]
        assert first["id"] not in {o["id"] for o in again}


def test_the_icons_are_part_of_the_app():
    text = (WEB / "icons.js").read_text()
    icons = re.search(r"GOODS_ICONS = `([^`]+)`", text)[1].split()
    assert len(icons) == len(set(icons))
    used = set(re.findall(r'^  \["([\w-]+)", ', text, re.MULTILINE)) | {"basket"}
    assert used <= set(icons)
    # Nothing that looks like an approval, or like a claim about gluten.
    assert not [i for i in icons if re.search(r"check|shield|sheaf|prohibited|heart|^star", i)]
    size = (WEB / "icons/goods.webp").read_bytes()
    assert size[:4] == b"RIFF" and size[8:12] == b"WEBP"
    assert "Copyright (c) Microsoft Corporation" in (WEB / "icons/LICENSES.txt").read_text()
    for name in ("icons.js", "icons/goods.webp"):
        assert f'"/app/{name}"' in (WEB / "sw.js").read_text()


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_every_good_on_the_list_has_an_icon_of_its_kind():
    script = f"{(WEB / 'icons.js').read_text()}\nconsole.log(JSON.stringify({json.dumps(ALL)}.map((n) => goodsIconName(n))))"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    icon = dict(zip(ALL, json.loads(out.stdout), strict=True))
    assert [g for g, i in icon.items() if i == "basket"] == []
    assert icon["Plantedrik"] == "plantmilk" and icon["Glutenfrit rugbrød"] == "bread"
    assert icon["Opvasketabs"] == "dishtabs" and icon["Tun"] == "canned-food"
