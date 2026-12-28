"""The app's cart and the store's own say the same. Always the demo store, never a real one."""

import sys
import types
from pathlib import Path

import pytest

from madplan import stock
from madplan.stores import StoreError
from tests.test_empty_cart import fill, look, refill, world  # noqa: F401

ROOT = Path(__file__).parent.parent


def quote(c, plan, store="nemlig"):
    saved = c.get(f"/plans/{plan}/compare").json()
    return next(q for q in saved["stores"] if q["store"] == store)


def calls(c):
    """What the stores are asked about from now on."""
    asked, real = [], c.gw._compare_basket
    c.gw._compare_basket = lambda items, stores=None, images=False: (
        asked.extend((s, i) for s in stores for i in items) or real(items, stores, images)
    )
    return asked


# Filling again -------------------------------------------------------------------------------


def test_a_dish_that_is_left_out_is_taken_out_of_the_stores_cart(world):  # noqa: F811
    plan = fill(world)
    before = dict(world.gw.carts["nemlig"])
    world.gw.carts["nemlig"]["egen-vare"] = 1
    assert world.put(f"/plans/{plan}/dinners/0/skipped", json={"skipped": True}).status_code == 200
    world.post(f"/plans/{plan}/compare")
    added = refill(world, plan).json()["added"]
    assert set(before) - set(added)
    assert world.gw.carts["nemlig"] == {**added, "egen-vare": 1}


def test_fewer_than_asked_are_still_ours_to_take_out(world):  # noqa: F811
    """nemlig said "1, not 2". It counted as nothing added, so nobody ever took the one out."""
    plan = fill(world)
    first = next(iter(world.gw.carts["nemlig"]))
    world.post("/carts/nemlig/empty", json={"confirm": True})
    saved = world.app.state.open_home("Bearer t").storage
    comparison = saved.load_comparison(plan)
    for q in comparison.stores:
        for ln in q.lines:
            if ln.product and ln.product.id == first:
                ln.product.quantity = 2
    saved.save_comparison(comparison)
    real = world.gw._set_cart_quantities

    def lowers(store, items):
        out = real(store, {p: min(n, 1) if p == first else n for p, n in items.items()})
        for r in out["results"]:
            r["ok"] = r["product_id"] != first or items[first] < 2
        return out

    world.gw._set_cart_quantities = lowers
    res = refill(world, plan).json()
    assert len(res["failed"]) == 1 and res["added"][first] == 1
    assert world.get("/carts/nemlig").json()["own"] == []
    refill(world, plan)
    assert world.gw.carts["nemlig"][first] == 1  # not taken for theirs, and doubled


def test_what_could_not_be_taken_out_is_tried_again_next_time(world):  # noqa: F811
    plan = fill(world)
    home = world.app.state.open_home("Bearer t").storage
    week = world.get(f"/plans/{plan}").json()["week_start"]
    order = home.load_orders(week)["nemlig"]
    home.save_order(order.model_copy(update={"added": {**order.added, "gammel": 1}}))
    world.gw.carts["nemlig"]["gammel"] = 1
    real = world.gw._set_cart_quantities
    world.gw._set_cart_quantities = lambda store, items: real(
        store, {p: n for p, n in items.items() if p != "gammel"}
    )
    assert len(refill(world, plan).json()["kept"]) == 1
    assert world.get("/carts/nemlig").json()["own"] == []  # still the app's
    world.gw._set_cart_quantities = real
    assert refill(world, plan).json()["kept"] == []
    assert "gammel" not in world.gw.carts["nemlig"]


