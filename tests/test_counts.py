"""The number of packs they choose themselves for the plan's goods."""

import pytest
from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.recipes import all_recipes

from .test_groceries import make_plan, ok
from .test_picks import line_of


@pytest.fixture
def gw():
    return DemoGateway()


@pytest.fixture
def world(tmp_path, gw):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def start(world):
    plan = make_plan(world)
    before = ok(world.post(f"/plans/{plan}/compare"))
    line = next(ln for ln in before["stores"][0]["lines"] if ln["status"] == "ok")
    return plan, before, line


def choose(world, plan, item, quantity):
    body = {"line": item, "store": "nemlig", "quantity": quantity}
    return world.put(f"/plans/{plan}/counts", json=body)


def total(comparison):
    return float(next(q for q in comparison["stores"] if q["store"] == "nemlig")["products_total"])


def test_the_number_holds_when_prices_are_fetched_again_and_reaches_the_cart(world, gw):
    plan, before, line = start(world)
    own = line["product"]
    want = own["quantity"] + 2
    answer = ok(choose(world, plan, line["item"], want))
    mine = line_of(answer, line["item"])["product"]
    assert mine["quantity"] == want and mine["planned"]["quantity"] == own["quantity"]
    more = float(mine["line_total"]) - float(own["line_total"])
    assert more > 0 and total(answer) == pytest.approx(total(before) + more)
    assert line_of(answer, line["item"], "bilkatogo") == line_of(before, line["item"], "bilkatogo")

    for again in ("", "?again=true"):
        fresh = ok(world.post(f"/plans/{plan}/compare{again}"))
        assert line_of(fresh, line["item"])["product"]["quantity"] == want
    ok(world.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True}))
    assert gw.carts["nemlig"][own["id"]] == want
    assert not ok(world.get(f"/plans/{plan}/checkout"))["outdated"]

    back = ok(choose(world, plan, line["item"], own["quantity"]))  # the app's own number
    assert line_of(back, line["item"]) == line and total(back) == total(before)
    assert ok(world.get(f"/plans/{plan}"))["counts"] == {}
    assert ok(world.get(f"/plans/{plan}/checkout"))["outdated"]


def test_only_what_is_on_the_list_and_within_reason(world):
    plan, _, line = start(world)
    assert choose(world, plan, "enhjørning 1 stk", 2).status_code == 409
    for quantity in (0, 21):
        assert choose(world, plan, line["item"], quantity).status_code == 422
    assert ok(world.get(f"/plans/{plan}"))["counts"] == {}


def amounts(world, plan):
    return {i["name"]: i for i in ok(world.get(f"/plans/{plan}/shopping-list"))["items"]}


@pytest.mark.parametrize("change", ["more people", "another dish"])
def test_the_app_counts_again_when_the_dishes_need_more(world, change):
    """One pack chosen for 500 g must not be all they get when the list says 1000 g."""
    plan = make_plan(world)
    dinners = ok(world.get(f"/plans/{plan}"))["dinners"]
    before = ok(world.post(f"/plans/{plan}/compare"))
    lines = {ln["item"]: ln for ln in before["stores"][0]["lines"] if ln["status"] == "ok"}
    items = [i for i in amounts(world, plan).values() if i["line"] in lines]
    if change == "more people":
        day, item = next(
            (n, i) for n, d in enumerate(dinners) for i in items if d["name"] in i["used_in"]
        )
    else:
        recipe, item = next(
            (r, i) for i in items for r in all_recipes()
            if r.name not in i["used_in"] and any(x.shop_name == i["name"] and x.unit == i["unit"] for x in r.ingredients)
        )  # fmt: skip
    own = lines[item["line"]]["product"]["quantity"]
    ok(choose(world, plan, item["line"], own + 1))
    if change == "more people":
        ok(world.put(f"/plans/{plan}/dinners/{day}/portions", json={"portions": 40}))
    else:
        ok(world.post(f"/plans/{plan}/extras",
                      json={"recipe_id": recipe.id, "day": 1, "portions": 40}))  # fmt: skip
    now = amounts(world, plan)[item["name"]]
    assert now["amount"] > item["amount"]
    product = line_of(ok(world.post(f"/plans/{plan}/compare")), now["line"])["product"]
    assert product["planned"] is None and product["quantity"] > own + 1
