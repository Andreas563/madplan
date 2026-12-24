"""Ordinary goods for those who said that nobody avoids gluten, and never for anybody else."""

import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from madplan import allergens, allergy, ordinary, planner, shopping
from madplan.api import create_app
from madplan.basket import analyse
from madplan.catalog import catalog
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.gluten import GlutenStatus
from madplan.offers import parse_offers
from madplan.profile import Member, Profile, merge_profile, new_household
from madplan.recipes import DESSERTS, DINNERS, MADPAKKER, VARIANTS, WORLD, find, is_gluten_free
from madplan.storage import Storage

EVERY = [
    *DINNERS,
    *MADPAKKER,
    *DESSERTS,
    *WORLD,
    *(r for v in VARIANTS.values() for r in v.values()),
]
WITH_GLUTEN = [r.id for r in WORLD if not is_gluten_free(r) and r.kind == "aftensmad"]
MONDAY = "2026-12-28"


def friends(**more) -> Profile:
    return Profile(members=[Member(name="A"), Member(name="B")], ordinary_goods=True, **more)


# Who gets them ------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, 0, 1, "true", "ja", "", [], {}, "ordinary", 1.0])
def test_only_a_clear_yes_counts(value):
    data = {"members": [{"name": "A"}], "ordinary_goods": value}
    assert Profile.model_validate_json(json.dumps(data)).gluten_free


def test_gluten_free_is_where_everybody_starts():
    assert Profile().gluten_free and new_household().gluten_free
    # Turned off in an older version, where it made no difference. That was no answer to this.
    assert Profile.model_validate(
        {"members": [{"name": "A"}], "strict_gluten_free": False}
    ).gluten_free
    assert friends().ordinary


@pytest.mark.parametrize("who", [{"celiac": True}, {"allergies": ["gluten"]}])
def test_one_who_avoids_gluten_decides_for_all(who):
    p = Profile(members=[Member(name="A"), Member(name="B", **who)], ordinary_goods=True)
    assert p.gluten_free and p.ordinary_goods is False
    # Also when it is set on a profile that is already read.
    late = friends()
    late.members[1] = Member(name="B", **who)
    assert late.gluten_free
    # The answer is gone, so removing that person does not bring the ordinary goods back.
    assert Profile.model_validate(p.model_dump() | {"members": [{"name": "A"}]}).gluten_free


def test_two_phones_at_once_end_as_gluten_free():
    before = Profile(members=[Member(name="A"), Member(name="B")])
    now = before.model_copy(deep=True)
    now.members[1].celiac = True  # the partner's phone, a moment ago
    after = Profile.model_validate(before.model_dump() | {"ordinary_goods": True})
    assert merge_profile(before, after, now).gluten_free
    assert merge_profile(before, now, after).gluten_free


# The dishes ---------------------------------------------------------------------------------


def test_every_dish_reads_as_ordinary_and_loses_no_allergen():
    for r in EVERY:
        assert ordinary.dish(r, Profile()) is r
        d = ordinary.dish(r, friends())
        names = " ".join([d.name, *(f"{i.name} {i.shop_name}" for i in d.ingredients)]).lower()
        assert "glutenfri" not in names and "tamari " not in f"{names} "
        assert set(allergens.of(r).has) <= set(allergens.of(d).has), r.name
        assert not any("🌾" in s for s in [*d.steps, *d.guides])


def test_dishes_with_gluten_are_only_for_those_who_eat_it():
    assert WITH_GLUTEN
    for rid in WITH_GLUTEN:
        assert rid in {r.id for r in planner.dinner_pool(friends(favourite_recipes=[rid]))}
        assert rid not in {r.id for r in planner.dinner_pool(Profile(favourite_recipes=[rid]))}
    assert {c.gluten for c in catalog([], friends()).recipes} == {"ordinary"}
    assert "only_view" in {c.gluten for c in catalog([], Profile()).recipes}


def test_other_allergies_are_checked_as_before():
    p = friends()
    p.members[0].allergies = ["mælk"]
    assert p.ordinary
    milk = {"id": "1", "name": "Hvedeboller", "declaration": "Hvedemel, mælk, gær, salt"}
    assert allergy.rate("nemlig", milk, p).status == GlutenStatus.CONTAINS
    unknown = {"id": "2", "name": "Hvedeboller"}
    assert allergy.rate("nemlig", unknown, p).status == GlutenStatus.UNCERTAIN
    assert not any("mælk" in allergens.of(r).has for r in planner.dinner_pool(p))


# The products -------------------------------------------------------------------------------


def quote(item, *names):
    found = [
        {
            "id": f"p{n}",
            "name": name,
            "size": size,
            "price": price,
            "line_total": price,
            "quantity": 1,
        }
        for n, (name, size, price) in enumerate(names)
    ]
    lines = [{"item": item, "sure": True, "candidates": found}]
    return {"stores": {"nemlig": {"lines": lines, "missing": [], "fees": {}, "notes": []}}}


