"""Days that passed before anything was bought: no dishes, no goods and no leftovers from them."""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import offers, planner, shopping
from madplan.allergens import conflicts
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import MADPAKKER, find, is_gluten_free
from madplan.storage import Storage

MONDAY = date(2027, 1, 4)
REAL_TODAY = planner.today  # before conftest.py pins the day
TUESDAY, WEDNESDAY, THURSDAY = (MONDAY + timedelta(days=n) for n in (1, 2, 3))


def profile(madpakke=False, **more):
    return Profile(
        members=[Member(name="A", madpakke=madpakke), Member(name="B", celiac=True, **more)],
        rules=PlanRules(offers_only=False),
    )


def used_in(plan, who):
    return {dish for i in shopping.build(plan, who).items for dish in i.used_in}


@pytest.fixture
def doubled():
    """Tuesday's dinner is also Wednesday's, and there are madpakker."""
    who = profile(madpakke=True)
    plan = planner.make_plan(who, [], week_start=MONDAY, seed=3, leftover_dinners=0)
    return planner.set_leftovers(plan, 1, True, who), who


def test_a_plan_from_monday_first_bought_on_wednesday(doubled):
    plan, who = doubled
    before = plan.model_dump()
    new = planner.drop_passed(plan, WEDNESDAY, who)
    assert plan.model_dump() == before
    monday, tuesday, wednesday = new.dinners[:3]
    assert monday.passed and monday.skipped and tuesday.passed and tuesday.skipped
    assert wednesday.moved and not wednesday.leftover
    assert wednesday.cook_portions >= wednesday.portions > 0
    assert wednesday.reason == "Laves i dag, fordi der ikke var købt ind til tirsdag."
    names = used_in(new, who)
    assert monday.name not in names and wednesday.name in names
    assert not any(m.leftovers_from for m in new.madpakker if m.date == WEDNESDAY)
    assert planner.drop_passed(new, WEDNESDAY, who) is new


def test_the_madpakke_of_a_passed_evening_comes_from_the_library():
    who = profile(madpakke=True)
    for seed in range(20):
        plan = planner.make_plan(who, [], week_start=MONDAY, seed=seed, leftover_dinners=0)
        if any(m.leftovers_from and m.date == WEDNESDAY for m in plan.madpakker):
            break
    new = planner.drop_passed(plan, WEDNESDAY, who)
    mine = next(m for m in new.madpakker if m.date == WEDNESDAY)
    assert mine.recipe_id in {r.id for r in MADPAKKER} and mine.leftovers_from is None


def test_madpakker_on_passed_days_are_not_bought():
    who = profile(madpakke=True)
    who.rules.leftovers_for_madpakke = False
    plan = planner.make_plan(who, [], week_start=MONDAY, seed=1)
    new = planner.drop_passed(plan, date(2027, 1, 8), who)  # only Friday's is left
    left = {m.name for m in new.madpakker if m.date == date(2027, 1, 8)}
    assert {m.name for m in new.madpakker} & used_in(new, who) == left


def test_bought_or_over_stays_as_it_is(doubled):
    plan, who = doubled
    assert planner.drop_passed(plan, MONDAY, who) is plan
    assert planner.drop_passed(plan, MONDAY + timedelta(days=7), who) is plan
    plan.purchase = planner.Purchase(store="nemlig", at=plan.created)
    assert planner.drop_passed(plan, WEDNESDAY, who) is plan


def test_taken_back_is_the_same_plan_and_their_own_choice_stays(doubled):
    plan, who = doubled
    plan, _ = planner.set_skipped(plan, 0, True, who)
    new = planner.drop_passed(plan, THURSDAY, who)
    assert new.dinners[0].left_out and not new.dinners[1].left_out
    back = planner.take_back_passed(new, who)
    keys = {"dinners", "madpakker"}
    assert back.model_dump(include=keys) == plan.model_dump(include=keys)


def test_only_what_still_keeps_is_taken_off_the_list(doubled):
    plan, who = doubled
    plan.carried = [
        planner.CarryItem(name="fløde", unit="ml", amount=100, good_until=1),
        planner.CarryItem(name="ris", unit="g", amount=100, good_until=30),
    ]
    new = planner.drop_passed(plan, WEDNESDAY, who)
    assert [c.name for c in planner.usable_leftovers(new, who)] == ["ris"]
    new.dinners[0].had = True  # then we cannot know what is left of it
    assert planner.usable_leftovers(new, who) == []


