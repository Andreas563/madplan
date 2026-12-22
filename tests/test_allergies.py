"""The household's other allergens: chosen on a person, avoided for everyone, and never looser
than the gluten check."""

import asyncio
import json
import logging
from datetime import date

import pytest

from madplan import ai, allergens, allergy, basket, groceries, offers, planner, shopping
from madplan.allergens import ALLERGENS
from madplan.gluten import GlutenStatus, rate_product
from madplan.profile import ApprovedProduct, Member, PlanRules, Profile, merge_profile
from madplan.recipes import DINNERS, MADPAKKER, WORLD, all_recipes, find

START = date(2026, 12, 28)
OK, ASK, NO = GlutenStatus.SAFE, GlutenStatus.UNCERTAIN, GlutenStatus.CONTAINS


def family(*allergies, **more):
    people = [Member(name="Voksen 1"), Member(name="Kim", allergies=list(allergies), madpakke=True)]
    return Profile(members=people, strict_gluten_free=True, **more)


def product(name, declaration=None, **more):
    c = {"id": "1", "name": name, "price": "10", "line_total": "10", "quantity": 1, **more}
    return c if declaration is None else {**c, "declaration": declaration}


def rate(allergies, name, declaration=None, **more):
    return allergy.rate("nemlig", product(name, declaration, **more), family(*allergies))


# The profile ---------------------------------------------------------------------------------


def test_everyone_counts_together_and_only_the_14_are_known():
    p = Profile(members=[Member(name="A", allergies=["æg"]),
                         Member(name="B", age_group="baby", allergies=["mælk", "æg"])])  # fmt: skip
    assert p.allergies() == ["æg", "mælk"]
    assert Profile().allergies() == []
    with pytest.raises(ValueError):
        Member(name="A", allergies=["kiwi"])


def test_a_gluten_allergy_keeps_the_plan_gluten_free():
    assert Profile(
        members=[Member(name="A", allergies=["gluten"])], strict_gluten_free=False
    ).gluten_free


def test_saved_from_the_app_and_old_profiles_still_load():
    before = Profile()
    after = before.model_copy(deep=True)
    after.members[0].allergies = ["nødder"]
    assert merge_profile(before, after, before).allergies() == ["nødder"]
    assert Profile.model_validate({"members": [{"name": "A"}]}).allergies() == []


# Dishes --------------------------------------------------------------------------------------


@pytest.mark.parametrize("allergen", [a for a in ALLERGENS if a != "gluten"])
def test_no_plan_holds_the_allergen(allergen):
    """Also with every dish chosen, wished for and kept."""
    bad = next((r for r in [*DINNERS, *WORLD] if allergen in allergens.of(r).has
                and planner.is_gluten_free(r) and r.kind == "aftensmad"), None)  # fmt: skip
    wishes = [f"{bad.name} fredag"] if bad else []
    chosen = [bad.id] if bad else []
    profile = family(allergen, wishes=wishes, favourite_recipes=chosen)
    for seed in range(3):
        plan = planner.make_plan(
            profile, week_start=START, seed=seed, keep={0: bad.id} if bad else None
        )
        ids = [d.recipe_id for d in plan.dinners]
        ids += [m.recipe_id or m.leftovers_from for m in plan.madpakker]
        assert len(plan.dinners) == 7
        assert not [i for i in ids if allergen in allergens.of(find(i)).has]


def test_a_dish_added_or_swapped_in_by_hand_is_refused_without_a_name():
    profile = family("mælk")
    plan = planner.make_plan(profile, week_start=START, seed=1)
    lasagne = find("it-lasagne")
    for add in (
        lambda: planner.swap_dinner(plan, 0, profile, recipe_id=lasagne.id),
        lambda: planner.new_extra(lasagne, START, 2, profile),
    ):
        with pytest.raises(ValueError, match="har mælk") as err:
            add()
        assert "Kim" not in str(err.value)
    assert planner.new_extra(lasagne, START, 2, family("sesam")).recipe_id == lasagne.id