@pytest.mark.parametrize("by", ["check", "cart"])
def test_what_they_took_out_themselves_and_put_in_again_is_theirs(world, by):  # noqa: F811
    plan = fill(world)
    home = world.app.state.open_home("Bearer t").storage
    week = world.get(f"/plans/{plan}").json()["week_start"]
    order = home.load_orders(week)["nemlig"]
    home.save_order(order.model_copy(update={"added": {**order.added, "p": 2}}))
    cart = world.gw.carts["nemlig"]
    cart["p"] = 3  # one of them is theirs
    real = world.gw._set_cart_quantities
    world.gw._set_cart_quantities = lambda store, items: real(
        store, {p: n for p, n in items.items() if p != "p"}
    )
    assert len(refill(world, plan).json()["kept"]) == 1
    assert home.load_orders(week)["nemlig"].stuck == {"p": 2}
    world.gw._set_cart_quantities = real

    def read():
        return look(world, plan) if by == "check" else world.get("/carts/nemlig").json()

    cart["p"] = 1
    read()
    assert home.load_orders(week)["nemlig"].stuck == {"p": 1}
    del cart["p"]
    read()
    assert home.load_orders(week)["nemlig"].stuck == {}
    cart["p"] = 1  # their own now
    seen = world.get(f"/carts/nemlig?plan_id={plan}").json()["foreign"]
    assert [(f["product_id"], f["quantity"]) for f in seen] == [("p", 1)]
    refill(world, plan)
    assert world.gw.carts["nemlig"]["p"] == 1


# What is not the plan's ----------------------------------------------------------------------


def test_only_what_they_choose_is_removed(world):  # noqa: F811
    plan = fill(world)
    cart = world.gw.carts["nemlig"]
    ours = dict(cart)
    first = next(iter(ours))
    cart |= {"a": 2, "b": 1, first: ours[first] + 1}
    seen = world.get(f"/carts/nemlig?plan_id={plan}").json()["foreign"]
    assert {f["product_id"]: f["quantity"] for f in seen} == {"a": 2, "b": 1, first: 1}

    cart["a"] = 3  # one more, after they were asked
    body = {"store": "nemlig", "confirm": True, "remove": {"a": 2, first: 1, "findes-ikke": 1}}
    assert world.post(f"/plans/{plan}/checkout", json=body).status_code == 200
    assert world.gw.carts["nemlig"] == {**ours, "a": 1, "b": 1}
    refill(world, plan)  # no choice this time: nothing of theirs goes
    assert world.gw.carts["nemlig"] == {**ours, "a": 1, "b": 1}
    bad = {**body, "remove": {"a": 0}}
    assert world.post(f"/plans/{plan}/checkout", json=bad).status_code == 422


def test_goods_from_an_order_they_are_changing_come_with_a_warning(world):  # noqa: F811
    plan = fill(world)
    world.gw.changing = True
    assert not world.get(f"/carts/nemlig?plan_id={plan}").json()["changing_order"]
    world.gw.carts["nemlig"]["ordrens"] = 1
    assert world.get(f"/carts/nemlig?plan_id={plan}").json()["changing_order"]
    world.gw.changing = False
    assert not world.get(f"/carts/nemlig?plan_id={plan}").json()["changing_order"]


# Sold out ------------------------------------------------------------------------------------


def test_the_stores_cart_says_what_is_sold_out(world):  # noqa: F811
    plan = fill(world)
    first = next(iter(world.gw.carts["nemlig"]))
    line = next(
        ln for ln in quote(world, plan)["lines"] if (ln["product"] or {}).get("id") == first
    )
    world.gw.short = {first: 0}
    seen = look(world, plan)
    assert [(s["product_id"], s["left"]) for s in seen["short"]] == [(first, 0)]
    assert seen["prices_changed"] and seen["status"] == "filled"
    assert line["item"] in quote(world, plan)["missing"]
    assert not look(world, plan)["prices_changed"]  # said once

    asked = calls(world)
    world.post(f"/plans/{plan}/compare")  # within the half hour: the cart still knows best
    assert not asked and line["item"] in quote(world, plan)["missing"]
    assert first not in refill(world, plan).json()["added"]
    assert first not in world.gw.carts["nemlig"]


def test_a_store_that_cannot_say_what_is_sold_out(world):  # noqa: F811
    plan = fill(world)

    def unknown():
        raise StoreError("Unknown tool")

    world.gw._get_cart_short = unknown
    assert look(world, plan)["status"] == "filled" and look(world, plan)["short"] == []


# Within half an hour -------------------------------------------------------------------------


