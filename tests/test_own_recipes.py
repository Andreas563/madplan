"""Own recipes written as text, and dishes added next to the dinners."""

from datetime import date, timedelta

import pytest

from madplan import planner
from madplan.own_recipes import check, check_line
from madplan.planner import is_gluten_free
from madplan.recipes import DESSERTS, DINNERS, OwnDraft

from .test_api import client  # noqa: F401
from .test_households import world  # noqa: F401

DRAFT = {
    "name": "Mormors gryde",
    "kind": "aftensmad",
    "minutes": 40,
    "servings": 4,
    "ingredients": "Gryde:\n500 g hakket oksekød\n2 spsk hvedemel\n1 dl sojasauce\nsalt og peber",
    "steps": "1. Vend kødet i mel\n2. Kog det",
}


@pytest.mark.parametrize(
    ("line", "name", "amount", "unit", "status"),
    [
        ("500 g hakket oksekød", "hakket oksekød", 500, "g", "ok"),
        ("- 1½ dl fløde", "fløde", 150, "ml", "ok"),
        ("2-3 æg", "æg", 3, "stk", "ok"),
        ("1/2 kg kartofler, skrællede", "kartofler", 500, "g", "ok"),
        ("Smør 50 g", "smør", 50, "g", "ok"),
        ("2 dl sukker", "sukker", 170, "g", "ok"),
        ("3 fed hvidløg", "hvidløg", 1, "stk", "ok"),
        ("1 dåse hakkede tomater", "hakkede tomater", 400, "g", "ok"),
        ("2 dl hvedemel", "glutenfri melblanding", 120, "g", "swapped"),
        ("400 g spaghetti", "glutenfri pasta", 400, "g", "swapped"),
        ("3 spsk soja", "tamari glutenfri", 45, "ml", "swapped"),
        ("100 g havregryn", "glutenfri havregryn", 100, "g", "swapped"),
        ("1 dl øl", "glutenfri øl", 100, "ml", "swapped"),
        ("100 g kartoffelmel", "kartoffelmel", 100, "g", "check"),
        ("1 glas karamel", "karamel", 1, "stk", "check"),
        ("1/0 dl mælk", "mælk", 100, "ml", "ok"),
    ],
)
def test_reads_a_line(line, name, amount, unit, status):
    got = check_line(line)[0]
    assert (got.name, got.amount, got.unit, got.status) == (name, amount, unit, status)


@pytest.mark.parametrize(
    "line",
    [
        "200 g seitan",
        "paneret fisk",
        "glutenfri pasta og brød",
        "glutenfri pasta, server med brød",
        "hvedemel og rugmel",
        "1 cup flour",
        "wheat noodles",
        "50 g rugkerner",
        "1 kage",
    ],
)
def test_gluten_we_cannot_swap_is_refused(line):
    assert check_line(line)[0].status == "refused"
    draft = OwnDraft(**DRAFT | {"ingredients": f"1 æg\n{line}"})
    assert check(draft, "x").recipe is None


def test_steps_say_what_must_be_gluten_free():
    recipe = check(OwnDraft(**DRAFT), "x").recipe
    assert recipe.steps == ["Vend kødet i mel 🌾 Skal være glutenfri: mel.", "Kog det"]
    assert recipe.protein == "rødt kød"
    assert is_gluten_free(recipe)


def test_desserts_are_gluten_free_and_never_a_dinner():
    assert len(DESSERTS) >= 8
    assert all(is_gluten_free(r) and r.steps for r in DESSERTS)
    assert not {r.id for r in DESSERTS} & {r.id for r in DINNERS}


def make_plan(client, **more):  # noqa: F811
    start = (date.today() + timedelta(days=7)).isoformat()
    return client.post("/plans", json={"seed": 1, "week_start": start, **more}).json()


def add(client, plan, recipe_id, day=1, **more):  # noqa: F811
    body = {"recipe_id": recipe_id, "day": day, **more}
    return client.post(f"/plans/{plan['id']}/extras", json=body)


def items(client, plan):  # noqa: F811
    got = client.get(f"/plans/{plan['id']}/shopping-list").json()["items"]
    return {i["name"]: i for i in got}


