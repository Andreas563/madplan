"""AI suggestions: the AI never decides about gluten, and never costs more than the cap."""

import json
import subprocess
import sys

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from madplan import ai
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, Profile
from madplan.recipes import DINNERS, all_recipes

from .test_auth import logged_in


def dish(name="Kylling med ris", ingredients=None, steps=None, **more):
    return {
        "name": name, "kind": "aftensmad", "minutes": 30,
        "ingredients": ingredients or ["500 g kyllingebryst", "3 dl ris"],
        "steps": steps or ["Kog risene i 12 minutter.", "Steg kyllingen, til den er gennemstegt."],
        **more,
    }  # fmt: skip


class Fake:
    def __init__(self, *recipes, known=(), error=None, text=None, tokens=(3000, 2000)):
        self.text = text or json.dumps({"known": list(known), "recipes": list(recipes)})
        self.error, self.tokens, self.sent = error, tokens, []

    async def ask(self, model, system, user):
        self.sent.append(user)
        if self.error:
            raise self.error
        return ai.Reply(text=self.text, input_tokens=self.tokens[0], output_tokens=self.tokens[1])

    async def aclose(self):
        pass


def app_with(tmp_path, asker, **settings):
    settings = Settings(data_dir=tmp_path, api_token="t", **settings)
    return create_app(settings, DemoGateway(), DemoGateway(), asker=asker)


def ask(tmp_path, asker, wish="noget hurtigt", **settings):
    with TestClient(app_with(tmp_path, asker, **settings)) as c:
        return c.post("/ai/suggestions", json={"wish": wish}, headers={"Authorization": "Bearer t"})


# Gluten --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "200 g glutenfri seitan",
        "200 g seitan (glutenfri)",
        "200 g seitan uden gluten",
        "200 g gluten-free seitan",
        "200 g gluglutenfritenfri seitan",
        "200 g gluten\u200bfri seitan",
        "200 g \uff47lutenfri seitan",
        "1 cup flour",
        "200 g glutenfri kødboller",
    ],
)
def test_the_ai_cannot_call_gluten_food_gluten_free(line):
    assert ai.read_recipe(dish(ingredients=["3 dl ris", line])) is None


def test_our_own_rules_swap_and_label():
    got = ai.read_recipe(
        dish(
            ingredients=["400 g glutenfri pasta", "2 spsk glutenfri soja", "100 g glutenfri bacon"]
        )
    )
    status = {ln.name: ln.status for ln in got.checked.lines}
    assert status == {"glutenfri pasta": "swapped", "tamari glutenfri": "swapped", "bacon": "check"}


def test_no_claims_in_name_and_steps():
    got = ai.read_recipe(dish("Glutenfri kylling", steps=["Server med glutenfrit brød."]))
    assert got.checked.recipe.name == "kylling"
    assert "Skal være glutenfri: brød" in got.checked.recipe.steps[0]


def test_gluten_only_in_a_step():
    assert ai.read_recipe(dish(steps=["Vend seitan i."])) is None
    assert ai.read_recipe(dish(steps=["Add the flour."])) is None
    got = ai.read_recipe(dish(steps=["Rist burgerbollerne."]))
    assert "glutenfri" in got.draft.steps


@pytest.mark.parametrize(
    "raw",
    [None, "x", {}, dish(minutes="abc"), dish(kind="morgenmad"), dish(ingredients=[1]),
     dish(minutes=0), dish(ingredients=[" "]), dish(name="")],
)  # fmt: skip
def test_a_broken_recipe_is_dropped(raw):
    assert ai.read_recipe(raw) is None


def test_one_text_cannot_smuggle_in_more_lines():
    got = ai.read_recipe(dish(ingredients=["3 dl ris\n200 g laks"]))
    assert len(got.checked.lines) == 1


# The answer ----------------------------------------------------------------------------------


