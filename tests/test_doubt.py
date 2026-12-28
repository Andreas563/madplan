"""A product they chose is stopped: why, "Tilføj alligevel" and "Marker som glutenfri"."""

import pytest

from madplan import basket
from madplan import groceries as g
from madplan.demo import DemoGateway
from madplan.gluten import Approval, approval_holds, list_mark, rate_product
from madplan.profile import ApprovedProduct, Pin

from .test_declarations import Lists
from .test_favourites import choose, home, make_plan, ok, pick, product
from .test_picks import gw, line_of, remembered, world  # noqa: F401

WHEAT = "Ingredienser: HVEDEMEL, vand, æg."
PASTA = {**product("Frisk pasta", "p", "20", "Dava"), "declaration": WHEAT}
OTHER = product("Glutenfri pasta penne", "o", "10", "Barilla")


def approve(profile, item, known=None, despite=False, seen=None):
    profile.approved_products = [ApprovedProduct(
        store="nemlig", product_id=item["id"], name=item["name"], known_gluten=known,
        despite=despite, list_seen=list_mark(seen),
    )]  # fmt: skip
    return profile


def test_their_own_ready_made_choice_is_asked_about_and_not_refused():
    mix = {**product("Wokmix", "w", "25", "nemlig"), "category": "Frost"}
    line = choose("wokblanding 1 stk", [mix], remembered("wokblanding", mix))
    assert line.status == "tjek" and line.product.id == "w" and not line.favourite_note
    assert choose("wokblanding 1 stk", [mix], home()).product is None  # the app never picks it


def test_the_note_says_what_is_suspected():
    line = choose("glutenfri pasta 500 g", [PASTA, OTHER], remembered("glutenfri pasta", PASTA))
    assert line.product.id == "o" and "hvede" in line.favourite_note
    assert line.refused.id == "p" and line.refused.names == "hvede"
    assert line.refused.declaration == WHEAT and "hvede" in line.refused.reason


def test_a_diet_is_the_reason_too():
    veal = {**product("Glutenfri pasta med oksekød", "v", "20", "Dava"),
            "declaration": "Ingredienser: Majsmel, OKSEKØD, vand."}  # fmt: skip
    profile = remembered("glutenfri pasta", veal)
    profile.members[0].diet = "vegetar"
    line = choose("glutenfri pasta 500 g", [veal, OTHER], profile)
    assert line.product.id == "o" and "kød eller fisk" in line.refused.reason


def test_blocked_is_not_blamed_on_gluten():
    profile = remembered("glutenfri pasta", OTHER)
    profile.blocked_products = ["nemlig:o"]
    line = choose("glutenfri pasta 500 g", [OTHER], profile)
    assert line.refused is None


async def fill(line, profile):
    comparison = basket.settle([basket.StoreQuote(store="nemlig", lines=[line])], profile, "x")
    return await basket.fill_cart(DemoGateway(), comparison, "nemlig", profile)


async def test_anyway_is_that_product_this_time_and_no_approval():
    profile = home()
    profile.picks = {"glutenfri pasta": {"nemlig": Pin(id="p", name="Frisk pasta", anyway=True)}}
    line = choose("glutenfri pasta 500 g", [PASTA, OTHER], profile)
    assert line.anyway and line.status == "ok" and line.gluten.status == "contains"
    assert (await fill(line, profile)).added == {"p": 1}
    profile.blocked_products = ["nemlig:p"]
    with pytest.raises(ValueError, match="Ingen varer"):
        await fill(line, profile)
    profile.blocked_products = []
    assert choose("glutenfri pasta 500 g", [OTHER], profile).anyway is False  # sold out
    profile.picks = {}
    assert choose("glutenfri pasta 500 g", [PASTA, OTHER], profile).product.id == "o"


async def test_anyway_holds_when_an_old_approval_has_lapsed():
    profile = approve(home(), PASTA)
    lists = Lists(pp=WHEAT)
    for anyway in (True, False):
        pin = Pin(id="p", name="Frisk pasta", anyway=anyway)
        profile.picks = {"glutenfri pasta": {"nemlig": pin}} if anyway else {}
        line = choose("glutenfri pasta 500 g", [PASTA], profile)
        if not anyway:  # as it was before the list named wheat
            line = choose("glutenfri pasta 500 g", [{**PASTA, "declaration": None}], profile)
        assert line.anyway == anyway and line.product.id == "p"
        found = basket.settle([basket.StoreQuote(store="nemlig", lines=[line])], profile, "x")
        now = await basket.check_approved(lists, found, "nemlig", profile)
        if anyway:
            result = await basket.fill_cart(DemoGateway(), now, "nemlig", profile)
            assert result.added == {"p": 1} and not result.withdrawn
        else:
            assert now.stores[0].lines[0].product is None


