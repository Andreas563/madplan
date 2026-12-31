"""The big recipe collection: seen by country, chosen for a plan, and never with gluten in one."""

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from madplan import allergens, planner, shopping
from madplan.api import WEB_DIR, create_app
from madplan.catalog import catalog
from madplan.config import Settings
from madplan.gluten import GlutenStatus, classify
from madplan.profile import Member, Profile
from madplan.recipes import DINNERS, WORLD, find, is_gluten_free
from madplan.world import COUNTRIES, GOODS

START = date(2027, 1, 4)
WITH_GLUTEN = {"hvedemel", "filodej", "rugmel", "grahamsmel", "hvedenudler"}
ONLY_VIEW = [r for r in WORLD if not is_gluten_free(r)]


def free_profile(**kw):
    p = Profile(**kw)
    p.rules.offers_only = False
    return p


def test_the_gluten_check_agrees_on_every_ingredient():
    """Both ways: gluten must be found, and a mussel is not muesli."""
    found = {
        name
        for name, (_, _, shop, _) in GOODS.items()
        if classify(shop or name).status == GlutenStatus.CONTAINS
    }
    assert found == WITH_GLUTEN
    # What the recipe says is as clear as what is bought.
    shown = {i.name for r in WORLD if is_gluten_free(r) for i in r.ingredients}
    assert not [name for name in shown if classify(name).status == GlutenStatus.CONTAINS]


@pytest.mark.parametrize("name", ["müsli", "mysli med rosiner", "blåmuslinger med brød"])
def test_mussels_do_not_hide_gluten(name):
    assert classify(name).status == GlutenStatus.CONTAINS


def test_steps_never_ask_for_food_with_gluten_that_is_not_swapped():
    needs = {
        r"mel(?:et)?": r"mel\b|melblanding",
        r"brød(?:et)?": r"brød|boller|\brugbrød",
        r"pasta(?:en)?|spaghetti": r"pasta",
        r"nudler(?:ne)?": r"nudler|melblanding",
        r"rasp(?:en)?": r"rasp",
        r"øl(?:let)?": r"\bøl\b",
        r"kiks(?:ene)?": r"kiks",
        r"butterdej(?:en)?": r"butterdej",
        r"soja": r"tamari",
    }
    wrong = []
    for r in WORLD:
        if not is_gluten_free(r):
            continue
        goods = " ".join(i.shop_name for i in r.ingredients)
        for word, swap in needs.items():
            asked = re.search(rf"\b(?:{word})\b", " ".join(r.steps).lower())
            if asked and not re.search(swap, goods):
                wrong.append((r.id, word))
    assert not wrong


def test_every_country_has_dishes_and_every_id_is_real():
    ids = [rid for c in COUNTRIES for rid in c.ids]
    assert len(ids) == len(set(ids))
    assert all(find(rid) for rid in ids)
    assert len({c.code for c in COUNTRIES}) == len(COUNTRIES) > 50
    assert len(WORLD) > 350


def test_every_country_is_in_an_area():
    areas = {c.name: c.area for c in catalog([], Profile()).countries}
    assert list(dict.fromkeys(c.area for c in COUNTRIES)) == [
        "Europa", "Mellemøsten", "Afrika", "Asien", "Amerika", "Oceanien",
    ]  # fmt: skip
    asked = {"Danmark": "Europa", "Albanien": "Europa", "Yemen": "Mellemøsten",
             "Marokko": "Afrika", "Mozambique": "Afrika", "Indien": "Asien", "Chile": "Amerika",
             "Hawaii": "Oceanien", "Flere hverdagsretter": None}  # fmt: skip
    assert {k: areas[k] for k in asked} == asked


