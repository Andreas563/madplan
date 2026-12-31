"""Several recipes for the same dish: the choice, the plan it is used in, and the checks it can
never go around."""

import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import choices, planner, shopping, variants
from madplan.allergens import conflicts
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, Profile, merge_profile
from madplan.recipes import DINNERS, VARIANTS, WORLD, Recipe, base_recipe, find, is_gluten_free
from madplan.variants import EASY, FIRST, OURS, SOURCES, source_of

START = date.today() + timedelta(days=7)
LASAGNE = "it-lasagne"
# The recipes from the sources. The easy versions are our own and tested in test_easy.py.
ALL = [(d, k, r) for d, found in VARIANTS.items() for k, r in found.items() if k != EASY]
SOURCED = {d: found for d, found in VARIANTS.items() if set(found) != {EASY}}


def profile_with(**kw):
    p = Profile(**kw)
    p.rules.offers_only = False
    p.rules.max_cook_minutes = None
    return p


def client(tmp_path):
    settings = Settings(store_mode="demo", data_dir=tmp_path, api_token="t")
    c = TestClient(create_app(settings, DemoGateway()))
    c.headers["Authorization"] = "Bearer t"
    return c


def planned(c, dish=LASAGNE):
    plan = c.post("/plans", json={"seed": 1, "week_start": START.isoformat()}).json()
    res = c.post(f"/plans/{plan['id']}/dinners/0/swap", json={"recipe_id": dish})
    assert res.status_code == 200, res.text
    return res.json()


def test_valdemarsro_is_first_where_it_has_the_dish():
    """Three is the aim, but one good page is better than none."""
    for dish, found in VARIANTS.items():
        assert found and ("valdemarsro" not in found or next(iter(found)) == FIRST), dish
        assert base_recipe(dish)


@pytest.mark.parametrize(
    ("dish", "key", "recipe"), ALL, ids=lambda v: v if isinstance(v, str) else ""
)
def test_a_variant_is_the_same_dish_and_free_of_gluten(dish, key, recipe):
    base = base_recipe(dish)
    assert (recipe.id, recipe.name, recipe.kind) == (base.id, base.name, base.kind)
    assert is_gluten_free(recipe) and recipe.protein == base.protein
    assert any(i.group == recipe.protein for i in recipe.ingredients) or recipe.vegetarian
    assert recipe.source.url.startswith(f"https://{SOURCES[source_of(key)][1]}/")
    assert recipe.source.changes and len(recipe.steps) >= 3
    assert 15 <= recipe.minutes + recipe.oven_minutes <= 720  # pulled pork is all day in the oven
    # Enough, and not so much that a unit must be wrong. A vegetable is about 100 g.
    weight = sum(
        i.amount
        if i.unit in ("g", "ml")
        else 100 * i.amount * (i.group == "grønt" and i.unit == "stk")
        for i in recipe.ingredients
    )
    assert (450 if recipe.kind == "aftensmad" else 150) < weight < 4500


def test_what_is_sold_by_the_piece_is_never_written_in_grams():
    """Grams would put 400 broccoli on the shopping list. The app's own dishes count too."""
    for r in [*DINNERS, *WORLD, *(r for _, _, r in ALL)]:
        for i in r.ingredients:
            assert i.unit in ("g", "ml", "stk"), (r.id, i.name)
            assert i.unit != "stk" or 0 < i.amount <= 12, (r.id, r.variant, i.name)


def test_vegetables_sold_by_weight_are_never_written_as_a_number():
    """Two carrots written as "2" would be 2 grams. Ginger, garlic and chili are used in small amounts."""
    for r in [*DINNERS, *WORLD, *(r for _, _, r in ALL)]:
        for i in r.ingredients:
            if (
                i.group == "grønt"
                and i.unit == "g"
                and i.name not in ("ingefær", "hvidløg", "chili")
            ):
                assert i.amount >= 10, (r.id, r.variant, i.name)


def test_a_spice_without_an_amount_is_to_taste():
    """The app would otherwise ask for 5 g of saffron, cloves or nutmeg."""
    for r in [*WORLD, *(r for _, _, r in ALL)]:
        for i in r.ingredients:
            if i.name in ("safran", "nelliker", "muskatnød", "stjerneanis"):
                assert i.to_taste or i.amount <= 2, (r.id, r.variant, i.name)