async def test_anyway_for_an_everyday_good_with_an_allergen():
    nuts = {**product("Kiks", "k", "20"), "declaration": "Rismel, HASSELNØDDER, sukker, salt."}
    profile = home()
    profile.members[0].allergies = ["nødder"]
    pins = {"nemlig": Pin(id="k", name="Kiks")}
    line = pick("kiks", [nuts], profile, pins=pins)
    assert line.status == "ikke_glutenfri" and line.refused.allergens == ["nødder"]
    line = pick("kiks", [nuts], profile, pins={"nemlig": Pin(id="k", name="Kiks", anyway=True)})
    assert line.anyway and (await fill(line, profile)).added == {"k": 1}


def test_anyway_is_never_remembered():
    book = g.GroceryBook()
    pins = {"nemlig": Pin(id="k", name="Kiks", anyway=True)}
    book.add(None, g.Grocery(name="Kiks", query="kiks", pins=pins))
    assert book.regular("Kiks").pins == {}


async def test_marked_as_gluten_free_until_the_list_changes():
    profile = remembered("glutenfri pasta", PASTA)
    # Without having seen the wheat it does not hold, nor without saying so in spite of it.
    for known, despite in ((None, False), ("hvede", False), ("rug", True)):
        approve(profile, PASTA, known, despite, WHEAT)
        assert choose("glutenfri pasta 500 g", [PASTA, OTHER], profile).product.id == "o"
    approve(profile, PASTA, "hvede", True, WHEAT)
    line = choose("glutenfri pasta 500 g", [PASTA, OTHER], profile)
    assert line.product.id == "p" and line.status == "ok" and not line.anyway
    assert (await fill(line, profile)).added == {"p": 1}
    new = {**PASTA, "declaration": "Ingredienser: HVEDEMEL, vand, æg, mælk."}
    line = choose("glutenfri pasta 500 g", [new, OTHER], profile)
    assert line.product.id == "o" and "ændret" in line.withdrawn.reason


def test_the_same_list_written_otherwise_is_the_same():
    mark = list_mark("Vand, salt (2 %), HVEDE.")
    assert mark == list_mark("vand,  salt (3 %), hvede") != list_mark("vand, salt, rug")
    assert list_mark(None) is None and list_mark(" ") is None
    held = Approval(None, False, mark)
    assert approval_holds("uncertain", None, held, None)  # a look-up that failed
    assert not approval_holds("uncertain", None, held, "another")
    safe = {"id": "1", "name": "Gulerødder", "declaration": "Gulerødder"}
    assert rate_product("nemlig", safe, {"nemlig:1": held}).withdrawn is False


def test_through_the_app(world):  # noqa: F811
    plan = make_plan(world)
    ok(world.post(f"/plans/{plan}/compare"))
    ok(world.post("/groceries", json={"name": "Rugbrød", "plan_id": plan}))
    ok(world.post(f"/groceries/prices?plan_id={plan}"))
    item = ok(world.get(f"/groceries?plan_id={plan}"))["items"][0]
    bread = {"store": "nemlig", "id": "nemlig-rugbrød-0", "name": "Solsikkerugbrød"}
    ask = {"plan_id": plan, "grocery": item["id"], "store": "nemlig", "product": bread}
    no = world.post("/picks", json=ask)
    assert no.status_code == 422 and no.json()["refused"]["id"] == bread["id"]
    yes = ok(world.post("/picks", json={**ask, "anyway": True, "remember": True}))
    line = line_of(yes["comparison"], item["id"])
    assert line["anyway"] and line["product"]["id"] == bread["id"]
    assert not ok(world.get("/profile"))["favourite_products"]
    saved = ok(world.post("/profile/approved-products", json={
        "store": "nemlig", "product_id": "1", "name": "X", "declaration": "Vand, salt",
        "list_seen": "made up"}))["approved_products"][-1]  # fmt: skip
    assert saved["list_seen"] == list_mark("vand salt") and "declaration" not in saved