def test_a_dessert_goes_on_the_list_and_in_the_cart(client):  # noqa: F811
    profile = client.get("/profile").json()
    profile["excluded_recipes"] = ["kyllingesuppe-ris"]  # it uses the dessert's rice
    assert client.put("/profile", json=profile).is_success
    plan = make_plan(client)
    assert "grødris" not in items(client, plan)
    client.post(f"/plans/{plan['id']}/compare")
    first = client.post(f"/plans/{plan['id']}/checkout", json={"confirm": True}).json()
    assert not client.get(f"/plans/{plan['id']}/checkout").json()["outdated"]

    changed = add(client, plan, "dessert-risalamande", portions=12).json()
    assert [d["recipe_id"] for d in changed["dinners"]] == [d["recipe_id"] for d in plan["dinners"]]
    rice = items(client, plan)["grødris"]
    assert rice["amount"] >= 380
    assert rice["used_in"] == ["Risalamande med kirsebær"]
    # The old prices and the filled cart do not have it.
    assert client.get(f"/plans/{plan['id']}/checkout").json()["outdated"]
    again = client.post(f"/plans/{plan['id']}/checkout", json={"confirm": True})
    assert again.status_code == 409
    comparison = client.post(f"/plans/{plan['id']}/compare").json()
    assert any("grødris" in line["item"] for line in comparison["stores"][0]["lines"])
    assert first["added"]

    extra = changed["extras"][0]["id"]
    gone = client.delete(f"/plans/{plan['id']}/extras/{extra}").json()
    assert gone["extras"] == []
    assert "grødris" not in items(client, plan)


def test_extras_stay_when_the_plan_is_made_again(client):  # noqa: F811
    plan = make_plan(client)
    add(client, plan, "dessert-pavlova", day=6)
    again = make_plan(client, seed=5)
    assert again["id"] != plan["id"]
    assert [e["recipe_id"] for e in again["extras"]] == ["dessert-pavlova"]
    assert make_plan(client, days=3)["extras"] == []


def test_an_extra_must_be_a_real_dish_on_a_real_day(client):  # noqa: F811
    plan = make_plan(client)
    assert add(client, plan, "findes-ikke").status_code == 404
    assert add(client, plan, "dessert-pavlova", day=7).status_code == 422
    assert add(client, plan, "dessert-pavlova", portions=0).status_code == 422
    for _ in range(planner.MAX_EXTRAS):
        assert add(client, plan, "dessert-pavlova").status_code == 200
    assert add(client, plan, "dessert-pavlova").status_code == 422


def test_own_recipe_from_text_to_list_and_back(client):  # noqa: F811
    seen = client.post("/recipes/own/check", json=DRAFT).json()
    assert [ln["status"] for ln in seen["lines"]] == ["ok", "swapped", "swapped", "ok", "ok"]
    assert not any(r["own"] for r in client.get("/recipes").json())  # only looked at

    bad = DRAFT | {"ingredients": "200 g seitan"}
    assert client.post("/recipes/own", json=bad).status_code == 422
    recipe = client.post("/recipes/own", json=DRAFT).json()
    assert recipe["own"]["ingredients"] == DRAFT["ingredients"]

    plan = make_plan(client)
    before = items(client, plan)
    add(client, plan, recipe["id"], day=0)
    now = items(client, plan)
    assert "glutenfri melblanding" in now
    assert "hvedemel" not in now
    assert not {"salt", "peber", "vand"} & set(now)
    assert set(before) <= set(now)

    path = f"/recipes/own/{recipe['id']}"
    assert client.delete(path).status_code == 409  # in a plan
    assert client.put(path, json=bad).status_code == 422
    assert client.put(path, json=DRAFT | {"name": "Ny gryde"}).json()["id"] == recipe["id"]
    extra = client.get(f"/plans/{plan['id']}").json()["extras"][0]["id"]
    client.delete(f"/plans/{plan['id']}/extras/{extra}")
    if client.delete(path).status_code == 204:
        assert client.get(f"/recipes/{recipe['id']}").status_code == 404
    assert client.delete("/recipes/own/dessert-pavlova").status_code == 404


def test_own_recipes_belong_to_one_household(world):  # noqa: F811
    mine = world.post("/recipes/own", json=DRAFT, headers=world.owner).json()["id"]
    assert world.get(f"/recipes/{mine}", headers=world.guest).status_code == 404
    assert world.delete(f"/recipes/own/{mine}", headers=world.guest).status_code == 404
    plan = world.post("/plans", json={"seed": 1}, headers=world.guest).json()["id"]
    body = {"recipe_id": mine, "day": 0}
    assert world.post(f"/plans/{plan}/extras", json=body, headers=world.guest).status_code == 404
    assert world.post("/recipes/own", json=DRAFT).status_code == 401
    assert world.post("/recipes/own/check", json=DRAFT).status_code == 401