def chosen(raw, profile):
    line = analyse(raw, profile).stores[0].lines[0]
    return line.status, line.product and line.product.name


def test_the_ordinary_pasta_is_chosen_and_never_for_the_others():
    raw = quote(
        "pasta 500 g", ("Glutenfri penne", "500 g", "12.00"), ("Spaghetti", "500 g", "14.00")
    )
    assert chosen(raw, friends()) == ("ok", "Spaghetti")
    assert chosen(raw, Profile()) == ("ok", "Glutenfri penne")


def test_plain_food_goes_before_the_same_with_something_added():
    raw = quote(
        "kyllingebryst 500 g",
        ("Kyllingebryst marineret", "500 g", "30.00"), ("Kyllingebryst", "500 g", "45.00"),
    )  # fmt: skip
    assert chosen(raw, friends())[1] == chosen(raw, Profile())[1] == "Kyllingebryst"


def test_shared_offers_are_judged_for_each_household():
    raw = {"nemlig": [{"id": "1", "name": "Hvedemel", "price": "8.00", "category": "Kolonial"}]}
    assert parse_offers(raw, friends())[0][0].gluten.status == GlutenStatus.SAFE
    assert parse_offers(raw, Profile())[0][0].gluten.status == GlutenStatus.CONTAINS
    assert parse_offers(raw, friends())[0][0].gluten.status == GlutenStatus.SAFE
    assert "glutenfri" not in parse_offers(raw, friends())[0][0].gluten.reason.lower()


# All the way to the cart --------------------------------------------------------------------


class Shop(DemoGateway):
    """Has everything with wheat, also under innocent names, and the wheat is the cheapest."""

    def _product(self, store, name, suffix=""):
        product = super()._product(store, name, suffix)
        product["declaration"] = "Indeholder kun varen selv"
        return product

    def _with_wheat(self, item, line, store):
        good = line["candidates"][0]
        bad = {**good, "id": f"{good['id']}-hvede", "name": f"{good['name']} med hvede",
               "declaration": "Hvedemel, vand, salt", "line_total": "1.00", "price": "1.00"}  # fmt: skip
        self.products[bad["id"]] = bad
        return [bad, good]

    def _compare_basket(self, items, stores=None, images=False):
        out = super()._compare_basket(items, stores, images)
        for store, q in out["stores"].items():
            for line in q["lines"]:
                line["candidates"] = self._with_wheat(line["item"], line, store)
        return out


@pytest.fixture
def shop(tmp_path):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    gateway = Shop()
    app = create_app(settings, gateway)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        yield c, gateway, Storage(tmp_path)


def in_cart(gateway):
    return [gateway.products[p]["name"].lower() for cart in gateway.carts.values() for p in cart]


def to_the_cart(c, plan, status=200):
    c.post(f"/plans/{plan['id']}/compare")
    res = c.post(f"/plans/{plan['id']}/checkout", json={"confirm": True, "store": "nemlig"})
    assert res.status_code == status, res.text
    return res.json()


GLUTEN = ("hvede", "rugbrød", "spaghetti", "sojasauce")


def check_gluten_free(names):
    assert names
    for name in names:
        assert not any(g in name for g in GLUTEN) or "glutenfri" in name, name


def test_a_household_like_ours_from_plan_to_cart(shop):
    """Two adults, one with coeliac disease, and a baby. Whatever is written in the answer."""
    c, gateway, storage = shop
    profile = json.loads(Profile().model_dump_json())
    for answer in (False, True, "ja", None):
        storage.root.joinpath("profile.json").write_text(
            json.dumps(profile | {"ordinary_goods": answer})
        )
        assert c.get("/profile").json()["ordinary_goods"] is False
        plan = c.post("/plans", json={"seed": 3, "week_start": MONDAY}).json()
        assert plan["ordinary"] is False
        assert all(is_gluten_free(find(d["recipe_id"])) for d in plan["dinners"])
        for item in c.get(f"/plans/{plan['id']}/shopping-list").json()["items"]:
            assert item["gluten"]["status"] != "contains"
        to_the_cart(c, plan)
        check_gluten_free(in_cart(gateway))


def go_ordinary(c, **more):
    profile = c.get("/profile").json()
    members = [{"name": "A"}, {"name": "B"}]
    body = profile | {"members": members, "ordinary_goods": True} | more
    assert c.put("/profile", json=body).json()["ordinary_goods"] is True


def someone_avoids_gluten(c):
    before = c.get("/profile").json()
    after = json.loads(json.dumps(before))
    after["members"][1]["celiac"] = True
    now = c.patch("/profile", json={"before": before, "after": after}).json()
    assert now["ordinary_goods"] is False