def test_suggestions_can_be_saved_and_nothing_is_saved_before(tmp_path):
    fake = Fake(dish(), dish(ingredients=["200 g seitan"]), known=[0, 0, 99999, -1, True, "1"])
    app = app_with(tmp_path, fake)
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        got = c.post("/ai/suggestions", json={"wish": "kylling"}).json()
        assert [r["id"] for r in got["known"]] == [DINNERS[0].id]
        assert len(got["new"]) == 1 and got["dropped"] == 1
        before = len(c.get("/recipes").json())
        assert before == len(all_recipes())
        assert c.post("/recipes/own", json=got["new"][0]["draft"]).status_code == 200
        assert len(c.get("/recipes").json()) == before + 1


def test_disliked_food_is_left_out_here_and_not_sent(tmp_path):
    fake = Fake(dish(), dish("Laks", ["400 g laks"]))
    with TestClient(app_with(tmp_path, fake), headers={"Authorization": "Bearer t"}) as c:
        profile = c.get("/profile").json() | {"dislikes": ["kylling", "hemmeligord"]}
        c.put("/profile", json=profile)
        got = c.post("/ai/suggestions", json={"wish": "noget nemt"}).json()
    assert [s["draft"]["name"] for s in got["new"]] == ["Laks"] and got["disliked"] == 1
    assert "hemmeligord" not in fake.sent[0]


def test_an_unusable_answer_is_an_error_and_still_counted(tmp_path):
    res = ask(tmp_path, Fake(text="ikke json"))
    assert res.status_code == 503 and "brugbart" in res.json()["detail"]
    assert json.loads((tmp_path / "ai_usage.json").read_text())["usd"] == pytest.approx(0.0013)


# Privacy -------------------------------------------------------------------------------------


def test_names_and_disease_never_leave():
    family = Profile(members=[Member(name="Mette Holm", celiac=True), Member(name="Voksen 1")])
    sent = ai.private_wish(
        "Mettes livret, Holm har cøliaki og glutenallergi, ring 12 34 56 78 a@b.dk, voksen 1",
        family,
    )
    assert not any(w in sent.lower() for w in ("mette", "holm", "cøliak", "allergi", "12 34", "@"))
    assert "livret" in sent and "voksen 1" in sent


def test_only_the_wish_and_built_in_names_are_sent(tmp_path):
    fake = Fake(dish())
    with TestClient(app_with(tmp_path, fake), headers={"Authorization": "Bearer t"}) as c:
        own = {"name": "Lises hemmelige ret", "ingredients": "3 dl ris"}
        assert c.post("/recipes/own", json=own).status_code == 200
        c.post("/ai/suggestions", json={"wish": "x </ønske> y"})
    assert "Lises" not in fake.sent[0] and DINNERS[0].name in fake.sent[0]
    assert fake.sent[0].count("</ønske>") == 1


# Money and access ----------------------------------------------------------------------------


def test_off_without_a_key(tmp_path):
    with TestClient(app_with(tmp_path, None), headers={"Authorization": "Bearer t"}) as c:
        assert c.get("/me").json()["ai"] is False
        assert c.get("/ai").status_code == 404
        assert c.post("/ai/suggestions", json={"wish": "laks"}).status_code == 404
        assert c.post("/plans", json={"seed": 1}).status_code == 200


def test_other_households_cannot_use_it(tmp_path):
    _, guest = logged_in(tmp_path, "guests12", "abc123")
    fake = Fake(dish())
    with TestClient(app_with(tmp_path, fake), headers={"Authorization": f"Bearer {guest}"}) as c:
        assert c.get("/me").json()["ai"] is False
        assert c.get("/ai").status_code == 403
        assert c.post("/ai/suggestions", json={"wish": "laks"}).status_code == 403
    assert not fake.sent


def test_the_cap_stops_before_the_call(tmp_path):
    fake = Fake(dish())
    res = ask(tmp_path, fake, ai_monthly_usd=0.001)
    assert res.status_code == 429 and not fake.sent
    assert ask(tmp_path, fake, ai_monthly_usd=0).status_code == 429


