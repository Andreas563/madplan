"""Days with rye bread: how many, which pålæg, and that it is gluten-free like the rest."""

import random
from datetime import date
from decimal import Decimal
from itertools import pairwise

import pytest
from fastapi.testclient import TestClient

from madplan import planner, rye, shopping
from madplan.api import create_app
from madplan.config import Settings
from madplan.declarations import Declaration
from madplan.demo import DemoGateway
from madplan.gluten import GlutenStatus, classify
from madplan.offers import OfferProduct
from madplan.ordinary import find_dish
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import find, is_gluten_free

MONDAY = date(2026, 12, 28)


def offer(name, n=1, **more):
    return OfferProduct(
        store="nemlig", id=str(n), name=name, price=Decimal(10), size="100 g",
        gluten=classify(name), **more,
    )  # fmt: skip


def who(**more):
    return Profile(members=[Member(name="A", celiac=True)], **more)


def make(profile, n=2, offers=(), **more):
    return planner.make_plan(
        profile, [], week_start=MONDAY, seed=1, rye_dinners=n, rye_offers=list(offers), **more
    )


def bread(plan):
    return [d for d in plan.dinners if rye.is_rye(d.recipe_id)]


@pytest.mark.parametrize("n", [0, 1, 3, 7])
def test_as_many_days_as_they_ask_for(n):
    plan = make(who(), n)
    assert len(bread(plan)) == n and len(plan.dinners) == 7
    assert len({d.recipe_id for d in bread(plan)}) == n


def test_the_days_are_spread_and_no_wish_is_lost():
    plan = make(who(wishes=["tacos onsdag"]), 3)
    days = [n for n, d in enumerate(plan.dinners) if rye.is_rye(d.recipe_id)]
    assert all(b - a > 1 for a, b in pairwise(days))
    assert "taco" in plan.dinners[2].name.lower()


def test_everything_is_bought_gluten_free():
    for t in rye.TOPPINGS:
        assert is_gluten_free(rye.recipe_of([t])), t.key
    items = shopping.build(make(who(), 3), who()).items
    loaf = next(i for i in items if "rugbrød" in i.name)
    assert loaf.name == "glutenfrit rugbrød" and loaf.gluten.status == GlutenStatus.SAFE
    # Pålæg is never called safe on its name: the store's ingredient list decides in the basket.
    assert all(classify(i.name).status != GlutenStatus.CONTAINS for i in items)


def test_an_offer_with_gluten_or_an_unread_one_is_no_offer():
    bad = [offer("Hamburgerryg"), offer("Rullepølse", 2)]
    bad[1].gluten = bad[1].gluten.model_copy(update={"status": GlutenStatus.CONTAINS})
    plan = make(who(), 2, bad)
    assert not any(d.offers for d in bread(plan))
    good = make(who(), 1, [*bad, offer("Rullepølse glutenfri", 3)])
    (day,) = bread(good)
    assert "rullepølse" in day.name and [h.product for h in day.offers] == ["Rullepølse glutenfri"]
    assert "På tilbud: rullepølse." in day.reason


class Lists:
    def __init__(self, lists):
        self.lists = lists

    async def fetch(self, store, ids):
        return {i: Declaration(self.lists[i]) for i in ids if i in self.lists}


async def test_the_ingredient_list_decides_about_an_offer():
    offers = [offer("Hamburgerryg", 1), offer("Rullepølse", 2), offer("Kogt skinke", 3)]
    source = Lists({"1": "Svinekød, vand, salt", "2": "Svinekød, HVEDEMEL, salt"})
    read = await rye.read_offers(source, offers, who())
    assert [o.gluten.status.value for o in read] == ["safe", "contains", "uncertain"]
    assert [o.name for o in rye.sure(read, who())] == ["Hamburgerryg"]
    # A store that does not answer never makes anything safe.
    assert not rye.sure(await rye.read_offers(None, offers, who()), who())