def test_swaps_and_leftovers_avoid_it_too():
    profile = family("fisk", "mælk")
    plan = planner.make_plan(profile, week_start=START, seed=2)
    for day in range(7):
        plan = planner.swap_dinner(plan, day, profile, seed=day)
    plan = planner.set_leftovers(plan, 2, True, profile)
    ids = [d.recipe_id for d in plan.dinners]
    ids += [m.recipe_id or m.leftovers_from for m in plan.madpakker]
    assert not [i for i in ids if {"fisk", "mælk"} & set(allergens.of(find(i)).has)]


def test_own_recipes_count():
    own = find("it-lasagne").model_copy(update={"id": "egen-1", "country": None})
    assert own in planner.dinner_pool(family(), [own])
    assert own not in planner.dinner_pool(family("mælk"), [own])


def test_too_few_dishes_is_said_and_never_solved_with_the_allergen():
    many = family(*[a for a in ALLERGENS if a not in ("gluten", "lupin")])
    pool = planner.dinner_pool(many)
    assert len(pool) < 14
    if pool:
        plan = planner.make_plan(many, week_start=START, seed=1)
        assert any("passer til jeres allergier" in w for w in plan.warnings)
        assert {d.recipe_id for d in plan.dinners} <= {r.id for r in pool}
    nothing = family("mælk", dislikes=["løg", "olie", "ris", "salat", "kartofler"])
    with pytest.raises(ValueError, match="ikke på kompromis"):
        planner.make_plan(nothing, week_start=START)


def test_a_missing_madpakke_is_said():
    everything = family(*[a for a in ALLERGENS if a not in ("gluten", "lupin", "sulfitter")])
    if not planner._madpakker(everything):
        plan = planner.make_plan(everything, week_start=START, seed=1)
        assert any("madpakker passer" in w for w in plan.warnings)
    assert len(planner._madpakker(family())) == len(
        [r for r in MADPAKKER if planner.is_gluten_free(r)]
    )


def test_the_list_shows_older_dishes_and_what_is_at_home():
    plan = planner.make_plan(family(), week_start=START, seed=1)
    plan = planner.swap_dinner(plan, 0, family(), recipe_id="it-lasagne")
    before = shopping.build(plan, family())
    after = shopping.build(plan, family("mælk", "selleri"))
    assert not before.conflicts and not any(i.allergens for i in before.items)
    assert "it-lasagne" in [c.recipe_id for c in after.conflicts]
    assert "mælk" in next(c for c in after.conflicts if c.recipe_id == "it-lasagne").allergens
    assert any(i.allergens for i in after.items)
    assert before.lines == after.lines


def test_words_that_only_look_like_an_allergen():
    for text in ("kokosmælk", "granatæble", "frost", "æblemost", "muskatnød", "østershatte",
                 "kakaosmør", "mælkesyrekultur", "pålæg", "hakket svin", "persille"):  # fmt: skip
        assert allergens.named(text) == set(), text


# Products ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("allergen", "name", "declaration", "status"),
    [
        ("mælk", "Smør", None, NO),
        ("mælk", "Pålæg", "Svinekød, salt, vand, MÆLKEprotein", NO),
        ("mælk", "Pålæg", "Svinekød, salt, vand, laktose", NO),
        ("æg", "Dressing", "Vand, rapsolie, æggeblomme, salt", NO),
        ("selleri", "Bouillon", "Salt, vand, SELLERI, gær", NO),
        ("sulfitter", "Eddike", "Vineddike, antioxidant (E224)", NO),
        ("soja", "Chokolade", "Sukker, kakaosmør, emulgator (sojalecithin)", NO),
        ("nødder", "Müslibar", "Sukker, salt, hazelnuts", NO),
        ("nødder", "Bouillon", "Salt, vand, sukker, persille", OK),
        ("nødder", "Bouillon", None, ASK),  # nothing to read
        ("nødder", "Bouillon", "En dejlig bouillon", ASK),  # not an ingredient list
        ("nødder", "Bouillon", "Salt, vand, sukker. Kan indeholde spor af nødder", ASK),
        ("mælk", "Pålæg uden mælk", None, ASK),
        ("mælk", "Dressing", "Vand, salt, sukker, uden æg, mælk", NO),
        ("soja", "Yoghurt naturel", "Vatten/vann/vand, SOJAbönor/SOYABØNNER, salt, socker", NO),
        ("nødder", "Grønne oliven", "60% oliven uden sten, vand, 9% MANDLER, havsalt", NO),
        ("nødder", "Oliven", "Oliven, havsalt, rapsolie. Kan indeholde spor af MANDLER", ASK),
        ("sulfitter", "Altamar", "Drue, druemost, svovldioxid, vand, salt", NO),
        ("nødder", "Gulerødder", None, OK),
        ("nødder", "Kyllingebryst", None, OK),
        ("sulfitter", "Rejer", None, ASK),
    ],
)
def test_products(allergen, name, declaration, status):
    assert rate([allergen], name, declaration).status == status