def test_only_new_lines_are_asked_about_within_half_an_hour(world, monkeypatch):  # noqa: F811
    plan = fill(world)
    first = quote(world, plan)
    asked = calls(world)
    world.post(f"/plans/{plan}/compare")
    assert asked == [] and quote(world, plan) == first

    world.put(f"/plans/{plan}/dinners/0/skipped", json={"skipped": True})
    world.post(f"/plans/{plan}/compare")
    old = {ln["item"] for ln in first["lines"]}
    now = {ln["item"] for ln in quote(world, plan)["lines"]}
    assert {i for _, i in asked} == now - old and old - now

    asked.clear()
    world.post(f"/plans/{plan}/compare?again=true")  # "Opdater priser og lager"
    assert {i for _, i in asked} == now
    asked.clear()
    later = stock.time.monotonic() + stock.FRESH + 1
    monkeypatch.setattr(stock.time, "monotonic", lambda: later)
    world.post(f"/plans/{plan}/compare")
    assert {i for _, i in asked} == now


@pytest.mark.parametrize(
    "change", [{"diet": "vegetar"}, {"allergies": ["mælk"]}, {"avoids": ["mælk"]}]
)
def test_a_new_diet_or_allergy_asks_the_stores_again(world, change):  # noqa: F811
    plan = fill(world)
    asked = calls(world)
    world.post(f"/plans/{plan}/compare")
    assert not asked
    profile = world.get("/profile").json()
    profile["members"][0] |= change
    assert world.put("/profile", json=profile).status_code == 200
    assert world.post(f"/plans/{plan}/compare").status_code == 200
    assert asked


def test_everyday_goods_are_not_asked_about_again_either(world):  # noqa: F811
    plan = world.post("/plans", json={"seed": 1}).json()["id"]
    world.post(f"/groceries?plan_id={plan}", json={"name": "Kaffe", "plan_id": plan})
    world.post(f"/plans/{plan}/compare")
    asked, real = [], world.gw._search_products
    world.gw._search_products = lambda query, stores=None, limit=10, **k: (
        asked.append(query) or real(query, stores, limit)
    )
    world.post(f"/plans/{plan}/compare")
    assert asked == [] and any(ln["grocery"] for ln in quote(world, plan)["lines"])
    world.post(f"/plans/{plan}/compare?again=true")
    assert "kaffe" in {q.lower() for q in asked}


# Emptying ------------------------------------------------------------------------------------


def test_nemlig_is_emptied_at_once_and_one_by_one_when_it_cannot(world):  # noqa: F811
    singles, real = [], world.gw._set_cart_quantities
    world.gw._set_cart_quantities = lambda store, items: singles.append(items) or real(store, items)
    world.gw.carts["nemlig"] = {"a": 1, "b": 2}
    assert world.post("/carts/nemlig/empty", json={"confirm": True}).json()["lines"] == []
    assert singles == []

    def unknown():
        raise StoreError("Unknown tool")

    world.gw._clear_nemlig_cart = unknown
    world.gw.carts["nemlig"] = {"a": 1, "b": 2}
    assert world.post("/carts/nemlig/empty", json={"confirm": True}).json()["lines"] == []
    assert singles == [{"a": 0, "b": 0}]


def test_an_order_they_are_changing_is_never_emptied(world):  # noqa: F811
    world.gw._clear_nemlig_cart = lambda: {"cleared": False, "order": True}
    world.gw.carts["nemlig"] = {"a": 1}
    res = world.post("/carts/nemlig/empty", json={"confirm": True})
    assert res.status_code == 502 and "bestilt ordre" in res.json()["detail"]
    assert world.gw.carts["nemlig"] == {"a": 1}


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.setitem(sys.modules, "handle_mcp", types.SimpleNamespace(server=None))
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    monkeypatch.delitem(sys.modules, "handle_madplan", raising=False)
    import handle_madplan

    return handle_madplan


def test_nemligs_marks_on_the_lines_are_read(tools):
    def line(pid, status, adjusted=0, quantity=2):
        record = {"AvailabilityStatus": status, "AdjustedToQuantity": adjusted}
        return {"Id": pid, "Quantity": quantity, "CheckoutHistoricalRecord": record}

    basket = {
        "Lines": [line("1", 0), line("2", 1), line("3", 3, 1), line("4", 1, quantity=0), {"Id": 5}],
        "Recipes": [{"RecipeLineItems": [line("6", 2)]}],
    }
    assert tools.short_lines(basket) == [
        {"product_id": "2", "left": 0}, {"product_id": "3", "left": 1}, {"product_id": "6", "left": 0},
    ]  # fmt: skip
    assert tools.short_lines({}) == []