def test_without_an_offer_it_is_what_they_usually_buy():
    known = rye.usual(["Rullepølse", "Marinerede sild", "Kaffe"])
    assert known == {"rullepoelse", "sild"}
    (day,) = bread(make(who(), 1, usual=known))
    assert "rullepølse" in day.name and "marinerede sild" in day.name
    assert day.reason == "I plejer at købe: rullepølse og marinerede sild."


@pytest.mark.parametrize("field", ["dislikes", "never_buy"])
def test_what_they_do_not_want_is_not_there(field):
    unwanted = ["leverpostej", "makrel", "æg"]
    plan = make(who(**{field: unwanted}), 5)
    text = " ".join(d.name for d in bread(plan)).lower()
    assert len(bread(plan)) == 5 and not any(w in text.split() for w in unwanted)


def test_allergies_and_no_bread_at_all():
    fish = Profile(members=[Member(name="A", celiac=True, allergies=["fisk", "æg", "mælk"])])
    for day in bread(make(fish, 5)):
        kinds = rye.toppings_of(day.recipe_id)
        groups = {t.group for t in kinds if t.key != "rejer"}  # prawns are another allergen
        assert not groups & {"fisk", "æg", "mejeri"}
    plan = make(who(never_buy=["rugbrød"]), 2)
    assert not bread(plan) and any("Rugbrød med pålæg er ikke med" in w for w in plan.warnings)
    assert len(plan.dinners) == 7


def test_only_ids_we_make_are_dishes():
    assert find("rygbroed.aeg.makrel").name == "Glutenfrit rugbrød med æg og makrel i tomat"
    for bad in ("rygbroed", "rygbroed.", "rygbroed.makrel.aeg", "rygbroed.aeg.aeg",
                "rygbroed.<b>", "rygbroed.aeg.skiveost.makrel.laks"):  # fmt: skip
        assert find(bad) is None, bad


def test_ordinary_goods_and_back():
    home = Profile(members=[Member(name="A")], ordinary_goods=True)
    (day,) = bread(make(home, 1, [offer("Leverpostej")]))
    assert day.name.startswith("Rugbrød med") and "leverpostej" in day.name and day.offers
    assert find_dish(day.recipe_id, None, who()).name.startswith("Glutenfrit rugbrød")


def test_other_paalaeg_and_no_leftovers():
    plan = make(who(), 2)
    n = next(n for n, d in enumerate(plan.dinners) if rye.is_rye(d.recipe_id))
    new = planner.swap_dinner(plan, n, who(), seed=2)
    assert rye.is_rye(new.dinners[n].recipe_id)
    assert new.dinners[n].recipe_id not in {d.recipe_id for d in plan.dinners}
    with pytest.raises(ValueError, match="ingen rester"):
        planner.set_leftovers(plan, n, True, who())
    hot = planner.swap_dinner(plan, n, who(), recipe_id="ovnlaks-kartofler-broccoli")
    assert len(bread(hot)) == 1


def test_the_kostraad_days_are_kept():
    for seed in range(8):
        plan = planner.make_plan(who(), [], week_start=MONDAY, seed=seed, rye_dinners=5)
        found = [find(d.recipe_id) for d in plan.dinners]
        assert sum(r.protein == "fisk" for r in found) >= 2
        assert sum(r.vegetarian for r in found) >= 2


def test_no_red_meat_when_they_want_none():
    plan = make(who(rules=PlanRules(max_red_meat_dinners=0)), 4)
    kinds = [t.group for d in bread(plan) for t in rye.toppings_of(d.recipe_id)]
    assert kinds and "rødt kød" not in kinds


def test_choose_gives_nothing_when_nothing_fits():
    assert rye.choose(lambda r: False, lambda r: False, set(), set(), random.Random(1)) is None


