"""Another product chosen for a line in the shopping, for now or from now on."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from madplan import basket
from madplan import favourites as fav
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Favourite, Pin, Profile
from madplan.storage import Storage

from .test_favourites import choose, home, make_plan, ok, pick, product

DRY = product("Glutenfri pasta penne", "dry", "10", "Barilla", offer_text="Tilbud")
FRESH = product("Frisk pasta glutenfri", "fresh", "35", "Dava")
WHEAT = product("Frisk pasta af hvede", "wheat", "20", "Dava")


def remembered(line, chosen, *before, store="nemlig"):
    return home(*fav.remember(list(before), line, store, chosen))


# The rules --------------------------------------------------------------------------------------


def test_what_they_remember_goes_before_an_offer():
    assert choose("glutenfri pasta 500 g", [DRY, FRESH], home()).product.id == "dry"
    line = choose("glutenfri pasta 500 g", [DRY, FRESH], remembered("glutenfri pasta", FRESH))
    assert line.product.id == "fresh" and line.favourite and line.favourite_note is None


@pytest.mark.parametrize("gone", [[], [{**FRESH, "available": False}]])
def test_sold_out_takes_another_that_is_gluten_free_and_says_so(gone):
    profile = remembered("glutenfri pasta", FRESH)
    line = choose("glutenfri pasta 500 g", [WHEAT, DRY, *gone], profile)
    assert line.product.id == "dry" and line.status == "ok"
    assert "Jeres valg, Frisk pasta" in line.favourite_note
    assert choose("glutenfri pasta 500 g", [WHEAT, *gone], profile).product is None


def test_a_remembered_product_that_gets_gluten_is_not_bought():
    wheat = "Ingredienser: HVEDEMEL, vand, æg."
    changed = {**FRESH, "name": "Frisk pasta", "declaration": wheat}
    profile = remembered("glutenfri pasta", FRESH)
    for products in ([changed, DRY], [{**FRESH, "name": WHEAT["name"]}, DRY]):
        line = choose("glutenfri pasta 500 g", products, profile)
        assert line.product.id == "dry" and "passer ikke" in line.favourite_note
    line = choose("glutenfri pasta 500 g", [{**FRESH, "declaration": wheat}, DRY], profile)
    assert line.status == "tjek"  # marked gluten-free, but the list names wheat


def test_a_choice_for_onions_is_not_for_red_onions():
    onion = product("Løg i net", "net", "9", "Gartneriet")
    red = product("Rødløg", "red", "12", "Gartneriet")
    profile = remembered("løg", onion)
    assert fav.wish_for("løg", profile) and fav.wish_for("rødløg", profile) is None
    assert fav.standing(fav.wish_for("løg", profile), "rema1000", red) == fav.Standing.ALLOWED


def test_each_store_keeps_its_own_choice():
    first = fav.remember([], "glutenfri pasta", "nemlig", FRESH)
    both = fav.remember(first, "glutenfri pasta", "rema1000", {**DRY, "id": "r"})
    assert len(both) == 1 and {s: p.id for s, p in both[0].pins.items()} == {
        "nemlig": "fresh", "rema1000": "r"}  # fmt: skip
    new = fav.remember(first, "glutenfri pasta", "nemlig", DRY)
    assert len(new) == 1 and new[0].brand == "Barilla" and new[0].pins["nemlig"].id == "dry"
    milk = Favourite(good="mælk", name="Arla mælk", brand="Arla")  # any milk from Arla
    kept = fav.remember([milk], "letmælk", "nemlig", product("Letmælk", "n", brand="Naturli"))
    assert len(kept) == 1 and kept[0].brand == "Arla" and kept[0].pins["nemlig"].id == "n"


def test_every_line_can_be_remembered():
    for name in ("økologisk mælk", "hele kaffebønner", "røde linser", "hakket oksekød 8-12%",
                 "makrel i tomat", "æg", "majs"):  # fmt: skip
        profile = remembered(name, product("Noget andet", "x"))
        assert fav.wish_for(name, profile).pin("nemlig").id == "x", name


def test_only_this_time_goes_before_the_favourite_and_is_never_saved():
    profile = remembered("glutenfri pasta", FRESH)
    profile.picks = {"glutenfri pasta": {"nemlig": Pin(id="dry", name=DRY["name"])}}
    line = choose("glutenfri pasta 500 g", [DRY, FRESH], profile)
    assert line.product.id == "dry" and line.picked and not line.favourite
    line = choose("glutenfri pasta 500 g", [FRESH], profile)
    assert line.product.id == "fresh" and line.favourite and "penne" in line.favourite_note.lower()
    assert "picks" not in profile.model_dump() and "picks" not in profile.model_dump_json()


def test_a_remembered_everyday_good_that_is_sold_out_is_told():
    lambi, other = product("Kaffe mørk", "a", "50", "X"), product("Kaffe lys", "b", "40", "Y")
    line = pick("kaffe", [other], remembered("kaffe", lambi))
    assert line.product.id == "b" and "Jeres valg" in line.favourite_note


def test_the_product_is_searched_for_when_the_brand_has_another():
    class Store:
        async def call(self, tool, arguments):
            found = [FRESH] if arguments["query"] == FRESH["name"] else []
            return {"nemlig": found}

    other = product("Pasta glutenfri", "other", "9", "Dava")
    wish = fav.wish_for("glutenfri pasta", remembered("glutenfri pasta", FRESH))
    products = [other]
    asyncio.run(basket.find_favourite(Store(), wish, "nemlig", products, None))
    assert [p["id"] for p in products] == ["other", "fresh"]


# Through the app --------------------------------------------------------------------------------


@pytest.fixture
def gw():
    return DemoGateway()


@pytest.fixture
def world(tmp_path, gw):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def line_of(comparison, item, store="nemlig"):
    quote = next(q for q in comparison["stores"] if q["store"] == store)
    return next(ln for ln in quote["lines"] if item in (ln["item"], ln["grocery"]))


def start(world):
    plan = make_plan(world)
    before = ok(world.post(f"/plans/{plan}/compare"))
    item = next(ln["item"] for ln in before["stores"][0]["lines"] if ln["status"] == "ok")
    name = basket.item_name(item)
    found = world.get("/groceries/search", params={"q": f"{name} luksus", "store": "nemlig"})
    p = ok(found)["products"][0]
    body = {"plan_id": plan, "line": item, "store": "nemlig",
            "product": {k: p[k] for k in ("store", "id", "name", "size", "brand")}}  # fmt: skip
    return plan, before, item, body


def test_only_the_line_is_looked_up_and_the_next_plan_forgets_it(world, gw):
    plan, before, item, body = start(world)
    asked = []
    look = gw._compare_basket
    gw._compare_basket = lambda items, **more: asked.append(items) or look(items, **more)
    answer = ok(world.post("/picks", json=body))
    assert asked == [[item]]
    line = line_of(answer["comparison"], item)
    assert line["picked"] and line["product"]["id"] == body["product"]["id"]
    assert answer["favourite_products"] == []
    saved = ok(world.get(f"/plans/{plan}/compare"))  # still holds, so nothing is priced again
    assert line_of(saved, item) == line
    for q, old in zip(saved["stores"], before["stores"], strict=True):
        assert [ln["item"] for ln in q["lines"]] == [ln["item"] for ln in old["lines"]]
    other = make_plan(world, weeks=2)
    fresh = ok(world.post(f"/plans/{other}/compare"))
    assert not any(ln["picked"] for q in fresh["stores"] for ln in q["lines"])

    back = ok(world.post("/picks", json={**body, "product": None}))
    assert line_of(back["comparison"], item) == line_of(before, item)


def test_remembered_is_bought_in_the_next_plan_and_can_be_forgotten(world):
    _, before, item, body = start(world)
    answer = ok(world.post("/picks", json={**body, "remember": True}))
    assert line_of(answer["comparison"], item)["favourite"]
    assert len(answer["favourite_products"]) == 1
    assert len(ok(world.get("/profile"))["favourite_products"]) == 1
    plan = make_plan(world, weeks=2)
    lines = ok(world.post(f"/plans/{plan}/compare"))["stores"][0]["lines"]
    name = basket.item_name(item)
    for ln in lines:
        if basket.item_name(ln["item"]) == name:
            assert ln["product"]["id"] == body["product"]["id"]
    back = ok(world.post("/picks", json={**body, "product": None}))
    assert back["favourite_products"] == []
    assert line_of(back["comparison"], item) == line_of(before, item)


def test_a_filled_cart_is_out_of_date_after_a_swap(world, gw):
    plan, _, _, body = start(world)
    ok(world.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True}))
    assert not ok(world.get(f"/plans/{plan}/checkout"))["outdated"]
    ok(world.post("/picks", json=body))
    assert ok(world.get(f"/plans/{plan}/checkout"))["outdated"]
    # Its label must be checked like any other's: choosing it does not approve it.
    ok(world.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True}))
    assert body["product"]["id"] not in gw.carts["nemlig"]
    ok(world.post(f"/plans/{plan}/checkout", json={
        "store": "nemlig", "confirm": True, "include_checked": [body["product"]["id"]]}))  # fmt: skip
    assert body["product"]["id"] in gw.carts["nemlig"]
    assert not ok(world.get(f"/plans/{plan}/checkout"))["outdated"]


def test_a_filled_cart_is_out_of_date_when_a_product_is_approved_or_turned_down(world, gw):
    plan, _, _, body = start(world)
    ok(world.post("/picks", json=body))
    fill = {"json": {"store": "nemlig", "confirm": True}}
    outdated = lambda: ok(world.get(f"/plans/{plan}/checkout"))["outdated"]
    pid, name = body["product"]["id"], body["product"]["name"]
    ok(world.post(f"/plans/{plan}/checkout", **fill))
    assert pid not in gw.carts["nemlig"] and not outdated()
    ok(world.post(
        "/profile/approved-products", json={"store": "nemlig", "product_id": pid, "name": name}
    ))  # fmt: skip
    assert outdated()
    ok(world.post(f"/plans/{plan}/checkout", **fill))
    assert pid in gw.carts["nemlig"] and not outdated()
    ok(world.post(f"/profile/blocked-products/nemlig/{pid}"))
    assert outdated()
    ok(world.post(f"/plans/{plan}/checkout", **fill))
    assert pid not in gw.carts["nemlig"] and not outdated()


def test_nothing_is_saved_when_it_has_gluten_or_cannot_be_bought(world, gw):
    plan, before, item, body = start(world)
    wheat = {**body, "product": {**body["product"], "name": "Frisk pasta af hvede"}}
    assert world.post("/picks", json=wheat).status_code == 422
    # The phone says it is fine, but the store's own name for it has wheat.
    gw._search_products = lambda query, stores=None, **_: {
        s: [{**body["product"], "name": "Pasta af hvede", "price": "9", "available": True}]
        for s in stores
    }
    for remember in (False, True):
        res = world.post("/picks", json={**body, "remember": remember})
        assert res.status_code == 422 and "hvede" in res.json()["refused"]["reason"]
    assert ok(world.get("/profile"))["favourite_products"] == []
    assert ok(world.get(f"/plans/{plan}"))["picks"] == {}
    assert line_of(ok(world.get(f"/plans/{plan}/compare")), item) == line_of(before, item)
    gone = {**body, "line": "enhjørning 1 stk"}
    assert world.post("/picks", json=gone).status_code == 409


@pytest.mark.parametrize("remember", [False, True])
def test_an_everyday_good_can_be_swapped(world, remember):
    plan = make_plan(world)
    ok(world.post(f"/plans/{plan}/compare"))
    good = ok(world.post("/groceries", json={"name": "Mælk", "plan_id": plan}))["items"][0]["id"]
    ok(world.post("/groceries/prices", params={"plan_id": plan}))
    body = {"plan_id": plan, "grocery": good, "store": "nemlig", "remember": remember,
            "product": {"store": "nemlig", "id": "nemlig-mælk-0", "name": "Letmælk 1,5% fedt",
                        "brand": "Arla", "size": "1 l"}}  # fmt: skip
    answer = ok(world.post("/picks", json=body))
    assert line_of(answer["comparison"], good)["product"]["id"] == "nemlig-mælk-0"
    assert bool(answer["favourite_products"]) == remember
    regular = answer["groceries"]["regulars"][0]
    assert regular["pins"] == {}  # only a favourite is remembered
    back = ok(world.post("/picks", json={**body, "product": None, "remember": False}))
    assert back["favourite_products"] == [] and back["groceries"]["items"][0]["pins"] == {}


def test_profiles_from_before_still_load():
    old = {"favourite_products": [{"good": "mælk", "name": "Mælk", "brand": "Arla"}]}
    assert Profile.model_validate(old).favourite_products[0].exact is False


@pytest.mark.parametrize("change", ["blocked", "allergy", "none"])
def test_an_old_price_look_never_replaces_what_they_chose_meanwhile(tmp_path, change):
    """The app can be used while the stores answer, so the list may change before they do."""

    class Changing(DemoGateway):
        during = None

        async def call(self, tool, arguments):
            if tool == "compare_basket" and self.during:
                during, self.during = self.during, None
                during()
            return await super().call(tool, arguments)

    gw = Changing()
    client = TestClient(create_app(Settings(store_mode="demo", data_dir=tmp_path), gw))
    plan = make_plan(client)
    before = ok(client.post(f"/plans/{plan}/compare"))
    store = Storage(tmp_path)

    def during():
        profile = store.load_profile()
        if change == "blocked":
            profile.blocked_products.append("nemlig:new")
        elif change == "allergy":
            profile.members[0].allergies = ["mælk"]
        store.save_profile(profile)

    gw.during = during
    res = client.post(f"/plans/{plan}/compare?again=true")
    assert res.status_code == (200 if change == "none" else 409)
    if change == "blocked":
        assert ok(client.get(f"/plans/{plan}/compare")) == before
    assert client.post(f"/plans/{plan}/compare").status_code == 200  # asked again