def test_links_are_not_used_twice():
    urls = [r.source.url for _, _, r in ALL]
    assert len(urls) == len(set(urls))


def test_the_steps_never_ask_for_gluten_that_is_not_swapped():
    needs = {r"mel(?:et)?|hvedemel": "melblanding", r"brød(?:et)?": "brød", r"rasp(?:en)?": "rasp",
             r"pasta(?:en)?|spaghetti(?:en)?": "pasta", r"soja\w*": "tamari",
             r"bouillon\w*": r"glutenfri (grøntsags)?bouillon", r"tortillachips": "tortillachips",
             r"pølser(?:ne)?": "glutenfri pølser", r"plader(?:ne)?": "lasagneplader"}  # fmt: skip
    # Shortcuts made by rule keep the steps of the app's own recipe.
    every = [
        (d, k, r)
        for d, found in VARIANTS.items()
        for k, r in found.items()
        if r.steps != base_recipe(d).steps
    ]
    for dish, key, r in every:
        goods = " ".join(i.shop_name for i in r.ingredients)
        text = " ".join(r.steps).lower()
        for word, swap in needs.items():
            if re.search(rf"\b(?:{word})\b", text):
                assert re.search(swap, goods), (dish, key, word)


def test_what_the_steps_name_is_on_the_shopping_list():
    """The common foods, so nobody stands without the cream."""
    foods = {
        "fløde": "fløde", "creme fraiche": "creme fraiche", "smør": "smør", "parmesan": "parmesan",
        "mozzarella": "mozzarella", "tamari": "tamari", "rødvin": "rødvin", "hvidvin": "hvidvin",
        "kokosmælk": "kokosmælk", "honning": "honning", "persille": "persille", "dild": "dild",
        "citron": "citron", "champignon": "champignon", "majsstivelse": "majsstivelse",
        "kartoffelmel": "kartoffelmel", "tomatpuré": "tomatpuré", "ris": "ris", "ærter": "ærter",
        "squash": "squash", "gulerødder": "gulerødder", "broccoli": "broccoli", "bacon": "bacon",
        "kartofler": "kartofler", "timian": "timian", "chokolade": "chokolade", "chili": "chili",
    }  # fmt: skip
    # Shortcuts made by rule keep the steps of the app's own recipe.
    every = [
        (d, k, r)
        for d, found in VARIANTS.items()
        for k, r in found.items()
        if r.steps != base_recipe(d).steps
    ]
    for dish, key, r in every:
        goods = " ".join(i.name for i in r.ingredients)
        for word, good in foods.items():
            if re.search(rf"\b{word}\b", " ".join(r.steps).lower()):
                assert good in goods, (dish, key, word)


@pytest.mark.parametrize("line", [
    "valdemarsro http://www.valdemarsro.dk/x/ | 30 r",
    "valdemarsro https://www.valdemarsro.dk.evil.example/x/ | 30 r",
    "valdemarsro https://www.arla.dk/x/ | 30 r",
    "ukendt https://www.valdemarsro.dk/x/ | 30 r",
])  # fmt: skip
def test_a_link_can_only_go_to_its_own_source(line):
    with pytest.raises(ValueError):
        variants._read(f"@it-lasagne\n{line}\n400 hakket oksekød\nSteg.\nIntet.\n")


def test_an_unknown_ingredient_stops_the_app():
    with pytest.raises(ValueError, match=r"varer\.txt"):
        variants._read("@x\narla https://www.arla.dk/x/ | 30 r\n400 seitan\nSteg.\nIntet.\n")


def test_valdemarsro_is_used_until_something_else_is_chosen():
    p = profile_with()
    assert all(choices.pick(p, d) == next(iter(found)) for d, found in SOURCED.items())
    assert choices.pick(p, LASAGNE) == "valdemarsro"
    p.recipe_source = "arla"
    assert choices.pick(p, LASAGNE) == "arla"
    p.recipe_source = OURS
    assert choices.pick(p, LASAGNE) == OURS
    p.recipe_choices = {LASAGNE: "rema"}
    assert choices.pick(p, LASAGNE) == "rema"
    p.recipe_choices, p.recipe_source = {LASAGNE: "væk"}, "gone"  # a source we no longer have
    assert choices.pick(p, LASAGNE) == "valdemarsro"


