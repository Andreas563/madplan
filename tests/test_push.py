"""Reminders: what they say, who gets them, and that only the phone can read them."""

import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic import ValidationError

from madplan import planner, push
from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.groceries import GroceryBook, Regular
from madplan.planner import Purchase
from madplan.storage import Storage

from .test_auth import logged_in

# The example in RFC 8291, appendix A.
KEY = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
URL = "https://fcm.googleapis.com/fcm/send/abc"
# Always ahead of the clock: the server makes no plan for days that have gone.
FRIDAY = date.today() + timedelta(days=(4 - date.today().weekday()) % 7 or 7)


def phone(**changes):
    return push.SavedPhone(**{"endpoint": URL, "p256dh": KEY, "auth": AUTH, **changes})


def test_a_message_is_encrypted_as_the_standard_says():
    secret = int.from_bytes(push._unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big")
    ours = ec.derive_private_key(secret, ec.SECP256R1())
    salt = push._unb64("DGv6ra1nlYgDCS1FRnbzlw")
    out = push.encrypt(b"When I grow up, I want to be a watermelon", phone(), ours, salt)
    assert push._b64(out) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com:8080/x",
        "https://fcm.googleapis.com@evil.dk/x", "https://evil.dk/fcm.googleapis.com",
        "https://evilpush.apple.com/x", "https://push.apple.com.evil.dk/x", "",
    ],
)  # fmt: skip
def test_only_the_phone_makers_own_servers_are_called(url):
    with pytest.raises(ValidationError):
        phone(endpoint=url)
    assert phone(endpoint="https://web.push.apple.com/abc")


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setattr(planner, "today", lambda: FRIDAY - timedelta(days=2))  # days still to come
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        made = c.post("/plans", json={"seed": 1, "week_start": FRIDAY.isoformat()}).json()
    plan = Storage(tmp_path).load_plan(made["id"])
    for d in plan.dinners:
        d.freeze = []
    plan.dinners[3].freeze = ["torskefilet", "glutenfri boller", "glutenfri"]
    return plan


def test_what_the_reminders_say(plan):
    day = plan.dinners[3].date - timedelta(days=1)
    thaw = push.texts([plan], day)["thaw"]
    assert thaw == "Til i morgen: læg torskefilet og boller fra fryseren i køleskabet."
    plan.dinners[3].skipped = True
    assert "thaw" not in push.texts([plan], day)

    before = FRIDAY - timedelta(days=2)
    said = push.texts([plan], before)
    assert said == {"shop": "Madplanen begynder fredag. Husk at bestille varerne."}
    plan.purchase = Purchase(store="nemlig", at=datetime(2026, 12, 23))
    assert push.texts([plan], before) == {}

    end = FRIDAY + timedelta(days=plan.days - 1 - 2)
    assert push.texts([plan], end) == {
        "plan": "Madplanen slutter torsdag. Lav en til de næste dage."
    }
    later = plan.model_copy(update={"week_start": FRIDAY + timedelta(days=plan.days)})
    assert "plan" not in push.texts([later, plan], end)
    assert push.texts([], end) == {}


def test_an_old_plan_is_not_told_to_thaw_what_was_never_frozen(tmp_path, plan):
    """The advice saved with the plan may be from before the app knew how long meat keeps."""
    for d in plan.dinners:
        d.freeze = ["det hele"]
    now = push._as_now(Storage(tmp_path), plan)
    assert now.dinners[0].freeze == []
    assert not any("det hele" in d.freeze for d in now.dinners)


class Server:
    """Apple, Google and Mozilla."""

    def __init__(self):
        self.calls, self.status = [], 201

    def __call__(self, request):
        self.calls.append(request)
        return httpx.Response(self.status)


@pytest.fixture
def server():
    return Server()


@pytest.fixture
def sender(tmp_path, server):
    client = httpx.AsyncClient(transport=httpx.MockTransport(server))
    return push.Sender(tmp_path / "push-key.pem", "https://madplan.example", client)