def test_never_milder_than_the_gluten_check():
    order = [OK, ASK, NO]
    texts = [None, "", "Hvedemel, vand, salt", "Majs, vand, salt", "Kan indeholde spor af gluten",
             "Salt, vand, sukker. Kan indeholde spor af hvede og mælk"]  # fmt: skip
    for name in (
        "Pasta",
        "Glutenfri pasta",
        "Bouillon",
        "Smør",
        "Kartofler",
        "Rugbrød",
        "Havregryn",
    ):
        for text in texts:
            c = product(name, text)
            gluten = rate_product("nemlig", c, {})
            assert allergy.rate("nemlig", c, family()) == gluten
            for chosen in (["mælk"], ["gluten"], ALLERGENS):
                strict = allergy.rate("nemlig", c, family(*chosen))
                assert order.index(strict.status) >= order.index(gluten.status), (name, text)


def test_traces_of_gluten_are_only_asked_about_for_a_gluten_allergy():
    text = "Salt, vand, sukker. Kan indeholde spor af gluten"
    assert rate([], "Bouillon", text).status == OK
    assert rate(["nødder"], "Bouillon", text).status == OK
    assert rate(["gluten"], "Bouillon", text).status == ASK


def approved(*checked):
    return [ApprovedProduct(store="nemlig", product_id="1", name="x", checked_for=list(checked))]


def test_an_approval_counts_only_for_what_was_checked():
    old = family("mælk", approved_products=approved())  # from before: gluten only
    new = family("mælk", approved_products=approved("mælk"))
    c = product("Bouillon")
    assert allergy.rate("nemlig", c, old).status == ASK
    assert allergy.rate("nemlig", c, new).status == OK
    now = allergy.rate("nemlig", product("Bouillon", "Salt, vand, sukker, mælk"), new)
    assert now.status == NO and now.withdrawn


def quote(profile, *candidates, item="bouillon 1 stk"):
    raw = {"stores": {"nemlig": {"lines": [{"item": item, "candidates": list(candidates)}]}}}
    return basket.analyse(raw, profile)


class Cart:
    def __init__(self):
        self.put = None

    async def call(self, tool, args):
        if tool == "get_cart":
            return {"lines": []}
        self.put = args
        return {"cart": {}, "results": []}


def fill(comparison, profile, **more):
    cart = Cart()
    asyncio.run(basket.fill_cart(cart, comparison, "nemlig", profile, **more))
    return cart.put


def test_the_cart_takes_the_one_without_it_and_leaves_the_doubtful_out():
    milk = family("mælk")
    bad = product("Bouillon", "Salt, vand, sukker, mælk", id="1", line_total="5")
    good = product("Bouillon", "Salt, vand, sukker, persille", id="2", line_total="20")
    line = quote(milk, bad, good).stores[0].lines[0]
    assert line.status == "ok" and line.product.id == "2"
    only = quote(milk, bad).stores[0].lines[0]
    assert only.status == "ikke_glutenfri" and "kun med mælk" in only.note

    unread = quote(milk, product("Bouillon", id="3"))
    assert unread.stores[0].lines[0].status == "tjek"
    assert unread.stores[0].lines[0].product.allergens == ["mælk"]
    with pytest.raises(ValueError, match="Ingen varer"):
        fill(unread, milk)
    assert fill(unread, milk, include_checked=["3"])