def test_an_allergy_goes_before_every_choice():
    dish = "kylling-karry-ris"
    holds = {k: r for k, r in choices.recipes_of(dish).items() if conflicts(r, ["mælk"])}
    free = set(choices.recipes_of(dish)) - set(holds)
    assert "valdemarsro" in holds and free
    p = profile_with(members=[Member(name="a", allergies=["mælk"])])
    p.recipe_choices = {dish: "valdemarsro"}  # chosen before the allergy was set
    assert choices.pick(p, dish) in free


def test_the_automatic_choice_follows_dislikes_and_time_but_never_their_own_choice():
    p = profile_with(dislikes=["mango"])
    assert choices.pick(p, "boller-i-karry") == "arla"
    p = profile_with()
    p.rules.max_cook_minutes = 60
    assert choices.pick(p, LASAGNE) == "arla"
    p.recipe_choices = {LASAGNE: "valdemarsro"}
    assert choices.pick(p, LASAGNE) == "valdemarsro"


def test_a_household_recipe_can_not_take_the_place_of_the_apps():
    own = Recipe(id=LASAGNE, name="Falsk", minutes=5, protein="fisk", ingredients=[])
    assert find(LASAGNE, [own]).name == "Lasagne"


def test_dishes_from_the_collection_are_still_only_planned_when_chosen():
    p = profile_with()
    pool = planner.dinner_pool(p, choices.for_household(p, []))
    assert len({r.id for r in pool}) == len(pool)
    assert not {r.id for r in pool} & {r.id for r in WORLD}
    p.favourite_recipes = [LASAGNE]
    pool = {r.id: r for r in planner.dinner_pool(p, choices.for_household(p, []))}
    assert pool[LASAGNE].variant == "valdemarsro"


def test_no_choice_of_source_brings_gluten_or_an_allergen_into_a_plan():
    for n, source in enumerate([*SOURCES, OURS]):
        p = profile_with(members=[Member(name="a", celiac=True, allergies=["æg"])])
        p.recipe_source, p.favourite_recipes = source, list(VARIANTS)
        extra = choices.for_household(p, [])
        plan = planner.make_plan(p, week_start=START, seed=n, days=14, extra_recipes=extra)
        for d in plan.dinners:
            dish = find(d.recipe_id, extra)
            assert is_gluten_free(dish) and not conflicts(dish, ["æg"])
        items = shopping.build(plan, p, extra).items
        assert not [i.name for i in items if i.gluten.status == "contains"]


def test_a_switch_changes_the_plan_the_list_and_the_time(tmp_path):
    c = client(tmp_path)
    plan = planned(c)
    path = f"/plans/{plan['id']}"
    assert plan["variants"][LASAGNE] == "valdemarsro" and plan["dinners"][0]["minutes"] == 155
    before = {i["name"] for i in c.get(f"{path}/shopping-list").json()["items"]}
    assert "rødvin" in before
    body = {"key": "arla", "plan_id": plan["id"]}
    answer = c.put(f"/recipes/{LASAGNE}/choice", json=body).json()
    assert answer["plan"]["dinners"][0]["minutes"] == 25
    assert answer["plan"]["dinners"][0]["name"] == "Lasagne"
    assert [d["recipe_id"] for d in answer["plan"]["dinners"]] == [
        d["recipe_id"] for d in plan["dinners"]
    ]
    items = c.get(f"{path}/shopping-list").json()["items"]
    used = {i["name"] for i in items if "Lasagne" in i["used_in"]}
    assert "glutenfri rasp" in used and "rødvin" not in used
    assert c.get("/profile").json()["recipe_choices"] == {LASAGNE: "arla"}
    shown = c.get(f"/recipes/{LASAGNE}").json()
    assert shown["source"]["name"] == "Arla"
    assert [o["key"] for o in shown["options"] if o["chosen"]] == ["arla"]
    card = next(r for r in c.get("/recipes/index").json()["recipes"] if r["id"] == LASAGNE)
    assert card["minutes"] == 25 and card["options"] == 5


