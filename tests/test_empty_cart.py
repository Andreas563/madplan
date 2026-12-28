"""Emptying a store's cart from the app. Always against the demo store, never a real one."""

import pytest
from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.stores import StoreError


@pytest.fixture
def world(tmp_path):
    gw = DemoGateway()
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        c.gw = gw
        yield c


def fill(c, store="nemlig"):
    plan = c.post("/plans", json={"seed": 1}).json()["id"]
    c.post(f"/plans/{plan}/compare")
    body = {"store": store, "confirm": True}
    assert c.post(f"/plans/{plan}/checkout", json=body).status_code == 200
    return plan


def test_empties_only_that_store_and_forgets_it(world):
    plan = fill(world)
    world.gw.carts["nemlig"]["egen-vare"] = 2  # they added this themselves
    world.gw.carts["bilkatogo"]["anden"] = 1
    assert "egen-vare" in {ln["product_id"] for ln in world.get("/carts/nemlig").json()["lines"]}

    assert world.post("/carts/nemlig/empty", json={}).status_code == 422
    assert world.gw.carts["nemlig"]
    assert world.post("/carts/nemlig/empty", json={"confirm": True}).json()["lines"] == []
    assert world.gw.carts["nemlig"] == {}
    assert world.gw.carts["bilkatogo"] == {"anden": 1}
    assert world.get(f"/plans/{plan}/checkout").status_code == 404

    # Filling again gives the plan once.
    body = {"store": "nemlig", "confirm": True}
    added = world.post(f"/plans/{plan}/checkout", json=body).json()["added"]
    assert world.gw.carts["nemlig"] == added


def test_a_large_cart_is_emptied_in_parts(world):
    world.gw.carts["bilkatogo"] = {f"v{n}": 1 for n in range(130)}
    sizes = []
    real = world.gw._set_cart_quantities
    world.gw._set_cart_quantities = lambda store, items: (
        sizes.append(len(items)) or real(store, items)
    )
    assert world.post("/carts/bilkatogo/empty", json={"confirm": True}).status_code == 200
    assert max(sizes) <= 50
    assert world.gw.carts["bilkatogo"] == {}


def test_still_filled_when_the_store_keeps_something(world):
    plan = fill(world)
    world.gw._set_cart_quantities = lambda store, items: {"results": [], "cart": {}}
    world.gw._clear_nemlig_cart = lambda: {"cleared": False}
    answer = world.post("/carts/nemlig/empty", json={"confirm": True})
    assert answer.status_code == 502
    assert "kunne ikke fjernes" in answer.json()["detail"]
    assert world.get(f"/plans/{plan}/checkout").status_code == 200


def test_a_paid_order_is_noted_first(world):
    plan = fill(world)
    world.gw.orders["nemlig"] = [
        {"id": "9", "status": "Bestilt", "total": "500", "delivery_start": "2099-01-01T10:00:00"}
    ]
    world.post("/carts/nemlig/empty", json={"confirm": True})
    assert world.get(f"/plans/{plan}").json()["purchase"]["order_id"] == "9"


def test_unknown_store(world):
    assert world.post("/carts/netto/empty", json={"confirm": True}).status_code == 422


# What is really in the cart ----------------------------------------------------------------


def look(c, plan):
    return c.post(f"/plans/{plan}/checkout/check").json()


def test_the_check_tells_filled_partial_and_empty_apart(world):
    plan = fill(world)
    cart = world.gw.carts["nemlig"]
    seen = look(world, plan)
    assert (seen["status"], seen["missing"], seen["expected"]) == ("filled", [], len(cart))

    cart["egen-vare"] = 1  # their own products and a changed quantity do not matter
    first = next(iter(cart))
    cart[first] += 3
    assert look(world, plan)["status"] == "filled"

    del cart[first]
    seen = look(world, plan)
    assert seen["status"] == "partial" and len(seen["missing"]) == 1
    assert seen["missing"][0] not in ("", "en vare", first)  # the product's name

    before = {"egen-vare": 1}
    world.gw.carts["nemlig"] = dict(before)  # only their own left
    assert look(world, plan)["status"] == "empty"
    world.gw.carts["nemlig"] = {}
    assert look(world, plan)["status"] == "empty"
    assert world.get(f"/plans/{plan}/checkout").status_code == 200  # looking changes nothing


