"""A day left out: nothing is bought for it, and leftovers put themselves right."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import planner, shopping
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import find

MONDAY = date(2026, 9, 21)


def profile(madpakke=False):
    return Profile(
        members=[Member(name="A", madpakke=madpakke), Member(name="B", celiac=True)],
        rules=PlanRules(offers_only=False),
    )


def bought(plan, who):
    return {(i.name, i.unit): i.amount for i in shopping.build(plan, who).items}


def same(a, b):
    """The same plan, but for the notes on packs, which follow from it."""
    keys = {"dinners", "madpakker", "extras"}
    return a.model_dump(include=keys) == b.model_dump(include=keys)


@pytest.fixture
def doubled():
    """Monday's dinner is also Tuesday's."""
    who = profile()
    plan = planner.make_plan(who, [], week_start=MONDAY, seed=3, leftover_dinners=0)
    return planner.set_leftovers(plan, 0, True, who), who


def test_only_the_days_own_share_leaves_the_list():
    who = profile()
    plan = planner.make_plan(who, [], week_start=MONDAY, seed=5, leftover_dinners=0)
    before = shopping.build(plan, who)
    shared = [i for i in before.items if len(i.used_in) > 1]
    assert shared
    name = shared[0].used_in[0]
    day = next(n for n, d in enumerate(plan.dinners) if d.name == name)
    new, notes = planner.set_skipped(plan, day, True, who)
    after = shopping.build(new, who)
    assert notes == []
    assert not any(name in i.used_in for i in after.items)
    left = next(i for i in after.items if i.name == shared[0].name)
    assert 0 < left.amount <= shared[0].amount
    assert new.dinners[day].name == name  # still there, for when they change their mind
    again, _ = planner.set_skipped(new, day, False, who)
    assert same(again, plan) and bought(again, who) == bought(plan, who)


def test_the_day_after_cooks_when_the_day_with_double_is_left_out(doubled):
    plan, who = doubled
    new, notes = planner.set_skipped(plan, 0, True, who)
    monday, tuesday = new.dinners[:2]
    assert not tuesday.leftover and tuesday.moved
    assert tuesday.recipe_id == monday.recipe_id
    assert tuesday.cook_portions == tuesday.portions
    assert "ingen rester tirsdag" in notes[0]
    recipe = find(tuesday.recipe_id)
    ing = next(i for i in recipe.ingredients if not i.pantry)
    used = [i for i in shopping.build(new, who).items if i.name == ing.shop_name]
    assert used and recipe.name in used[0].used_in
    again, notes = planner.set_skipped(new, 0, False, who)
    assert same(again, plan)
    assert notes == ["Der er rester igen tirsdag."]


def test_leftovers_left_out_are_not_cooked(doubled):
    plan, who = doubled
    new, notes = planner.set_skipped(plan, 1, True, who)
    assert new.dinners[0].cook_portions == new.dinners[0].portions
    assert "kun mad til én dag mandag" in notes[0]
    again, _ = planner.set_skipped(new, 1, False, who)
    assert same(again, plan)


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
@pytest.mark.parametrize("back", [(0, 1), (1, 0)])
def test_both_days_left_out_and_taken_in_again_in_any_order(doubled, order, back):
    plan, who = doubled
    new = plan
    for day in order:
        new, _ = planner.set_skipped(new, day, True, who)
    name = plan.dinners[0].name
    assert not any(name in i.used_in for i in shopping.build(new, who).items)
    half, _ = planner.set_skipped(new, back[0], False, who)
    cooks = [d.cook_portions for d in half.dinners[:2] if not d.skipped]
    assert cooks == [half.dinners[0].portions]  # one evening, cooked once
    whole, _ = planner.set_skipped(half, back[1], False, who)
    assert same(whole, plan)


def test_a_new_dish_on_the_moved_day_is_kept(doubled):
    plan, who = doubled
    new, _ = planner.set_skipped(plan, 0, True, who)
    new = planner.swap_dinner(new, 1, who, seed=1)
    mine = new.dinners[1].recipe_id
    assert mine != plan.dinners[1].recipe_id
    new, notes = planner.set_skipped(new, 0, False, who)
    assert notes == []
    assert new.dinners[1].recipe_id == mine and not new.dinners[1].leftover
    assert new.dinners[0].cook_portions == new.dinners[0].portions


def test_the_madpakke_from_a_day_left_out_comes_from_the_library():
    who = profile(madpakke=True)
    plan = planner.make_plan(who, [], week_start=MONDAY, seed=4, leftover_dinners=0)
    mp = next(m for m in plan.madpakker if m.leftovers_from)
    n = plan.madpakker.index(mp)
    day = (mp.date - MONDAY).days - 1
    new, notes = planner.set_skipped(plan, day, True, who)
    assert new.madpakker[n].recipe_id and not new.madpakker[n].leftovers_from
    assert any(new.madpakker[n].name in note for note in notes)
    assert len(new.madpakker) == len(plan.madpakker)  # the day's own madpakke stays
    again, _ = planner.set_skipped(new, day, False, who)
    assert same(again, plan)


def test_a_dish_that_was_left_out_is_not_eaten(doubled):
    plan, who = doubled
    plan.purchase = planner.Purchase(store="nemlig", at=plan.created)
    later = MONDAY + timedelta(days=7)
    new, notes = planner.set_skipped(plan, 3, True, who)
    assert "allerede købt" in notes[0]
    gone = plan.dinners[3].recipe_id
    assert gone in planner.eaten_dishes([plan], later)
    assert gone not in planner.eaten_dishes([new], later)
    assert -4 not in planner.last_dinners(new, later)
    # Cooked on Tuesday instead: eaten then.
    new, _ = planner.set_skipped(plan, 0, True, who)
    eaten = planner.eaten_dishes([new], later)
    assert eaten[plan.dinners[0].recipe_id] == MONDAY + timedelta(days=1)


def test_taken_in_after_the_purchase_says_the_goods_are_missing():
    who = profile()
    plan = planner.make_plan(who, [], week_start=MONDAY, seed=5, leftover_dinners=0)
    off, _ = planner.set_skipped(plan, 2, True, who)
    off.purchase = planner.Purchase(store="nemlig", at=plan.created)
    _, notes = planner.set_skipped(off, 2, False, who)
    assert "ikke købt" in notes[0]
    plan.purchase = off.purchase  # left out after the purchase: the goods are at home
    off, _ = planner.set_skipped(plan, 2, True, who)
    assert planner.set_skipped(off, 2, False, who)[1] == []


@pytest.fixture
def client(tmp_path):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    gw = DemoGateway()
    with TestClient(create_app(settings, gw), headers={"Authorization": "Bearer t"}) as c:
        c.gw = gw
        yield c


def test_the_filled_cart_is_left_alone_until_they_fill_it_again(client):
    plan = client.post("/plans", json={"seed": 1, "leftover_dinners": 0}).json()
    url = f"/plans/{plan['id']}"
    client.post(f"{url}/compare")
    client.post(f"{url}/checkout", json={"confirm": True, "store": "nemlig"})
    cart = dict(client.gw.carts["nemlig"])
    assert client.get(f"{url}/checkout").json()["outdated"] is False

    res = client.put(f"{url}/dinners/2/skipped", json={"skipped": True})
    assert res.status_code == 200 and res.json()["plan"]["dinners"][2]["skipped"]
    assert client.gw.carts["nemlig"] == cart
    assert client.get(f"{url}/checkout").json()["outdated"] is True
    assert client.get(f"{url}/compare").status_code == 404  # the old prices do not count
    client.post(f"{url}/compare")
    client.post(f"{url}/checkout", json={"confirm": True, "store": "nemlig"})
    assert sum(client.gw.carts["nemlig"].values()) < sum(cart.values())


def test_a_day_left_out_takes_no_dishes_and_stays_out_in_a_new_plan(client):
    plan = client.post("/plans", json={"seed": 1}).json()
    url = f"/plans/{plan['id']}"
    dessert = next(r for r in client.get("/recipes").json() if r["kind"] == "dessert")
    client.post(f"{url}/extras", json={"recipe_id": dessert["id"], "day": 4})
    listed = str(client.get(f"{url}/shopping-list").json())
    assert dessert["name"] in listed
    client.put(f"{url}/dinners/4/skipped", json={"skipped": True})
    assert dessert["name"] not in str(client.get(f"{url}/shopping-list").json())
    assert client.post(f"{url}/dinners/4/swap", json={}).status_code == 422
    extra = {"recipe_id": dessert["id"], "day": 4}
    assert client.post(f"{url}/extras", json=extra).status_code == 422
    assert client.put(f"{url}/dinners/3/leftovers", json={"on": True}).status_code == 422
    assert client.put(f"{url}/dinners/99/skipped", json={"skipped": True}).status_code == 422
    new = client.post("/plans", json={"seed": 2, "week_start": plan["week_start"]}).json()
    assert [d["skipped"] for d in new["dinners"]] == [n == 4 for n in range(7)]


def test_every_day_left_out(client):
    plan = client.post("/plans", json={"seed": 1, "madpakke": False}).json()
    url = f"/plans/{plan['id']}"
    for n in range(7):
        assert client.put(f"{url}/dinners/{n}/skipped", json={"skipped": True}).is_success
    assert client.get(f"{url}/shopping-list").json()["items"] == []
    assert client.post(f"{url}/compare").status_code == 200
