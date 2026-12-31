"""Wishes last until they are removed, and come at least every 14 days."""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import planner
from madplan.allergens import conflicts
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, PlanRules, Profile
from madplan.recipes import KNOWN, find, is_gluten_free

MONDAY = date(2027, 1, 4)
WISHES = ["tacos fredag", "noget med laks", "kyllingesuppe", "lasagne", "frikadeller"]


def profile(*wishes, **rules):
    return Profile(
        members=[Member(name="A"), Member(name="B", celiac=True)],
        wishes=list(wishes),
        rules=PlanRules(offers_only=False, **rules),
    )


def buy(plan):
    plan.purchase = planner.Purchase(store="nemlig", at=datetime(2027, 1, 1))
    return plan


def weeks(who, count, days=7, bought=True, seed=1):
    """So many plans in a row, made like the app does it."""
    plans, start = [], MONDAY
    for n in range(count):
        plan = planner.make_plan(
            who, week_start=start, days=days, seed=seed + n,
            served=planner.served_dinners(plans, start, start),
            eaten=planner.eaten_dishes(plans, start),
        )  # fmt: skip
        plans.append(buy(plan) if bought else plan)
        start += timedelta(days=days)
    return plans


def fits(wish, recipe):
    _, words = planner._wish(wish)
    return planner._wish_match(recipe, words) >= 4 * len(words)


def days_with(wish, plans):
    return [
        (d.date - MONDAY).days for p in plans for d in p.dinners if fits(wish, find(d.recipe_id))
    ]


@pytest.mark.parametrize("days", [5, 7, 10, 14])
def test_every_wish_comes_at_least_every_14_days(days):
    who = profile(*(WISHES if days >= 7 else WISHES[1:]))
    plans = weeks(who, 70 // days, days, seed=3)  # not every draw keeps the promise
    for wish in who.wishes:
        got = days_with(wish, plans)
        assert got[0] < 14, wish
        assert all(b - a <= 14 for a, b in zip(got, [*got[1:], 70 - 1], strict=True)), (wish, got)
    assert all(is_gluten_free(find(d.recipe_id)) for p in plans for d in p.dinners)


def test_a_wish_had_last_week_waits_and_then_goes_before_the_month():
    first, second, third = weeks(profile("lasagne"), 3)
    assert days_with("lasagne", [first]) and days_with("lasagne", [third])
    assert not days_with("lasagne", [second])
    assert not any("lasagne" in w for p in (first, second, third) for w in p.warnings)


def test_more_wishes_for_a_day_than_there_are_take_turns():
    who = profile("tacos fredag", "suppe fredag")
    who.excluded_recipes = [r.id for r in KNOWN]  # one of them fits both wishes
    first, second = weeks(who, 2, seed=3)  # no other soup by chance the first week
    names = [find(p.dinners[4].recipe_id) for p in (first, second)]
    assert {fits("tacos", r) for r in names} == {True, False}
    assert {fits("suppe", r) for r in names} == {True, False}
    assert sum("Ikke plads til" in w for w in first.warnings) == 1
    assert not any("Ikke plads til" in w for w in second.warnings)


@pytest.mark.parametrize("bought", [True, False])
def test_too_many_wishes_take_turns_also_when_no_plan_is_marked_as_bought(bought):
    many = ["laks", "tacos", "lasagne", "frikadeller", "kyllingesuppe", "pizza", "chili",
            "risotto", "gullasch", "omelet"]  # fmt: skip
    who = profile(*many)
    who.wishes = [w for w in many if any(fits(w, r) for r in planner.dinner_pool(who))]
    assert len(who.wishes) > 7
    plans = []
    for n in range(2):  # looked at the week after, so an unbought plan was not eaten
        start = MONDAY + timedelta(days=7 * n)
        served = planner.served_dinners(plans, start, start)
        plan = planner.make_plan(who, week_start=start, seed=n, served=served)
        plans.append(buy(plan) if bought else plan)
    assert any("Ikke plads til" in w for w in plans[0].warnings)
    assert all(days_with(w, plans) for w in who.wishes)


def test_rye_bread_keeps_its_days_when_the_wishes_can_wait():
    who = profile(*WISHES, "suppe", rye_dinners=3)
    first, second = weeks(who, 2)
    for plan in (first, second):
        assert sum(d.recipe_id.startswith("rugbroed") or "ugbrød" in d.name
                   for d in plan.dinners) == 3  # fmt: skip
    assert all(days_with(w, [first, second]) for w in who.wishes)


def test_a_wish_is_not_put_on_a_day_they_are_away():
    away = {MONDAY + timedelta(days=n) for n in range(6)}
    plan = planner.make_plan(profile("lasagne"), week_start=MONDAY, seed=1, away=away)
    assert days_with("lasagne", [plan])[-1] == 6


def test_what_counts_as_had():
    plan = planner.make_plan(profile(), week_start=MONDAY, seed=1)
    end, later = MONDAY + timedelta(days=7), MONDAY + timedelta(days=9)
    had = lambda now: {s.date for s in planner.served_dinners([plan], end, now) if s.had}
    assert len(had(MONDAY)) == 7 and not had(later)
    buy(plan).dinners[2].skipped = True
    assert had(later) == {d.date for d in plan.dinners} - {plan.dinners[2].date}


def test_allergies_and_what_they_avoid_go_before_a_wish():
    for member in (Member(name="A", allergies=["fisk"]), Member(name="A", avoids=["fisk"])):
        who = Profile(members=[member], wishes=["laks"], rules=PlanRules(offers_only=False))
        for seed in range(5):
            plan = planner.make_plan(who, week_start=MONDAY, seed=seed)
            assert not any(conflicts(find(d.recipe_id), ["fisk"]) for d in plan.dinners)
        assert any('passer til ønsket "laks"' in w for w in plan.warnings)


def test_the_app_remembers_across_plans(tmp_path, monkeypatch):
    monkeypatch.setattr(planner, "today", lambda: MONDAY)
    settings = Settings(data_dir=tmp_path, api_token="t")
    with TestClient(create_app(settings, DemoGateway()),
                    headers={"Authorization": "Bearer t"}) as c:  # fmt: skip
        who = c.get("/profile").json() | {"wishes": ["lasagne"]}
        assert c.put("/profile", json=who).status_code == 200
        got = []
        for n in range(3):
            start = MONDAY + timedelta(days=7 * n)
            answer = c.post("/plans", json={"week_start": start.isoformat()})
            assert answer.status_code == 200, answer.text
            got.append(any("asagne" in d["name"] for d in answer.json()["dinners"]))
        assert got == [True, False, True]
        assert c.get("/profile").json()["wishes"] == ["lasagne"]


def test_an_old_plan_says_when_a_dish_holds_something_disliked():
    from madplan.planner import make_plan
    from madplan.profile import Member, Profile
    from madplan.ready import recipe_of
    from madplan.recipes import ReadyMeal
    from madplan.shopping import build

    meal = ReadyMeal(store="nemlig", id="1", name="Jordskokkesuppe", price="30", protein="fisk")
    soup = recipe_of(meal)
    plan = make_plan(Profile(), seed=1)
    plan.dinners[0].recipe_id = soup.id
    plan.dinners[0].leftover = False
    disliker = Profile(members=[Member(name="A", dislikes=["jordskok"])])
    found = build(plan, disliker, [soup]).disliked
    assert [(c.name, c.allergens) for c in found] == [("Jordskokkesuppe", ["jordskok"])]
    assert not build(plan, Profile(), [soup]).disliked