def test_gluten_turned_on_later_counts_at_once(shop):
    c, gateway, storage = shop
    go_ordinary(c, favourite_recipes=WITH_GLUTEN)
    plan = c.post(
        "/plans", json={"seed": 3, "week_start": MONDAY, "keep": {"0": WITH_GLUTEN[0]}}
    ).json()
    assert plan["ordinary"] is True and plan["dinners"][0]["recipe_id"] == WITH_GLUTEN[0]
    to_the_cart(c, plan)
    assert any("hvede" in n for n in in_cart(gateway))
    assert c.get(f"/plans/{plan['id']}/checkout").json()["outdated"] is False
    # They approve a product while the gluten does not matter, and pin another.
    wheat = next(p for p in gateway.products if p.endswith("-hvede"))
    body = {
        "store": "nemlig",
        "product_id": wheat,
        "name": "x",
        "gluten_checked": True,
        "known_gluten": "hvede",
    }
    c.post("/profile/approved-products", json=body)
    pin = {"store": "nemlig", "id": "nemlig-rugbrød-0", "name": "Solsikkerugbrød"}
    c.post("/groceries", json={"name": "Rugbrød", "plan_id": plan["id"], "product": pin})
    c.post(f"/groceries/prices?plan_id={plan['id']}")

    someone_avoids_gluten(c)
    assert storage.load_profile().approvals() == {}
    assert c.get(f"/plans/{plan['id']}/checkout").json()["outdated"] is True
    old = c.get(f"/plans/{plan['id']}/compare")  # the old prices are gone
    assert old.status_code == 404 or old.json() is None
    listed = c.get(f"/plans/{plan['id']}/shopping-list").json()
    planned = {d["recipe_id"] for d in plan["dinners"]} & set(WITH_GLUTEN)
    assert {x["recipe_id"] for x in listed["conflicts"]} == planned and planned
    assert all(x["allergens"] == ["gluten"] for x in listed["conflicts"])
    refused = c.post(f"/plans/{plan['id']}/checkout", json={"confirm": True, "store": "nemlig"})
    assert refused.status_code == 409
    to_the_cart(c, plan)  # with new prices, and what was there from before is taken out
    check_gluten_free(in_cart(gateway))
    made = c.post("/plans", json={"seed": 4, "week_start": MONDAY}).json()
    assert all(is_gluten_free(find(d["recipe_id"])) for d in made["dinners"])
    assert (
        c.post(
            f"/plans/{made['id']}/dinners/1/swap", json={"recipe_id": WITH_GLUTEN[0]}
        ).status_code
        == 422
    )


def test_leftovers_and_a_bought_week_from_before(shop):
    c, _, storage = shop
    go_ordinary(c)
    plan = c.post("/plans", json={"seed": 3, "week_start": MONDAY}).json()
    assert c.put(f"/plans/{plan['id']}/purchase", json={}).json()["ordinary"] is True
    after = c.post("/plans", json={"seed": 5, "week_start": "2027-01-04"}).json()
    assert after["carried"]
    before = shopping.build(storage.load_plan(after["id"]), storage.load_profile()).items
    someone_avoids_gluten(c)
    kept = storage.load_plan(after["id"])
    assert planner.usable_leftovers(kept, storage.load_profile()) == []
    # Nothing is counted as "we have that", so there is at least as much to buy.
    now = shopping.build(kept, storage.load_profile()).items
    assert sum(i.amount for i in now) >= sum(i.amount for i in before)
    assert c.get(f"/plans/{plan['id']}").json()["ordinary"] is True  # what they have at home
    new = c.post("/plans", json={"seed": 6, "week_start": "2027-01-04"}).json()
    assert new["carried"] == [] and new["ordinary"] is False


def test_bought_gluten_free_after_all_counts_on_nothing_from_before(shop):
    c, _, _ = shop
    go_ordinary(c)
    plan = c.post("/plans", json={"seed": 3, "week_start": MONDAY}).json()
    assert plan["left_after"]
    someone_avoids_gluten(c)
    to_the_cart(c, plan)
    done = c.put(f"/plans/{plan['id']}/purchase", json={"store": "nemlig"}).json()
    assert done["ordinary"] is False and done["carried"] == done["left_after"] == []


def test_own_recipes_work_for_both(shop):
    c, _, storage = shop
    go_ordinary(c)
    draft = {
        "name": "Kødsovs",
        "ingredients": "400 g spaghetti\n500 g hakket oksekød",
        "steps": "Kog pastaen",
    }
    checked = c.post("/recipes/own/check", json=draft).json()
    assert [ln["status"] for ln in checked["lines"]] == ["ok", "ok"]
    own = c.post("/recipes/own", json=draft).json()
    assert is_gluten_free(find(own["id"], storage.load_recipes()))  # saved so it still works later
    assert "glutenfri" not in json.dumps(c.get(f"/recipes/{own['id']}").json()["ingredients"])
    someone_avoids_gluten(c)
    assert "glutenfri" in json.dumps(c.get(f"/recipes/{own['id']}").json()["ingredients"])


def test_prices_are_lower_for_ordinary_goods():
    """What it is for: the same line, without paying for the gluten-free kind."""
    raw = quote("brød 1 stk", ("Glutenfrit brød", "350 g", "34.00"), ("Landbrød", "800 g", "20.00"))
    total = analyse(raw, friends()).stores[0].lines[0].product.line_total
    assert total == Decimal("20.00")