def test_an_empty_cart_after_an_order_is_a_purchase(world):
    plan = fill(world)
    world.gw.carts["nemlig"] = {}
    world.gw.orders["nemlig"] = [
        {"id": "9", "status": "Bestilt", "total": "500", "delivery_start": "2099-01-01T10:00:00"}
    ]
    assert look(world, plan)["status"] == "bought"
    assert world.get(f"/plans/{plan}").json()["purchase"]["order_id"] == "9"
    assert look(world, plan)["status"] == "bought"


def test_no_guess_when_the_store_cannot_be_read(world):
    plan = fill(world)

    def down(store=None):
        raise StoreError("nemlig svarer ikke")

    world.gw._get_cart = down
    assert look(world, plan)["status"] == "unknown"
    assert world.post("/plans/findes-ikke/checkout/check").status_code == 404


def test_filling_after_the_cart_was_emptied_at_the_store(world):
    """Week 2's products are gone. Filling week 1 and then week 2 again must give both."""
    body = {"store": "nemlig", "confirm": True}
    plans = []
    for start in ("2026-12-21", "2026-12-28"):
        plan = world.post("/plans", json={"seed": 1, "week_start": start}).json()["id"]
        world.post(f"/plans/{plan}/compare")
        plans.append(plan)
    one, two = plans
    world.post(f"/plans/{two}/checkout", json=body)
    world.gw.carts["nemlig"] = {}
    a = world.post(f"/plans/{one}/checkout", json=body).json()["added"]
    assert world.gw.carts["nemlig"] == a
    b = world.post(f"/plans/{two}/checkout", json=body).json()["added"]
    assert set(a) & set(b)
    assert world.gw.carts["nemlig"] == {p: a.get(p, 0) + b.get(p, 0) for p in {*a, *b}}


def two_weeks(c):
    plans = []
    for start in ("2026-12-21", "2026-12-28"):
        plan = c.post("/plans", json={"seed": 1, "week_start": start}).json()["id"]
        c.post(f"/plans/{plan}/compare")
        plans.append(plan)
    return plans


NEW_ORDER = {
    "id": "9", "status": "Bestilt", "total": "500", "delivery_start": "2099-01-01T10:00:00"
}  # fmt: skip


def test_filling_another_week_does_not_hide_what_is_missing(world):
    body = {"store": "nemlig", "confirm": True}
    one, two = two_weeks(world)
    added = world.post(f"/plans/{two}/checkout", json=body).json()["added"]
    del world.gw.carts["nemlig"][next(iter(added))]
    world.post(f"/plans/{one}/checkout", json=body)
    seen = look(world, two)
    assert (seen["status"], len(seen["missing"]), seen["expected"]) == ("partial", 1, len(added))


def test_a_later_order_does_not_buy_a_week_whose_products_were_removed(world):
    body = {"store": "nemlig", "confirm": True}
    one, two = two_weeks(world)
    world.post(f"/plans/{one}/checkout", json=body)
    world.gw.carts["nemlig"] = {}  # emptied at the store
    world.post(f"/plans/{two}/checkout", json=body)
    world.gw.carts["nemlig"] = {}
    world.gw.orders["nemlig"] = [NEW_ORDER]
    assert look(world, two)["status"] == "bought"
    assert look(world, one)["status"] == "empty"


def test_a_paid_week_is_noted_before_the_next_is_filled(world):
    body = {"store": "nemlig", "confirm": True}
    one, two = two_weeks(world)
    world.post(f"/plans/{one}/checkout", json=body)
    world.gw.carts["nemlig"] = {}
    world.gw.orders["nemlig"] = [NEW_ORDER]
    world.post(f"/plans/{two}/checkout", json=body)
    assert look(world, one)["status"] == "bought"
    assert look(world, two)["status"] == "filled"


