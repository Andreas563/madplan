"""Ready meals as dinners in the plan, from the night's catalogue."""

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from madplan import choices, menus, planner, ready, shopping
from madplan.api import create_app
from madplan.catalogue import Catalogue, Product
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, Profile

MONDAY = dt.date(2027, 1, 4)


def meal(pid, name, price="35.00", size="400 g", **more):
    return Product("nemlig", pid, name, price, size=size, category="Færdig mad",
                   place="Færdig mad > Middagsretter", **more)  # fmt: skip


SALE = {"before_price": "50.00", "offer_text": "Tilbud"}
GOODS = [
    meal("1", "Butter Chicken med ris", labels=("Glutenfri",)),
    meal("2", "Tikka masala", "25.00", labels=("Glutenfri",), **SALE),
    meal("3", "Lasagne", labels=("Glutenfri",)),
    meal("4", "Boller i karry med ris", "15.00", **SALE),  # wheat in the list
    meal("5", "Mørbradgryde", "15.00", **SALE),  # nothing says whether it has gluten
    meal("6", "Tomatsuppe", size="1000 g", labels=("Glutenfri",)),
    meal("7", "Hyldebærsuppe", "9.00", labels=("Glutenfri",), **SALE),  # no dinner
    meal("8", "Rejecurry med ris", labels=("Glutenfri",)),
    meal("9", "Gullaschsuppe", labels=("Glutenfri",), available=False),
    Product("nemlig", "20", "Rugbrød", "20.00", category="Brød"),
]


@pytest.fixture
def goods(tmp_path):
    found = Catalogue(tmp_path / "c.sqlite")
    found.replace("nemlig", GOODS)
    found.put_lists("nemlig", {
        "4": ("Kød, HVEDEMEL, karry", False), "8": ("Ris, REJER, karry", True),
        "2": ("Kylling, tomat, FLØDE", True),
    })  # fmt: skip
    return found


@pytest.fixture
def client(tmp_path, goods):
    app = create_app(
        Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway(), goods=goods
    )
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def who(**more):
    return Profile(members=[Member(name="A", celiac=True, **more), Member(name="B")])


def names(goods, profile):
    return [m.name for m in menus.meals(goods, profile, "nemlig")]


def test_only_what_is_sure_is_suggested_and_offers_first(goods):
    found = names(goods, who())
    assert found[0] == "Tikka masala"
    assert set(found) == {
        "Tikka masala",
        "Butter Chicken med ris",
        "Lasagne",
        "Tomatsuppe",
        "Rejecurry med ris",
    }


def test_allergies_and_dislikes_are_left_out(goods):
    assert "Rejecurry med ris" not in names(goods, who(allergies=["krebsdyr"]))
    assert "Tikka masala" not in names(goods, who(dislikes=["kylling"]))  # only in the list


def make(goods, n, profile=None, **more):
    profile = profile or who()
    meals = menus.meals(goods, profile, "nemlig")
    plan = planner.make_plan(
        profile, [], week_start=MONDAY, seed=1, ready_dinners=n, meals=meals, **more
    )
    return choices.remember(plan, [ready.recipe_of(m) for m in meals]), profile


def test_the_plan_gets_as_many_as_asked_for_and_buys_exactly_those(goods):
    plan, profile = make(goods, 2)
    days = [d for d in plan.dinners if ready.is_ready(d.recipe_id)]
    assert [d.name for d in days].count("Tikka masala") == 1 and len(days) == 2
    offer = next(d for d in days if d.name == "Tikka masala")
    assert offer.reason == "Færdigret på tilbud." and offer.offers[0].store == "nemlig"
    assert set(plan.ready) == {d.recipe_id for d in days}
    assert plan.picks["tikka masala"]["nemlig"].id == "2"
    lines = shopping.build(plan, profile, choices.for_household(profile, [], plan)).lines
    assert any(line.startswith("Tikka masala") for line in lines)


def test_without_asking_there_are_none(goods):
    plan, _ = make(goods, 0)
    assert not plan.ready and not any(ready.is_ready(d.recipe_id) for d in plan.dinners)


def test_it_says_when_there_are_not_enough(goods):
    plan, _ = make(goods, 7, days=7)
    assert sum(ready.is_ready(d.recipe_id) for d in plan.dinners) == 5
    assert any("færdigretter" in w for w in plan.warnings)


def test_one_with_flour_by_its_name_is_asked_for_as_gluten_free():
    recipe = ready.recipe_of(ready.meal_of(
        {"store": "nemlig", "id": "3", "name": "Lasagne", "size": "400 g", "price": "35", "offer_text": None},
        "Lasagne", None, False,
    ))  # fmt: skip
    assert recipe.name == "Lasagne" and recipe.ingredients[0].name == "glutenfri lasagne"
    assert recipe.ingredients[0].amount == 1600


def swap(client, plan, day, **body):
    return client.post(f"/plans/{plan['id']}/dinners/{day}/swap", json=body)


def test_choose_one_for_a_day_and_go_back_again(client):
    plan = ok(client.post("/plans", json={"seed": 1, "week_start": "2027-01-04"}))
    new = ok(swap(client, plan, 2, ready={"store": "nemlig", "id": "3"}))
    assert new["dinners"][2]["name"] == "Lasagne" and new["picks"]["glutenfri lasagne"]
    recipe = ok(client.get(f"/recipes/{new['dinners'][2]['recipe_id']}?plan_id={plan['id']}"))
    assert recipe["ready"]["id"] == "3"
    assert (
        client.put(f"/plans/{plan['id']}/dinners/2/leftovers", json={"on": True}).status_code == 422
    )
    back = ok(swap(client, new, 2))
    assert not back["dinners"][2]["recipe_id"].startswith("faerdig.")
    assert back["ready"] == {} and back["picks"] == {}


@pytest.mark.parametrize(
    "wanted",
    [
        {"store": "nemlig", "id": "4"},  # gluten
        {"store": "nemlig", "id": "20"},  # no ready meal
        {"store": "nemlig", "id": "x' OR 1=1"},
        {"store": "rema1000", "id": "1"},  # not one of their stores
        {"store": "x", "id": "1"},
    ],
)
def test_what_may_not_be_a_dinner_is_refused(client, wanted):
    plan = ok(client.post("/plans", json={"seed": 1, "week_start": "2027-01-04"}))
    assert swap(client, plan, 2, ready=wanted).status_code == 422
    assert ok(client.get(f"/plans/{plan['id']}"))["ready"] == {}


def test_the_whole_way_and_a_plan_made_again(client):
    body = {"seed": 1, "week_start": "2027-01-04", "ready_dinners": 2}
    plan = ok(client.post("/plans", json=body))
    assert len(plan["ready"]) == 2
    again = ok(client.post("/plans", json={**body, "avoid": list(plan["ready"])}))
    assert len(again["ready"]) == 2 and not set(again["ready"]) & set(plan["ready"])
    none = ok(client.post("/plans", json={**body, "ready_dinners": 0}))
    assert none["ready"] == {} and none["picks"] == {}
    assert client.post("/plans", json={**body, "ready_dinners": 15}).status_code == 422
