"""An approval does not outlive gluten in the store's ingredient list."""

import json
import time

import httpx
import pytest

from madplan import basket, groceries
from madplan.declarations import Declaration, Declarations
from madplan.demo import DemoGateway
from madplan.gluten import Approval, rate_product
from madplan.profile import ApprovedProduct, Profile
from tests.test_basket import cand, line, raw_quote
from tests.test_declarations import Lists, chosen, good, shelf

CLEAN = "vand, salt, sukker, gærekstrakt, krydderi"
WHEAT = "vand, salt, HVEDEMEL, gærekstrakt"
TRACES = CLEAN + ". Kan indeholde spor af hvede og gluten."
ITEM = "bouillon 1 stk"


def approved(known=None, pid="1"):
    return Profile(approved_products=[
        ApprovedProduct(store="nemlig", product_id=pid, name="Bouillon", known_gluten=known)
    ])  # fmt: skip


def cubes(*ids, **more):
    return raw_quote([line(ITEM, *({**cand(i, "Bouillon", f"{i}0.00"), **more} for i in ids))])


async def test_gluten_in_the_list_stops_an_approved_product():
    ln = await chosen(cubes("1", "2"), Lists(p1=WHEAT, p2=CLEAN), approved())
    assert ln.status == "ok" and ln.product.id == "2"
    assert ln.withdrawn.id == "1" and "hvede" in ln.withdrawn.reason
    alone = await chosen(cubes("1"), Lists(p1=WHEAT), approved())
    assert alone.status == "ikke_glutenfri" and alone.product is None and alone.withdrawn


@pytest.mark.parametrize("texts", [{}, {"p1": ""}, {"p1": CLEAN}, {"p1": TRACES}])
async def test_traces_and_no_answer_change_nothing(texts):
    ln = await chosen(cubes("1"), Lists(**texts), approved())
    assert ln.status == "ok" and ln.withdrawn is None and "Godkendt" in ln.gluten.reason


async def test_one_sold_as_gluten_free_can_be_approved_again():
    raw = cubes("1", size="60 g / glutenfri")
    source = Lists(p1="vand, salt, rugmel, sukker")
    ln = await chosen(raw, source, approved())
    assert ln.status == "tjek" and ln.withdrawn and ln.product.names == "rug"
    assert (await chosen(raw, source, approved("rug"))).status == "ok"
    assert (await chosen(raw, source, approved("byg"))).status == "tjek"  # another grain is new
    # Not when it is no longer sold as gluten-free.
    product = {"id": "1", "name": "Bouillon", "declaration": WHEAT}
    assert rate_product("nemlig", product, {"nemlig:1": Approval("hvede")}).status == "contains"


async def fill(comparison, profile, **more):
    return await basket.fill_cart(DemoGateway(), comparison, "nemlig", profile, **more)


async def test_it_is_read_again_before_the_cart():
    raw = raw_quote([
        line(ITEM, cand("1", "Bouillon", "10.00")),
        line("kartofler 1 stk", cand("5", "Kartofler", "9.00")),
    ])  # fmt: skip
    old = basket.analyse(raw, approved())
    assert (await fill(old, approved())).added == {"1": 1, "5": 1}
    same = await basket.check_approved(Lists(p1=TRACES), old, "nemlig", approved())
    assert (await fill(same, approved())).added == {"1": 1, "5": 1}
    now = await basket.check_approved(Lists(p1=WHEAT), old, "nemlig", approved())
    result = await fill(now, approved(), include_checked=["1"])
    assert result.added == {"5": 1} and result.withdrawn == ["Bouillon"]
    assert now.stores[0].products_total < old.stores[0].products_total
    assert old.stores[0].lines[0].product  # the one we had is not changed


async def test_a_saved_choice_that_names_gluten_never_goes_in_the_cart():
    saved = basket.analyse(cubes("1"), approved())
    product = saved.stores[0].lines[0].product
    product.names, product.check = "hvede", "contains"
    with pytest.raises(ValueError):
        await fill(saved, approved("hvede"), include_checked=["1"])


async def test_everyday_goods_too():
    shop = shelf(good("1"), good("2"))
    source = Lists(p1="tomat, HVEDEMEL, salt", p2="tomat, vand, sukker, salt")
    free = groceries.Grocery(name="Ketchup", query="ketchup")
    ln = (await groceries._find(shop, free, ["nemlig"], approved(), source))["nemlig"]
    assert ln.product.id == "2" and ln.withdrawn.id == "1"
    pinned = free.model_copy(update={"pins": {"nemlig": groceries.Pin(id="1", name="Ketchup")}})
    ln = (await groceries._find(shop, pinned, ["nemlig"], approved(), source))["nemlig"]
    assert ln.status == "ikke_glutenfri" and ln.withdrawn.id == "1" and "godkendt" in ln.note
    found = await groceries.search(shop, "ketchup", ["nemlig"], approved(), source)
    assert [p.id for p in found.products] == ["2"]


@pytest.mark.parametrize("answer", [500, "", "Lækker bouillon"])
async def test_a_failed_look_up_does_not_forget_gluten(tmp_path, answer):
    path = tmp_path / "d.json"
    long_ago = int(time.time()) - 30 * 24 * 3600
    path.write_text(json.dumps({"rema1000:1": [long_ago, WHEAT, False]}))

    def reply(request):
        if answer == 500:
            return httpx.Response(500)
        return httpx.Response(200, json={"data": {"id": 1, "declaration": answer}})

    source = Declarations(path, transport=httpx.MockTransport(reply))
    for _ in range(2):  # the second time the store may be resting
        assert (await source.fetch("rema1000", ["1"]))["1"] == Declaration(WHEAT, False)


async def test_a_new_clean_list_does(tmp_path):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"rema1000:1": [1, WHEAT, False]}))
    reply = httpx.Response(200, json={"data": {"id": 1, "declaration": CLEAN}})
    source = Declarations(path, transport=httpx.MockTransport(lambda r: reply))
    assert (await source.fetch("rema1000", ["1"]))["1"].text == CLEAN