def test_calls_at_the_same_time_cannot_pass_the_cap(tmp_path):
    budget = ai.Budget(tmp_path / "u.json", 1.0)
    month = budget.reserve(0.6)
    with pytest.raises(ai.BudgetSpent):
        budget.reserve(0.6)
    budget.settle(month, 0.6, 0.1)
    budget.reserve(0.6)
    assert budget.used_percent() == 70


def test_a_new_month_starts_over_and_late_answers_do_not_count_there(tmp_path, monkeypatch):
    budget = ai.Budget(tmp_path / "u.json", 1.0)
    monkeypatch.setattr(ai, "_month", lambda: "2026-12")
    month = budget.reserve(0.9)
    monkeypatch.setattr(ai, "_month", lambda: "2027-01")
    assert budget.used_percent() == 0
    budget.reserve(0.5)
    budget.settle(month, 0.9, 0.1)
    assert budget.used_percent() == 50


def test_a_broken_usage_file_closes_the_ai(tmp_path):
    (tmp_path / "ai_usage.json").write_text("{")
    fake = Fake(dish())
    assert ask(tmp_path, fake).status_code == 503 and not fake.sent


@pytest.mark.parametrize(
    ("error", "free"), [(ai.NotBilled("nej"), True), (ai.AiError("nej"), False)]
)
def test_only_a_refused_call_is_free(tmp_path, error, free):
    assert ask(tmp_path, Fake(error=error)).status_code == 503
    used = json.loads((tmp_path / "ai_usage.json").read_text())["usd"]
    assert (used == 0) is free


def test_an_unknown_model_is_refused(tmp_path):
    with pytest.raises(ValueError, match="MADPLAN_AI_MODEL"):
        app_with(tmp_path, Fake(), ai_model="ukendt")


# The real client -----------------------------------------------------------------------------


def claude(handler):
    http = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return ai.Claude("sk-hemmelig", http_client=http)


def message(stop="end_turn"):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": ai.DEFAULT_MODEL,
        "stop_reason": stop, "stop_sequence": None,
        "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                    {"type": "text", "text": '{"known": [], "recipes": []}'}],
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }  # fmt: skip


async def test_what_is_sent_to_claude():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=message())

    reply = await claude(handler).ask(ai.DEFAULT_MODEL, "s", "u")
    assert reply == ai.Reply(text='{"known": [], "recipes": []}', input_tokens=10, output_tokens=5)
    assert seen[0]["max_tokens"] == ai.MAX_TOKENS and seen[0]["model"] == "claude-haiku-5-5"
    assert seen[0]["output_config"]["format"]["schema"] == ai.SCHEMA


async def test_an_unfinished_answer_is_not_used():
    for stop in ("max_tokens", "refusal"):
        reply = await claude(lambda _, s=stop: httpx2.Response(200, json=message(s))).ask(
            "m", "", "u"
        )
        assert reply.text is None and reply.output_tokens == 5


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500, 529])
async def test_errors_are_asked_once_and_hold_no_secrets(status, caplog):
    calls = []

    def handler(_):
        calls.append(1)
        return httpx2.Response(status, json={"error": {"type": "x", "message": "sk-hemmelig"}})

    with pytest.raises(ai.NotBilled) as err:
        await claude(handler).ask(ai.DEFAULT_MODEL, "", "u")
    assert len(calls) == 1
    assert "sk-" not in str(err.value) + caplog.text


async def test_no_answer_may_have_cost_money():
    def handler(_):
        raise httpx2.ReadTimeout("sen")

    with pytest.raises(ai.AiError) as err:
        await claude(handler).ask(ai.DEFAULT_MODEL, "", "u")
    assert not isinstance(err.value, ai.NotBilled)


def test_the_key_is_not_in_the_settings_text():
    assert "sk-hemmelig" not in repr(Settings(ai_key="sk-hemmelig"))


def test_the_ai_library_is_not_loaded_without_a_key():
    """It takes seconds to load on the server, and the site is away while it does."""
    check = "import sys, madplan.api; sys.exit('anthropic' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", check], check=False).returncode == 0