def test_what_runs_out_is_named_but_nothing_private(tmp_path, plan):
    storage, before = Storage(tmp_path), FRIDAY - timedelta(days=2)
    bought = [
        {"plan": str(n), "on": before - timedelta(days=d), "quantity": 1}
        for n, d in enumerate((56, 28))
    ]
    names = ("Kaffe", "Glutenfri havregryn", "Tamponer", "Glutenfri øl", "Vingummi")
    storage.save_groceries(GroceryBook(
        regulars=[Regular(name=n, query=n, bought=bought) for n in names]
    ))  # fmt: skip
    left = push.running_out(storage, None, before)
    assert sorted(left) == ["havregryn", "kaffe", "vingummi"]
    assert push.texts([plan], before, ["kaffe", "havregryn"])["shop"].endswith(
        "Er I ved at løbe tør for kaffe og havregryn?"
    )
    storage.save_profile(storage.load_profile().model_copy(update={"hide_treats": True}))
    assert "vingummi" not in push.running_out(storage, None, before)


async def test_each_phone_gets_one_a_day_at_its_hour(tmp_path, plan, sender, server):
    storage = Storage(tmp_path)
    storage.save_plan(plan)
    book = push.PhoneBook(storage)
    book.put(phone(passkey_id="a"))
    book.put(phone(endpoint=URL + "2", passkey_id="gone"))
    book.put(phone(endpoint=URL + "3", passkey_id="a", kinds=["thaw"]))
    book.put(phone(endpoint=URL + "4", passkey_id="a", hour=8))
    two = FRIDAY - timedelta(days=2)
    at = datetime(two.year, two.month, two.day, 18, 3, tzinfo=push.DENMARK)

    async def look(when=at):
        await push.remind(sender, lambda: [(storage, {"a"}, False)], when)
        return [str(r.url) for r in server.calls]

    assert await look(at - timedelta(hours=2)) == []
    server.status = 500
    await look()
    server.status = 201
    assert await look() == [URL, URL]  # tried again
    assert await look() == [URL, URL]  # once a day; and nothing for the one with nothing to say
    assert book.find(URL + "2") is None  # its passkey is deleted
    call = server.calls[-1]
    assert b"Madplanen" not in call.content and call.headers["ttl"]
    assert call.headers["authorization"].endswith(f"k={sender.public_key}")
    server.status = 410
    book.put(phone(passkey_id="a"))
    await look()
    assert book.find(URL) is None


def test_a_phone_turns_them_on_and_off_and_no_other_household_can(tmp_path, sender, server):
    _, owner = logged_in(tmp_path, "owner")
    _, guest = logged_in(tmp_path, "guests12", "abc123")
    ours, theirs = ({"Authorization": f"Bearer {t}"} for t in (owner, guest))
    app = create_app(Settings(data_dir=tmp_path), DemoGateway(), DemoGateway(), sender=sender)
    mine = {"endpoint": URL}
    with TestClient(app) as c:
        assert c.get("/push").status_code == 401
        assert c.get("/push", headers=ours).json() == {"key": sender.public_key}
        assert c.post("/push/mine", json=mine, headers=ours).json() is None
        body = {**mine, "p256dh": KEY, "auth": AUTH, "kinds": ["shop"], "hour": 8}
        assert c.put("/push", json=body, headers=ours).is_success
        assert c.post("/push/mine", json=mine, headers=ours).json() == body
        assert c.post("/push/mine", json=mine, headers=theirs).json() is None
        c.post("/push/off", json=mine, headers=theirs)
        assert c.post("/push/test", json=mine, headers=theirs).status_code == 404
        assert not server.calls
        assert c.post("/push/test", json=mine, headers=ours).is_success and len(server.calls) == 1
        saved = json.loads((tmp_path / "push.json").read_text())
        assert saved[0]["passkey_id"]
        for wrong in ({"endpoint": "https://10.0.0.1/x"}, {"p256dh": "AAAA"}, {"auth": "AA"},
                      {"hour": 3}, {"kinds": ["andet"]}):  # fmt: skip
            assert c.put("/push", json={**body, **wrong}, headers=ours).status_code == 422
        c.post("/push/off", json=mine, headers=ours)
        assert not (tmp_path / "push.json").exists()
    without = create_app(Settings(data_dir=tmp_path), DemoGateway())
    with TestClient(without) as c:
        assert c.get("/push", headers=ours).status_code == 404