def test_a_gluten_approval_does_not_put_it_in_the_cart():
    c = product("Bouillon", id="1")
    for checked, wanted in (((), False), (("mælk",), True)):
        profile = family("mælk", approved_products=approved(*checked))
        comparison = quote(profile, c)
        if wanted:
            assert fill(comparison, profile)
        else:
            with pytest.raises(ValueError, match="Ingen varer"):
                fill(comparison, profile)


def test_prices_from_before_the_allergy_are_not_used():
    saved = quote(family(), product("Bouillon", "Salt, vand, sukker, mælk"))
    saved.check = basket.CHECK
    assert not basket.rules_changed(saved, family())
    assert basket.rules_changed(saved, family("mælk"))
    with pytest.raises(ValueError, match="allergier er ændret"):
        fill(saved, family("mælk"))


def test_a_new_recipe_text_stops_an_approved_product_before_the_cart(monkeypatch):
    profile = family("mælk", approved_products=approved("mælk"))
    comparison = quote(profile, product("Bouillon"))

    async def read(source, store, products):
        for c in products:
            c["declaration"] = "Salt, vand, sukker, mælk"

    monkeypatch.setattr(basket, "add_to", read)
    after = asyncio.run(basket.check_approved(object(), comparison, "nemlig", profile))
    line = after.stores[0].lines[0]
    assert line.product is None and line.withdrawn and "mælk" in line.withdrawn.reason


def test_everyday_goods_and_offers():
    item = groceries.Grocery(id="g", name="smør", query="smør", quantity=1)
    found = [product("Smør", price="20")]
    assert groceries.choose(item, "nemlig", found, family()).status == "ok"
    assert groceries.choose(item, "nemlig", found, family("mælk")).status == "ikke_glutenfri"
    soap = groceries.Grocery(id="s", name="håndsæbe", query="håndsæbe", quantity=1)
    assert groceries.choose(
        soap, "nemlig", [product("Håndsæbe m. mælk", price="20")], family("mælk")
    ).status in ("ok", "mangler")
    raw = {"nemlig": [product("Smør"), product("Bouillon", id="2")]}
    shown, _ = offers.parse_offers(raw, family("mælk"))
    assert [p.gluten.status for p in shown] == [NO, ASK]


# Private -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "wish",
    ["Kim er allergisk over for nødder, noget med laks", "laks til en med nøddeallergi",
     "laks, Kim har en allergi mod nødder", "laks, laktoseintolerant barn"],
)  # fmt: skip
def test_a_wish_never_tells_the_ai_about_an_allergy(wish):
    sent = ai.private_wish(wish, family("nødder")).lower()
    assert "allerg" not in sent and "intoleran" not in sent and "kim" not in sent
    assert "laks" in sent


def test_the_ai_is_not_told_and_its_answer_is_sorted_here(tmp_path):
    asked = []

    class Asker:
        async def ask(self, model, system, user):
            asked.append(system + user)
            numbers = list(range(40))
            return ai.Reply(
                text=json.dumps({"known": numbers, "recipes": []}),
                input_tokens=10,
                output_tokens=10,
            )

    def run(profile):
        budget = ai.Budget(tmp_path / "ai.json", 5.0)
        suggester = ai.Suggester(Asker(), next(iter(ai.PRICES)), budget)
        return asyncio.run(suggester.suggest("noget godt", profile, all_recipes()))

    run(family())
    answer = run(family("mælk", "æg"))
    assert asked[0] == asked[1]
    assert answer.allergic > 0
    assert not [r for r in answer.known if {"mælk", "æg"} & set(allergens.of(r).has)]


def test_nothing_is_logged(caplog):
    caplog.set_level(logging.DEBUG)
    profile = family("jordnødder", rules=PlanRules(offers_only=False))
    plan = planner.make_plan(profile, week_start=START, seed=1)
    shopping.build(plan, profile)
    quote(profile, product("Bouillon"))
    assert "jordnød" not in caplog.text and "Kim" not in caplog.text
