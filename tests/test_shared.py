"""Everything in a household is shared by its members, live, and never with another household."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import basket, substitutes
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.groceries import Found
from madplan.profile import Profile

from .test_auth import logged_in
from .test_households import world  # noqa: F401  (a fixture)


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


class SoldOut(DemoGateway):
    """One thing is gone from every store."""

    gone = ""

    def _compare_basket(self, items, **more):
        left = [i for i in items if basket.item_name(i) != self.gone]
        raw = super()._compare_basket(left, **more)
        for quote in raw["stores"].values():
            quote["missing"] = [*quote.get("missing", []), *(i for i in items if i not in left)]
        return raw

    def _search_products(self, query, stores=None, limit=10, **more):
        found = super()._search_products(query, stores, limit, **more)
        return {s: [p for p in products if p["name"].lower() != self.gone]
                for s, products in found.items()}  # fmt: skip


@pytest.fixture
def gw():
    return SoldOut()


@pytest.fixture
def home(tmp_path, gw):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gw)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def new_plan(c, **body):
    return ok(c.post("/plans", json={"seed": 1, **body}))


def now(c, plan=None, **how):
    return ok(c.get("/household/now", params={"plan_id": plan} if plan else {}, **how))


def test_the_partner_sees_dishes_goods_store_and_ticks(tmp_path):
    _, one = logged_in(tmp_path, "one")
    _, two = logged_in(tmp_path, "two")
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), DemoGateway(), DemoGateway())
    with TestClient(app) as c:
        a, b = ({"Authorization": f"Bearer {s}"} for s in (one, two))
        plan = ok(c.post("/plans", json={"seed": 1}, headers=a))
        pid = plan["id"]
        store = ok(c.get("/profile", headers=a))["stores"][0]
        ok(c.put(f"/plans/{pid}/store", json={"store": store}, headers=a))
        ok(c.post("/groceries", json={"name": "Kaffe", "plan_id": pid}, headers=a))
        ok(c.put(f"/plans/{pid}/ticks", json={"changes": {"x 1 stk": True}}, headers=a))
        seen = ok(c.get("/plans", headers=b))[0]
        assert (seen["id"], seen["store"]) == (pid, store)
        assert ok(c.get(f"/groceries?plan_id={pid}", headers=b))["items"][0]["name"] == "Kaffe"
        assert ok(c.get(f"/plans/{pid}/ticks", headers=b))["items"] == ["x 1 stk"]
        # and may change it
        ok(c.put(f"/plans/{pid}/dinners/0/skipped", json={"skipped": True}, headers=b))
        assert ok(c.get(f"/plans/{pid}", headers=a))["dinners"][0]["skipped"]


def test_the_marks_change_only_for_what_was_changed(home):
    pid = new_plan(home)["id"]
    first = now(home, pid)
    assert now(home, pid) == first
    assert [m.split(":")[0] for m in first["plans"].values()] == [pid]
    ok(home.post("/groceries", json={"name": "Kaffe", "plan_id": pid}))
    second = now(home, pid)
    assert {k for k in first if first[k] != second[k]} == {"goods"}
    ok(home.post(f"/plans/{pid}/dinners/0/swap", json={}))
    third = now(home, pid)
    assert {k for k in first if second[k] != third[k]} == {"plans"}
    ok(home.post(f"/plans/{pid}/compare"))
    assert now(home, pid)["prices"] != third["prices"]


def test_another_household_can_neither_see_nor_change_anything(world):  # noqa: F811
    c = world
    plan = ok(c.post("/plans", json={"seed": 1}, headers=c.owner))
    pid, item = plan["id"], None
    item = ok(c.post("/groceries", json={"name": "Kaffe", "plan_id": pid}, headers=c.owner))
    item = item["items"][0]["id"]
    line = ok(c.post(f"/plans/{pid}/compare", headers=c.owner))["lines"][0]
    before = now(c, pid, headers=c.owner)
    theirs = now(c, pid, headers=c.guest)
    assert theirs["plans"] == {} and theirs["prices"] == "" and theirs["goods"] == ""
    calls = [
        ("PUT", f"/plans/{pid}/store", {"store": "nemlig"}),
        ("PUT", f"/plans/{pid}/ticks", {"changes": {"x": True}}),
        ("GET", f"/plans/{pid}/ticks", None),
        ("POST", f"/plans/{pid}/dinners/0/swap", {}),
        ("PUT", f"/plans/{pid}/dinners/0/skipped", {"skipped": True}),
        ("PUT", f"/plans/{pid}/dinners/0/leftovers", {"on": True}),
        ("POST", f"/plans/{pid}/extras", {"recipe_id": plan["dinners"][0]["recipe_id"], "day": 0}),
        ("DELETE", f"/plans/{pid}/extras/x", None),
        ("POST", f"/plans/{pid}/checkout", {"confirm": True}),
        ("POST", f"/plans/{pid}/cart/empty", None),
        ("POST", f"/plans/{pid}/cart/restore", {"goods": [item]}),
        ("PATCH", f"/groceries/{item}", {"quantity": 9}),
        ("DELETE", f"/groceries/{item}", None),
        ("GET", f"/substitutes?store=nemlig&plan_id={pid}&line={line}", None),
    ]
    for method, path, body in calls:
        res = c.request(method, path, json=body, headers=c.guest)
        assert res.status_code == 404, (method, path, res.text)
        assert c.request(method, path, json=body).status_code == 401, path
    assert c.get("/household/now").status_code == 401
    assert now(c, pid, headers=c.owner) == before


def test_two_phones_never_overwrite_the_same_dish_unseen(home):
    plan = new_plan(home)
    pid, was = plan["id"], plan["dinners"][1]["recipe_id"]
    swap = f"/plans/{pid}/dinners/1/swap"
    changed = ok(home.post(swap, json={"was": was}))["dinners"][1]
    assert changed["recipe_id"] != was
    late = home.post(swap, json={"was": was})
    assert late.status_code == 409 and changed["name"] in late.json()["detail"]
    for path, body in [("skipped", {"skipped": True}), ("leftovers", {"on": True})]:
        res = home.put(f"/plans/{pid}/dinners/1/{path}", json={**body, "was": was})
        assert res.status_code == 409
    assert ok(home.get(f"/plans/{pid}"))["dinners"][1]["recipe_id"] == changed["recipe_id"]
    # another day is no conflict, and both changes are kept
    ok(home.post(f"/plans/{pid}/dinners/3/swap", json={"was": plan["dinners"][3]["recipe_id"]}))
    assert ok(home.get(f"/plans/{pid}"))["dinners"][1]["recipe_id"] == changed["recipe_id"]


def test_a_new_plan_is_not_replaced_or_changed_unseen(home):
    old = new_plan(home)
    ok(home.put(f"/plans/{old['id']}/store", json={"store": "nemlig"}))
    week = {"seed": 2, "week_start": old["week_start"]}
    assert home.post("/plans", json={**week, "replaces": None}).status_code == 409
    new = ok(home.post("/plans", json={**week, "replaces": old["id"]}))
    assert new["store"] == "nemlig"  # still where they shop
    assert home.post("/plans", json={**week, "replaces": old["id"]}).status_code == 409
    for method, path, body in [
        ("POST", "dinners/0/swap", {}), ("PUT", "dinners/0/skipped", {"skipped": True}),
        ("POST", "checkout", {"confirm": True}),
    ]:  # fmt: skip
        res = home.request(method, f"/plans/{old['id']}/{path}", json=body)
        assert res.status_code == 409, path


def test_two_who_press_plus_both_count(home):
    pid = new_plan(home)["id"]
    item = ok(home.post("/groceries", json={"name": "Kaffe", "plan_id": pid}))["items"][0]["id"]
    for _ in range(2):
        res = home.patch(f"/groceries/{item}", json={"plan_id": pid, "quantity": 2, "was": 1})
    assert ok(res)["items"][0]["quantity"] == 3


# Sold out ---------------------------------------------------------------------------------------


def found(name, price="10", status="safe", **more):
    gluten = {"status": status, "reason": ""}
    return Found(store="nemlig", id=name, name=name, title=name, price=price, gluten=gluten, **more)


def test_only_the_right_food_without_gluten_is_suggested():
    products = [
        found("Spinat", "15"), found("Hel spinat", "9", "uncertain"), found("Spinatlasagne"),
        found("Spinat i flødesauce", status="contains"), found("Frisk spinat", available=False),
    ]  # fmt: skip
    assert substitutes.pick_out("spinat", products)[0].name == "Spinat"
    names = {f.name for f in substitutes.pick_out("spinat", products)}
    assert names <= {"Spinat", "Hel spinat"}


def test_near_kinds():
    assert substitutes.near("babyspinat")[0] == "spinat"
    assert substitutes.near("Hakket oksekød 8-12%")
    assert substitutes.near("glutenfrit brød") == ()
    for name, others in substitutes._NEAR.items():
        if "glutenfri" in name:
            assert all("glutenfri" in o for o in others)


def missing(home, gw):
    plan = new_plan(home)
    lines = ok(home.get(f"/plans/{plan['id']}/shopping-list"))["lines"]
    line = next(
        i for i in lines
        if substitutes.near(basket.item_name(i)) and basket.item_name(i) != "aubergine"  # no stand-in
    )  # fmt: skip
    gw.gone = basket.item_name(line)
    ok(home.post(f"/plans/{plan['id']}/compare"))
    return plan["id"], line


def test_a_sold_out_product_gets_a_suggestion_that_can_be_bought(home, gw):
    pid, line = missing(home, gw)
    ask = {"store": "nemlig", "plan_id": pid, "line": line}
    [first, *_] = ok(home.get("/substitutes", params=ask))
    assert first["gluten"]["status"] != "contains"
    product = {k: first[k] for k in ("store", "id", "name", "size", "brand")}
    answer = ok(home.post("/picks", json={
        "plan_id": pid, "line": line, "store": "nemlig", "product": product}))  # fmt: skip
    quote = next(q for q in answer["comparison"]["stores"] if q["store"] == "nemlig")
    bought = next(ln for ln in quote["lines"] if ln["item"] == line)
    assert bought["product"]["id"] == first["id"] and bought["picked"]
    assert answer["favourite_products"] == []  # this time only
    assert home.get("/substitutes", params=ask).status_code == 404  # nothing is missing now


def test_what_they_avoid_is_never_suggested(home, gw):
    pid, line = missing(home, gw)
    profile = Profile(**ok(home.get("/profile")))
    profile.dislikes = list(substitutes.near(gw.gone))
    ok(home.put("/profile", json=profile.model_dump(mode="json")))
    ok(home.post(f"/plans/{pid}/compare"))
    ask = {"store": "nemlig", "plan_id": pid, "line": line}
    assert ok(home.get("/substitutes", params=ask)) == []


# The cart in the app ------------------------------------------------------------------------------


def test_the_emptied_cart_keeps_the_dishes_and_can_be_undone(home, gw):
    plan = new_plan(home)
    pid = plan["id"]
    for name in ("Kaffe", "Mælk", "Sæbe"):
        ok(home.post("/groceries", json={"name": name, "plan_id": pid}))
    before = ok(home.post(f"/plans/{pid}/compare"))
    goods = ok(home.get(f"/groceries?plan_id={pid}"))["items"]
    gone = ok(home.post(f"/plans/{pid}/cart/empty"))
    assert gone["plan"]["emptied"] and gone["plan"]["dinners"] == plan["dinners"]
    assert ok(home.get(f"/groceries?plan_id={pid}"))["items"] == []
    assert ok(home.get(f"/plans/{pid}/shopping-list"))["lines"] == []
    empty = ok(home.get(f"/plans/{pid}/compare"))
    assert all(q["lines"] == [] for q in empty["stores"])
    res = home.post(f"/plans/{pid}/checkout", json={"confirm": True, "store": "nemlig"})
    assert res.status_code == 422 and gw.carts["nemlig"] == {}

    # goods added afterwards are bought without the dishes
    ok(home.post("/groceries", json={"name": "Kaffe", "plan_id": pid}))
    only = ok(home.post(f"/plans/{pid}/compare"))
    for q, old in zip(only["stores"], before["stores"], strict=True):
        assert len(q["lines"]) == 1 and q["lines"][0]["grocery"] and q["fees"] == old["fees"]

    [kaffe] = ok(home.get(f"/groceries?plan_id={pid}"))["items"]
    ok(home.delete(f"/groceries/{kaffe['id']}?plan_id={pid}"))
    back = ok(home.post(f"/plans/{pid}/cart/restore", json={"goods": gone["goods"]}))
    assert not back["emptied"]
    assert ok(home.get(f"/groceries?plan_id={pid}"))["items"] == goods
    assert ok(home.get(f"/plans/{pid}/shopping-list"))["lines"] == before["lines"]


def test_the_cart_tells_what_is_from_another_week(home, gw):
    first = new_plan(home)
    ok(home.post(f"/plans/{first['id']}/compare"))
    ok(home.post(f"/plans/{first['id']}/checkout", json={"confirm": True, "store": "nemlig"}))
    gw.carts["nemlig"]["egen"] = 1
    seen = ok(home.get(f"/carts/nemlig?plan_id={first['id']}"))
    assert len(seen["own"]) == 1 and seen["other_weeks"] == []  # replaced, never doubled
    week = (date.fromisoformat(first["week_start"]) + timedelta(days=7)).isoformat()
    second = new_plan(home, week_start=week)
    seen = ok(home.get(f"/carts/nemlig?plan_id={second['id']}"))
    assert len(seen["own"]) == 1 and len(seen["other_weeks"]) == len(seen["lines"]) - 1


def test_portions_are_not_changed_on_a_dish_somebody_else_swapped(home):
    plan = new_plan(home)
    day = next(n for n, d in enumerate(plan["dinners"]) if not d["leftover"] and not d["skipped"])
    url = f"/plans/{plan['id']}/dinners/{day}/portions"
    dish = plan["dinners"][day]["recipe_id"]
    assert home.put(url, json={"portions": 5, "was": "en-anden"}).status_code == 409
    changed = home.put(url, json={"portions": 5, "was": dish}).json()
    assert changed["dinners"][day]["portions"] == 5
    for wrong in (0, 2.5, 51):
        assert home.put(url, json={"portions": wrong}).status_code == 422


def test_going_to_the_store_is_asked_about_until_somebody_answers(home):
    pid = new_plan(home)["id"]
    url = f"/plans/{pid}/sent"
    assert ok(home.put(url, json={"later": True}))["sent"] is None  # nobody has been there
    sent = ok(home.put(url, json={"store": "rema1000"}))
    assert sent["sent"]["store"] == "rema1000" and sent["purchase"] is None
    assert ok(home.put(url, json={"later": True}))["sent"]["later"]
    assert ok(home.put(url, json={"store": "rema1000"}))["sent"]["later"] is None  # a new trip
    ok(home.put(f"/plans/{pid}/purchase", json={"store": "rema1000"}))
    undone = ok(home.delete(f"/plans/{pid}/purchase"))
    assert undone["purchase"] is None and undone["sent"]["later"]  # do not ask at once
    assert home.put(url, json={"store": "https://ond.dk"}).status_code == 422
    assert ok(home.post(f"/plans/{pid}/cart/empty"))["plan"]["sent"] is None