def test_through_the_api(tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer t"}) as client:
        profile = client.get("/profile").json()
        profile["rules"]["rye_dinners"] = 2
        assert client.put("/profile", json=profile).status_code == 200
        body = {"seed": 1, "week_start": planner.next_monday().isoformat()}
        plan = client.post("/plans", json=body).json()
        days = [n for n, d in enumerate(plan["dinners"]) if rye.is_rye(d["recipe_id"])]
        assert len(days) == 2
        names = {o["product"] for n in days for o in plan["dinners"][n]["offers"]}
        assert "Spegepølse glutenfri" in names and "Hamburgerryg" not in names
        rid = plan["dinners"][days[0]]["recipe_id"]
        assert client.get(f"/recipes/{rid}?plan_id={plan['id']}").json()["steps"]
        swapped = client.post(f"/plans/{plan['id']}/dinners/{days[0]}/swap", json={}).json()
        assert rye.is_rye(swapped["dinners"][days[0]]["recipe_id"])
        assert swapped["dinners"][days[0]]["recipe_id"] != rid
        assert client.post("/plans", json={**body, "rye_dinners": 15}).status_code == 422


@pytest.mark.parametrize("seed", range(6))
def test_a_day_becomes_rye_bread_and_hot_again(seed):
    """Also when the day after, or its madpakke, should have been leftovers of the dish."""
    home = who()
    plan = planner.make_plan(
        home, [], week_start=MONDAY, seed=seed, leftover_dinners=2, madpakke=True
    )
    for n in range(7):
        new = planner.swap_dinner(plan, n, home, seed=seed, to_rye=True)
        assert rye.is_rye(new.dinners[n].recipe_id) and not new.dinners[n].leftover
        assert not any(d.leftover and rye.is_rye(d.recipe_id) for d in new.dinners)
        assert not any(rye.is_rye(m.leftovers_from or "") for m in new.madpakker)
        assert len(bread(new)) == 1  # no other day changed to bread
        assert new.dinners[n].cook_portions == new.dinners[n].portions
        used = {u for i in shopping.build(new, home).items for u in i.used_in}
        assert new.dinners[n].name in used
        back = planner.swap_dinner(new, n, home, seed=seed, to_rye=False)
        assert not bread(back) and not back.dinners[n].leftover


def test_a_day_becomes_rye_bread_through_the_api(tmp_path):
    app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer t"}) as client:
        body = {"seed": 1, "week_start": planner.next_monday().isoformat()}
        plan = client.post("/plans", json=body).json()
        meat = ("fjerkræ", "rødt kød")  # a fish or meat-free day keeps its kind
        n = next(n for n, d in enumerate(plan["dinners"]) if d["protein"] in meat)
        url = f"/plans/{plan['id']}/dinners/{n}/swap"
        day = client.post(url, json={"rye": True}).json()["dinners"][n]
        assert rye.is_rye(day["recipe_id"]) and "Spegepølse" in str(day["offers"])
        day = client.post(url, json={"rye": False}).json()["dinners"][n]
        assert not rye.is_rye(day["recipe_id"])


async def test_the_lists_that_are_read_are_shared_between_the_kinds():
    asked = []

    class Source(Lists):
        async def fetch(self, store, ids):
            asked.extend(ids)
            return await super().fetch(store, ids)

    names = ["Spegepølse"] * 30 + ["Rullepølse", "Hamburgerryg", "Kogt skinke", "Hummus"]
    offers = [offer(name, n) for n, name in enumerate(names)]
    read = await rye.read_offers(Source({"30": "Svinekød, vand, salt"}), offers, who())
    assert len(asked) == len(set(asked)) == rye.READ
    assert {"30", "31", "32", "33"} <= set(asked)
    assert [o.name for o in rye.sure(read, who())] == ["Rullepølse"]
    # A kind that is sure already waits for the others.
    asked.clear()
    many = [offer(f"{n} spegepølse", i) for i, n in enumerate(["Dansk", "Fin", "Grov"])]
    await rye.read_offers(Source({}), [*many, offer("Spegepølse glutenfri", 8), offers[31]], who())
    assert asked[0] == "31"
