"""The time of year: a preference between dishes, never a rule."""

from datetime import date

import pytest

from madplan import planner
from madplan.allergens import conflicts
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import DINNERS, KNOWN, Ingredient, Recipe, is_gluten_free
from madplan.season import fit

JANUARY, JULY = date(2027, 1, 4), date(2027, 7, 5)  # both Mondays
BY_ID = {r.id: r for r in [*DINNERS, *KNOWN]}


def profile(seasonal=True, **more):
    member = Member(name="A", celiac=True, allergies=more.pop("allergies", []))
    return Profile(members=[member], rules=PlanRules(offers_only=False, seasonal=seasonal), **more)


def recipe(name, *ingredients, dish=None, **more):
    return Recipe(
        id="x", name=name, minutes=30, protein="bælgfrugter", dish=dish, **more,
        ingredients=[Ingredient(name=n, amount=1, unit="stk", group="grønt") for n in ingredients],
    )  # fmt: skip


@pytest.mark.parametrize(
    "r",
    [
        recipe("Gryde", dish="gryderet"),
        recipe("Rosenkål og pastinak", "rosenkål", "pastinakker"),
        recipe("Vores kyllingesuppe"),
        recipe("Simremad", "grønkål"),
        BY_ID["sej-rodfrugter"],
    ],
)
def test_winter_dishes(r):
    assert fit(r, JANUARY) > 0.3 and fit(r, JULY) < -0.3


@pytest.mark.parametrize(
    "r",
    [
        recipe("Salat", dish="salat"),
        recipe("Grillet kylling med ris"),
        recipe("Kold agurkesuppe", dish="suppe"),
        recipe("Tomat og squash", "tomater", "squash"),
        BY_ID["nicoise-tun"],
    ],
)
def test_summer_dishes(r):
    assert fit(r, JULY) > 0.3 and fit(r, JANUARY) < -0.3


@pytest.mark.parametrize(
    "r",
    [
        recipe("Ris", "løg", "ris", "hakkede tomater", "frosne ærter", "syltede agurker"),
        recipe("Noget ukendt", "drageøjne"),
        recipe("Skål", "tomatpuré", "granatæble"),
        recipe("Bøf med kold sauce"),
    ],
)
def test_the_same_all_year_says_nothing(r):
    assert {fit(r, date(2027, m, 1)) for m in range(1, 13)} == {0}


def test_a_season_goes_over_new_year():
    r = recipe("Rosenkål", "rosenkål")  # October to March
    at = {m: fit(r, date(2027, m, 15)) for m in range(1, 13)}
    assert at[12] == at[1] == at[10] == at[3] > 0
    assert at[9] == at[4] == 0
    assert at[7] < 0
    assert fit(r, date(2026, 12, 31)) == fit(r, date(2027, 1, 1))


def test_every_dish_is_within_the_bounds():
    for r in DINNERS:
        assert all(-1 <= fit(r, date(2027, m, 1)) <= 1 for m in range(1, 13))


def average(day, seasonal):
    total = []
    for seed in range(25):
        who = profile(seasonal, excluded_recipes=[r.id for r in KNOWN])  # the app's own year round
        plan = planner.make_plan(who, [], week_start=day, seed=seed, madpakke=False)
        total += [fit(BY_ID[d.recipe_id], d.date) for d in plan.dinners]
    return sum(total) / len(total)


@pytest.mark.parametrize("day", [JANUARY, JULY])
def test_more_dishes_of_the_season_when_it_is_on(day):
    assert average(day, True) > average(day, False) + 0.1


def test_off_never_asks_and_draws_the_same(monkeypatch):
    def dishes(seasonal):
        plan = planner.make_plan(profile(seasonal), [], week_start=JANUARY, seed=4)
        swapped = planner.swap_dinner(plan, 2, profile(seasonal), seed=5)
        return [(d.recipe_id, d.reason) for d in [*plan.dinners, *swapped.dinners]]

    off = dishes(False)
    assert not any(reason == "Passer til årstiden." for _, reason in off)
    # With no season in anything, on is the plan it always was: it takes no draw of its own.
    monkeypatch.setattr(planner.season, "fit", lambda r, day: 0.0)
    assert dishes(True) == off
    monkeypatch.setattr(planner.season, "fit", lambda r, day: 1 / 0)
    assert dishes(False) == off


def test_the_plan_says_so():
    reasons = {}
    for seed in range(5):
        for d in planner.make_plan(profile(), [], week_start=JANUARY, seed=seed).dinners:
            reasons.setdefault(d.reason, []).append(fit(BY_ID[d.recipe_id], d.date))
    assert min(reasons["Passer til årstiden."]) >= planner.IN_SEASON


def test_what_they_say_goes_first():
    for seed in range(8):
        who = profile(
            wishes=["fransk salat fredag"], favourite_recipes=["halloumi-quinoasalat"],
            excluded_recipes=["sej-rodfrugter"], dislikes=["porrer"], allergies=["mælk"],
        )  # fmt: skip
        plan = planner.make_plan(who, [], week_start=JANUARY, seed=seed)
        dishes = [BY_ID[d.recipe_id] for d in plan.dinners]
        assert dishes[4].id == "nicoise-tun"
        for r in dishes:
            assert is_gluten_free(r) and not conflicts(r, who.allergies())
            assert r.id != "sej-rodfrugter"
            assert not any("porre" in i.name for i in r.ingredients)
        who = profile(favourite_recipes=["halloumi-quinoasalat"])
        plan = planner.make_plan(who, [], week_start=JANUARY, seed=seed)
        assert "halloumi-quinoasalat" in [d.recipe_id for d in plan.dinners]


def test_a_like_is_worth_more_than_the_season():
    assert 2 * planner.SEASON + 1 <= 5  # the like, against the worst dish and the worst draw


def test_the_recipe_they_chose_is_the_one_that_counts():
    ours = recipe("Bønnefad", "tomater")
    chosen = ours.model_copy(
        update={"variant": "anden", "ingredients": recipe("x", "grønkål").ingredients}
    )
    assert fit(ours, JANUARY) < 0 < fit(chosen, JANUARY)


def test_a_profile_from_before_has_it_on():
    assert Profile.model_validate({"rules": {"offers_only": False}}).rules.seasonal is True