def test_undoing_a_found_purchase_sticks(world):
    plan = fill(world)
    world.gw.orders["nemlig"] = [NEW_ORDER]
    assert look(world, plan)["status"] == "bought"
    world.delete(f"/plans/{plan}/purchase")
    assert look(world, plan)["status"] == "filled"


def test_reset_never_removes_products(world):
    plan = fill(world)
    body = {"confirm": True, "only_if_empty": True}
    before = dict(world.gw.carts["nemlig"])
    assert world.post("/carts/nemlig/empty", json=body).status_code == 409
    assert world.gw.carts["nemlig"] == before
    world.gw.carts["nemlig"] = {}
    assert world.post("/carts/nemlig/empty", json=body).status_code == 200
    assert world.get(f"/plans/{plan}/checkout").status_code == 404


def test_a_strange_answer_is_not_an_empty_cart(world):
    plan = fill(world)
    world.gw._get_cart = lambda store=None: {}
    assert look(world, plan)["status"] == "unknown"
    assert world.post("/carts/nemlig/empty", json={"confirm": True}).status_code == 502
    assert world.get(f"/plans/{plan}/checkout").status_code == 200


# Filling: everything, or tell what did not make it ------------------------------------------


def refill(c, plan):
    body = {"store": "nemlig", "confirm": True}
    return c.post(f"/plans/{plan}/checkout", json=body)


def test_what_the_store_refuses_is_named_and_counts_as_missing(world):
    plan = fill(world)
    first = next(iter(world.gw.carts["nemlig"]))
    world.gw.carts["nemlig"] = {}
    real = world.gw._set_cart_quantities

    def refuse(store, items):
        out = real(store, {p: n for p, n in items.items() if p != first})
        out["results"].append({"product_id": first, "ok": False, "error": "udsolgt"})
        return out

    world.gw._set_cart_quantities = refuse
    res = refill(world, plan).json()
    assert len(res["failed"]) == 1 and res["failed"][0] not in ("", first)
    assert res["added"][first] == 0 and res["kept"] == []
    assert look(world, plan)["missing"] == res["failed"]


def test_a_silent_refusal_is_found_in_the_cart(world):
    plan = fill(world)
    first = next(iter(world.gw.carts["nemlig"]))
    world.gw.carts["nemlig"] = {}
    real = world.gw._set_cart_quantities

    def forget(store, items):
        real(store, items)
        world.gw.carts[store].pop(first, None)
        ok = [{"product_id": p, "ok": True} for p in items]
        return {"results": ok, "cart": world.gw._cart(store)}

    world.gw._set_cart_quantities = forget
    assert refill(world, plan).json()["added"][first] == 0


def test_an_old_product_that_stays_is_named(world):
    plan = fill(world)
    storage = world.app.state.open_home("Bearer t").storage
    week = world.get(f"/plans/{plan}").json()["week_start"]
    order = storage.load_orders(week)["nemlig"]
    storage.save_order(order.model_copy(update={"added": {**order.added, "gammel": 1}}))
    world.gw.carts["nemlig"]["gammel"] = 1
    real = world.gw._set_cart_quantities
    world.gw._set_cart_quantities = lambda store, items: real(
        store, {p: n for p, n in items.items() if p != "gammel"}
    )
    assert len(refill(world, plan).json()["kept"]) == 1


def test_a_long_list_is_filled_in_parts_and_never_doubled(world, monkeypatch):
    monkeypatch.setattr("madplan.basket.MAX_LINES", 5)
    plan = fill(world)
    whole = dict(world.gw.carts["nemlig"])
    assert len(whole) > 10
    world.post("/carts/nemlig/empty", json={"confirm": True})

    real, calls = world.gw._set_cart_quantities, []

    def breaks(store, items):
        calls.append(len(items))
        if len(calls) == 2:
            raise StoreError("Butikken svarer ikke.")
        return real(store, items)

    world.gw._set_cart_quantities = breaks
    res = refill(world, plan).json()
    assert calls == [5, 5] and len(res["failed"]) == len(whole) - 5
    assert len(world.gw.carts["nemlig"]) == 5

    world.gw._set_cart_quantities = real  # again: the first five are not added twice
    assert refill(world, plan).json()["failed"] == []
    assert world.gw.carts["nemlig"] == whole