def test_what_is_bought_is_not_changed(tmp_path):
    c = client(tmp_path)
    plan = planned(c)
    c.put(f"/plans/{plan['id']}/purchase", json={})
    lines = c.get(f"/plans/{plan['id']}/shopping-list").json()["lines"]
    body = {"key": "arla", "plan_id": plan["id"]}
    assert c.put(f"/recipes/{LASAGNE}/choice", json=body).json()["plan"] is None
    assert c.get(f"/plans/{plan['id']}/shopping-list").json()["lines"] == lines
    same = c.get(f"/recipes/{LASAGNE}", params={"plan_id": plan["id"]}).json()
    assert same["variant"] == "valdemarsro"
    assert c.get(f"/recipes/{LASAGNE}").json()["variant"] == "arla"  # for next time


def test_a_plan_from_before_keeps_the_apps_own_recipes():
    p = profile_with(favourite_recipes=[LASAGNE])
    plan = planner.make_plan(p, week_start=START, seed=1, keep={0: LASAGNE})
    assert plan.variants == {}
    extra = choices.for_household(p, [], plan)
    assert find(LASAGNE, extra).variant is None
    assert LASAGNE in {d.recipe_id for d in plan.dinners}


def test_an_allergen_or_an_unknown_recipe_is_refused(tmp_path):
    c = client(tmp_path)
    profile = c.get("/profile").json()
    profile["members"][0]["allergies"] = ["mælk"]
    c.put("/profile", json=profile)
    refused = c.put("/recipes/kylling-karry-ris/choice", json={"key": "valdemarsro"})
    assert refused.status_code == 422 and "mælk" in refused.json()["detail"]
    single = next(r.id for r in DINNERS if r.id not in VARIANTS)
    for path, key in [(LASAGNE, "ukendt"), ("findes-ikke", "arla"), (single, "arla")]:
        assert c.put(f"/recipes/{path}/choice", json={"key": key}).status_code == 404
    assert c.get("/profile").json()["recipe_choices"] == {}


def test_choices_need_a_login(tmp_path):
    c = client(tmp_path)
    c.headers.pop("Authorization")
    assert c.put(f"/recipes/{LASAGNE}/choice", json={"key": "arla"}).status_code == 401
    assert c.get("/recipes/sources").status_code == 401


def test_sources_for_the_guide(tmp_path):
    found = client(tmp_path).get("/recipes/sources").json()
    assert found[0]["key"] == "valdemarsro" == Profile().recipe_source
    assert found[-1]["key"] == OURS and all(s["dishes"] for s in found)


def test_an_own_recipe_can_not_pretend_to_be_a_variant_or_link_to_a_script(tmp_path):
    c = client(tmp_path)
    body = {"id": "min", "name": "Min", "minutes": 5, "protein": "fisk", "ingredients": [],
            "variant": "arla", "source": {"name": "x", "url": "javascript:alert(1)"}}  # fmt: skip
    assert c.post("/recipes", json=body).status_code == 422
    body["source"]["url"] = "https://example.com/"
    assert c.post("/recipes", json=body).json()["variant"] is None


def test_two_phones_can_choose_recipes_at_once():
    before = Profile()
    one = before.model_copy(update={"recipe_choices": {"a": "arla"}})
    two = before.model_copy(update={"recipe_choices": {"b": "rema"}})
    assert merge_profile(before, two, one).recipe_choices == {"a": "arla", "b": "rema"}
    assert merge_profile(one, before, one).recipe_choices == {}


def test_taste_looks_in_the_recipe_they_have_chosen(tmp_path):
    c = client(tmp_path)
    before = c.get("/profile").json()
    after = {**before, "dislikes": ["rødvin"]}
    c.patch("/profile", json={"before": before, "after": after})
    # Another recipe for the dish has no wine, so the dish can still come.
    assert LASAGNE not in c.get("/profile/taste").json()["hidden"]
    c.put(f"/recipes/{LASAGNE}/choice", json={"key": "valdemarsro"})
    assert LASAGNE in c.get("/profile/taste").json()["hidden"]