def test_every_country_has_a_flag_and_every_area_a_map():
    places = (WEB_DIR / "places.js").read_text(encoding="utf-8")
    flags = re.search(r'const FLAGS = "([A-Z ]+)"', places)[1].split()
    assert sorted(flags) == sorted(c.code for c in COUNTRIES)
    columns = int(re.search(r"FLAG_COLUMNS = (\d+)", places)[1])
    size = f"{columns * 100}% {-(-len(flags) // columns) * 100}%"
    assert size in (WEB_DIR / "app.css").read_text(encoding="utf-8")
    assert all(f'  {area}: "M' in places for area in {c.area for c in COUNTRIES})


def test_countries_are_in_danish_order_with_denmark_first():
    europe = [c.name for c in catalog([], Profile()).countries if c.area == "Europa"]
    assert europe[:3] == ["Danmark", "Albanien", "Belgien"] and europe[-1] == "Østrig"
    areas = [c.area for c in catalog([], Profile()).countries]
    assert len(list(dict.fromkeys(areas))) == 7 and areas == sorted(areas, key=areas.index)
    italy = next(c for c in COUNTRIES if c.code == "IT")
    shown = next(c for c in catalog([], Profile()).countries if c.code == "IT")
    assert shown.dishes[: len(italy.ids)] == italy.ids  # the best known first, as before


def test_choosing_everything_never_brings_gluten_or_an_allergen():
    member = Member(name="a", celiac=True, allergies=["mælk", "nødder"])
    profile = Profile(members=[member], favourite_recipes=[r.id for r in WORLD])
    for seed in range(5):
        plan = planner.make_plan(profile, week_start=date(2027, 1, 4), seed=seed, days=14)
        for d in plan.dinners:
            dish = find(d.recipe_id)
            assert is_gluten_free(dish) and not allergens.conflicts(dish, ["mælk", "nødder"])


def test_no_meat_in_a_dish_called_vegetarian():
    meat = {"fisk", "fjerkræ", "rødt kød"}
    for r in WORLD:
        if "vegetar" in r.tags:
            assert not [i.name for i in r.ingredients if i.group in meat], r.id


def test_allergens_follow_the_ingredients():
    thai = allergens.of(find("th-pad-thai"))
    assert {"krebsdyr", "æg", "fisk", "jordnødder"} <= set(thai.has)
    assert "gluten" not in thai.has and "mælk" not in thai.has
    assert "gluten" in allergens.of(find("fr-croissant")).has
    assert "soja" not in thai.has  # tamarind is not tamari
    assert "bløddyr" in allergens.of(find("fr-moules-marinieres")).has
    assert "selleri" in allergens.of(find("it-osso-buco")).has
    assert "mælk" not in allergens.of(find("th-massaman")).has  # coconut milk and peanuts
    assert "jordnødder" in allergens.of(find("gh-jordnoeddegryde")).has
    assert "mælk" not in allergens.of(find("gh-jordnoeddegryde")).has  # peanut butter


def test_catalog_marks_gluten():
    cards = {c.id: c for c in catalog([], Profile()).recipes}
    assert cards["fr-croissant"].gluten == "only_view"
    assert cards["it-pizza-margherita"].gluten == "swapped"
    assert cards["gr-souvlaki"].gluten == cards["th-pad-thai"].gluten == "free"
    listed = [rid for c in catalog([], Profile()).countries for rid in c.dishes]
    assert sorted(listed) == sorted(cards)  # each dish is in one place


# Planning ------------------------------------------------------------------------------------


def test_the_collection_stays_out_until_chosen():
    world = {r.id for r in WORLD}
    for seed in range(5):
        plan = planner.make_plan(free_profile(), week_start=START, seed=seed, madpakke=False)
        assert not world & {d.recipe_id for d in plan.dinners}


def test_chosen_dishes_come_before_the_offers():
    from madplan.offers import OfferProduct

    offer = OfferProduct(
        store="nemlig", id="1", name="Laksefilet", price="50", category="fisk", gluten=classify("laksefilet"),
    )  # fmt: skip
    p = Profile(favourite_recipes=["gr-souvlaki", "in-butter-chicken", "in-palak-paneer"])
    plan = planner.make_plan(p, [offer], week_start=START, seed=1, madpakke=False)
    chosen = [d for d in plan.dinners if d.recipe_id in p.favourite_recipes]
    assert len(chosen) == 3
    assert all(d.reason == "I har tilvalgt den." for d in chosen)