def test_days_they_had_count_as_eaten(doubled):
    plan, who = doubled
    new = planner.drop_passed(plan, WEDNESDAY, who)
    later = MONDAY + timedelta(days=7)
    assert planner.eaten_dishes([new], later) == {}
    new.dinners[0].had = True
    assert planner.eaten_dishes([new], later) == {new.dinners[0].recipe_id: MONDAY}
    ago = planner.last_dinners(new, later)
    assert -7 in ago and -6 not in ago


def test_the_day_is_the_danish_one(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat("2027-01-05T23:30:00+00:00").astimezone(tz)

    monkeypatch.setattr(planner, "datetime", Clock)
    assert REAL_TODAY() == WEDNESDAY
    assert offers.DENMARK.key == "Europe/Copenhagen"


# In the app --------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    gw = DemoGateway()
    with TestClient(create_app(settings, gw), headers={"Authorization": "Bearer t"}) as c:
        c.gw, c.store = gw, Storage(tmp_path)
        c.day = lambda day: monkeypatch.setattr(planner, "today", lambda: day)
        c.day(MONDAY)
        yield c


def ok(res):
    assert res.is_success, res.text
    return res.json()


def make(c, start=MONDAY, seed=1, **more):
    body = {"seed": seed, "week_start": start.isoformat(), "leftover_dinners": 0, **more}
    return ok(c.post("/plans", json=body))


def fill(c, plan, day):
    """Fill the cart as on ``day``, late in the evening in UTC the day before."""
    url = f"/plans/{plan['id']}"
    ok(c.post(f"{url}/compare"))
    ok(c.post(f"{url}/checkout", json={"confirm": True, "store": "nemlig"}))
    order = c.store.load_orders(plan["week_start"])["nemlig"]
    at = f"{day - timedelta(days=1)}T23:30:00+00:00"
    c.store.save_order(order.model_copy(update={"filled_at": at}))


def passed(plan):
    return [n for n, d in enumerate(plan["dinners"]) if d["passed"]]


def test_days_go_when_the_plan_is_read_and_nothing_is_written(client):
    url = f"/plans/{make(client)['id']}"
    client.day(WEDNESDAY)
    plan = ok(client.get(url))
    assert passed(plan) == [0, 1]
    assert passed(ok(client.get("/plans"))[0]) == [0, 1]
    assert not client.store.load_plan(plan["id"]).passed_dates()
    dishes = {n for i in ok(client.get(f"{url}/shopping-list"))["items"] for n in i["used_in"]}
    assert not dishes & {d["name"] for d in plan["dinners"][:2]}
    for path in ("swap", "skipped"):
        call = client.post if path == "swap" else client.put
        res = call(f"{url}/dinners/0/{path}", json={"skipped": False} if path != "swap" else {})
        assert res.status_code == 422 and res.json()["detail"] == "Dagen er gået."


def test_a_cart_filled_on_monday_is_believed_until_it_is_seen_to_be_full(client):
    plan = make(client)
    url = f"/plans/{plan['id']}"
    fill(client, plan, MONDAY)
    client.day(WEDNESDAY)
    assert passed(ok(client.get(url))) == []
    assert ok(client.get(f"{url}/checkout"))["outdated"] is False
    cart = dict(client.gw.carts["nemlig"])
    seen = ok(client.post(f"{url}/checkout/check"))
    assert seen["status"] == "filled" and seen["plan_changed"] is True
    assert passed(ok(client.get(url))) == [0, 1]
    assert ok(client.get(f"{url}/checkout"))["outdated"] is True
    assert client.gw.carts["nemlig"] == cart
    assert ok(client.post(f"{url}/checkout/check"))["plan_changed"] is False


@pytest.mark.parametrize("left", [0, 1])
def test_a_cart_that_is_not_full_says_nothing_about_the_days(client, left):
    plan = make(client)
    fill(client, plan, MONDAY)
    cart = client.gw.carts["nemlig"]
    for pid in list(cart)[left:]:
        del cart[pid]
    client.day(WEDNESDAY)
    seen = ok(client.post(f"/plans/{plan['id']}/checkout/check"))
    assert seen["status"] == ("partial" if left else "empty") and not seen["plan_changed"]
    assert passed(ok(client.get(f"/plans/{plan['id']}"))) == []


def test_filling_again_on_a_later_day_asks_for_new_prices_first(client):
    plan = make(client)
    url = f"/plans/{plan['id']}"
    fill(client, plan, MONDAY)
    client.day(WEDNESDAY)
    body = {"confirm": True, "store": "nemlig"}
    assert client.post(f"{url}/checkout", json=body).status_code == 409
    assert passed(ok(client.get(url))) == [0, 1]
    ok(client.post(f"{url}/compare"))
    ok(client.post(f"{url}/checkout", json=body))


def test_bought_with_and_without_the_days_that_passed(client):
    plan = make(client)
    url = f"/plans/{plan['id']}"
    client.day(WEDNESDAY)
    assert passed(ok(client.put(f"{url}/purchase", json={}))) == [0, 1]
    back = ok(client.put(f"{url}/dinners/0/skipped", json={"skipped": False}))["plan"]
    assert not back["dinners"][0]["passed"] and not back["dinners"][0]["skipped"]
    assert passed(ok(client.request("DELETE", f"{url}/purchase"))) == [0, 1]
    whole = ok(client.put(f"{url}/purchase", json={"all_days": True}))
    # What to freeze follows the day it was bought, which is the real clock here.
    assert [d | {"freeze": []} for d in whole["dinners"]] == [
        d | {"freeze": []} for d in plan["dinners"]
    ]
    client.day(THURSDAY)
    assert ok(client.get(url)) == whole


def test_a_new_plan_in_the_middle_of_the_week_starts_today(client):
    client.day(WEDNESDAY)
    plan = make(client)
    assert plan["week_start"] == WEDNESDAY.isoformat()
    assert len(plan["dinners"]) == plan["days"] == 5
    assert not plan["dinners"][0]["leftover"]


@pytest.mark.parametrize("bought", [False, True])
def test_made_again_in_the_middle_of_the_week(client, bought):
    old = make(client)
    client.put(f"/plans/{old['id']}/dinners/1/skipped", json={"skipped": True})
    client.put(f"/plans/{old['id']}/dinners/4/skipped", json={"skipped": True})
    dessert = next(r for r in client.get("/recipes").json() if r["kind"] == "dessert")
    extra = {"recipe_id": dessert["id"], "day": 5}
    ok(client.post(f"/plans/{old['id']}/extras", json=extra))
    if bought:
        ok(client.put(f"/plans/{old['id']}/purchase", json={}))
    client.day(WEDNESDAY)
    keep = {"0": old["dinners"][0]["recipe_id"], "3": old["dinners"][3]["recipe_id"]}
    new = make(client, seed=2, keep=keep, days=7, leftover_dinners=2, madpakke=True)
    assert new["week_start"] == old["week_start"] and new["days"] == 7
    assert [d["date"] for d in new["dinners"]] == [d["date"] for d in old["dinners"]]
    assert passed(new) == [0, 1]
    assert [d["had"] for d in new["dinners"]] == [bought] + [False] * 6
    assert [n for n, d in enumerate(new["dinners"]) if d["skipped"]] == [0, 1, 4]
    assert new["dinners"][3]["recipe_id"] == keep["3"]
    assert not new["dinners"][2]["leftover"]
    assert new["extras"][0]["name"] == dessert["name"]
    first = next(m for m in new["madpakker"] if m["date"] >= WEDNESDAY.isoformat())
    assert min(m["date"] for m in new["madpakker"]) == first["date"] == WEDNESDAY.isoformat()
    assert first["leftovers_from"] is None
    if bought:  # eaten on Monday, so not again
        assert keep["0"] not in [d["recipe_id"] for d in new["dinners"][2:]]
    assert ok(client.get(f"/plans/{new['id']}")) == new


def test_new_dishes_keep_the_rules_on_gluten_and_allergies():
    who = profile(madpakke=True, allergies=["mælk"])
    assert who.allergies()
    for seed in range(8):
        plan = planner.make_plan(who, [], week_start=MONDAY, seed=seed, leftover_dinners=3)
        for n in range(1, 7):
            new = planner.drop_passed(plan, MONDAY + timedelta(days=n), who)
            assert not new.dinners[n].leftover
            left = [d.recipe_id for d in new.dinners[n:]]
            left += [m.recipe_id for m in new.madpakker if m.recipe_id]
            for recipe in map(find, left):
                assert is_gluten_free(recipe) and not conflicts(recipe, who.allergies())