# What they put in the cart themselves --------------------------------------------------------


def test_their_own_goods_are_told_apart_and_left_alone(world):
    world.gw.carts["nemlig"] = {"egen-vare": 2}
    seen = world.get("/carts/nemlig").json()
    assert len(seen["own"]) == len(seen["lines"]) == 1

    plan = fill(world)
    cart = world.gw.carts["nemlig"]
    assert cart["egen-vare"] == 2
    seen = look(world, plan)
    assert (seen["status"], seen["count"], len(seen["own"])) == ("filled", sum(cart.values()), 1)
    refill(world, plan)
    assert world.gw.carts["nemlig"] == cart
    first = next(p for p in cart if p != "egen-vare")
    cart[first] += 1  # one more of ours is theirs too
    assert len(look(world, plan)["own"]) == 2


def test_a_cart_they_filled_is_not_a_purchase(world):
    plan = fill(world)
    world.gw.carts["nemlig"] = {"egen-vare": 1}
    seen = look(world, plan)
    assert (seen["status"], seen["count"], len(seen["own"])) == ("empty", 1, 1)
    assert world.get(f"/plans/{plan}").json()["purchase"] is None


def test_after_a_purchase_the_same_product_is_their_own(world):
    plan = fill(world)
    first = next(iter(world.gw.carts["nemlig"]))
    world.put(f"/plans/{plan}/purchase", json={"store": "nemlig"})
    world.gw.carts["nemlig"] = {first: 1}
    assert len(world.get("/carts/nemlig").json()["own"]) == 1
    wanted = refill(world, plan).json()["added"][first]
    assert world.gw.carts["nemlig"][first] == 1 + wanted


def test_nothing_is_put_in_a_cart_that_cannot_be_read(world):
    plan = fill(world)
    cart = dict(world.gw.carts["nemlig"])
    world.gw._get_cart = lambda store=None: {}
    assert refill(world, plan).status_code == 502
    assert world.gw.carts["nemlig"] == cart


def test_what_came_in_before_the_store_failed_is_remembered_and_never_bought_twice(world):
    plan = world.post("/plans", json={"seed": 1}).json()["id"]
    world.post(f"/plans/{plan}/compare")
    body = {"store": "nemlig", "confirm": True}
    works = world.gw._set_cart_quantities

    def stops_halfway(store, items):
        works(store, dict(list(items.items())[:5]))
        raise StoreError("nemlig svarer ikke")

    world.gw._set_cart_quantities = stops_halfway
    first = world.post(f"/plans/{plan}/checkout", json=body).json()
    assert len(world.gw.carts["nemlig"]) == 5
    assert {p: n for p, n in first["added"].items() if n} == world.gw.carts["nemlig"]
    assert len(first["failed"]) == len(first["added"]) - 5

    world.gw._set_cart_quantities = works
    again = world.post(f"/plans/{plan}/checkout", json=body).json()
    assert world.gw.carts["nemlig"] == again["added"] and not again["failed"]


def test_a_store_that_takes_nothing_is_an_error(world):
    plan = world.post("/plans", json={"seed": 1}).json()["id"]
    world.post(f"/plans/{plan}/compare")

    def broken(**_):
        raise StoreError("nemlig svarer ikke")

    world.gw._set_cart_quantities = broken
    res = world.post(f"/plans/{plan}/checkout", json={"store": "nemlig", "confirm": True})
    assert res.status_code == 502 and "svarer ikke" in res.json()["detail"]
    assert world.gw.carts["nemlig"] == {}