def test_many_chosen_dishes_keep_the_red_meat_limit():
    red = [r.id for r in WORLD if r.protein == "rødt kød" and is_gluten_free(r)]
    plan = planner.make_plan(
        free_profile(favourite_recipes=red), week_start=START, seed=2, madpakke=False
    )
    assert sum(d.protein == "rødt kød" for d in plan.dinners) <= 2


def test_excluded_dishes_never_come():
    keep = {r.id for r in DINNERS[::3]}
    gone = [r.id for r in DINNERS if r.id not in keep]
    p = free_profile(
        excluded_recipes=[*gone, "jp-ramen"], wishes=["ramen"], favourite_recipes=[gone[0]]
    )
    for seed in range(5):
        plan = planner.make_plan(p, week_start=START, seed=seed, madpakke=False, keep={0: gone[1]})
        ids = {d.recipe_id for d in plan.dinners}
        assert not ids & {*gone, "jp-ramen"}
        assert planner.swap_dinner(plan, 2, p, seed=seed).dinners[2].recipe_id not in gone


def test_a_wish_can_find_a_dish_in_the_collection():
    plan = planner.make_plan(
        free_profile(wishes=["sushi fredag"]), week_start=START, seed=3, madpakke=False
    )
    assert plan.dinners[4].recipe_id == "jp-sushi"


def test_gluten_never_gets_in_whatever_is_asked():
    ids = [r.id for r in ONLY_VIEW]
    assert len(ids) > 20
    p = free_profile(favourite_recipes=ids, wishes=["pierogi", "momo", "croissant fredag"])
    plan = planner.make_plan(
        p, week_start=START, seed=4, madpakke=False, keep=dict(enumerate(ids[:7]))
    )
    assert not {d.recipe_id for d in plan.dinners} & set(ids)
    for rid in ids:
        with pytest.raises(ValueError):
            planner.swap_dinner(plan, 0, p, recipe_id=rid)
        with pytest.raises(ValueError):
            planner.new_extra(find(rid), START, 2, Profile())
    # Even a plan file that was changed by hand buys nothing with gluten.
    forged = plan.model_copy(
        update={"dinners": [d.model_copy(update={"recipe_id": ids[0]}) for d in plan.dinners]}
    )
    assert shopping.build(forged, p).items == []


def test_every_plan_from_the_collection_is_gluten_free():
    ok = [r.id for r in WORLD if is_gluten_free(r)]
    for seed in range(8):
        plan = planner.make_plan(
            free_profile(favourite_recipes=ok), week_start=START, seed=seed, days=14
        )
        items = shopping.build(plan, Profile()).items
        assert items and all(i.gluten.status != GlutenStatus.CONTAINS for i in items)


# API -----------------------------------------------------------------------------------------


def test_index_is_short_and_opens_the_rest(tmp_path):
    client = TestClient(create_app(Settings(data_dir=tmp_path, store_mode="demo")))
    res = client.get("/recipes/index")
    assert res.headers["content-encoding"] == "gzip"
    data = res.json()
    assert data["countries"][0]["name"] == "Danmark"
    assert all("steps" not in r for r in data["recipes"])
    full = client.get(f"/recipes/{data['countries'][0]['dishes'][1]}").json()
    assert full["steps"] and full["ingredients"]


def test_choices_from_two_phones_are_both_kept(tmp_path):
    client = TestClient(create_app(Settings(data_dir=tmp_path, store_mode="demo")))
    before = client.get("/profile").json()
    for key, rid in (("favourite_recipes", "jp-sushi"), ("excluded_recipes", "jp-ramen")):
        client.patch("/profile", json={"before": before, "after": {**before, key: [rid]}})
    now = client.get("/profile").json()
    assert now["favourite_recipes"] == ["jp-sushi"] and now["excluded_recipes"] == ["jp-ramen"]
