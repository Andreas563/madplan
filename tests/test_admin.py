"""Only the administrator gets into the administrator page, and deleting removes everything."""

import json
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import cli
from madplan.api import create_app
from madplan.auth import AuthError, Invite, Passkey, PasskeyAuth, Session, _hash, _now
from madplan.catalogue import Catalogue
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.storage import remove_household
from madplan.vault import Vault

from .test_auth import fake_register, logged_in, register

HOME = "abc123"
CALLS = [
    ("GET", "/admin/overview", None),
    ("GET", "/admin/alarms", None),
    ("POST", "/admin/households", {"name": "Nye"}),
    ("POST", f"/admin/households/{HOME}/link", None),
    ("PUT", f"/admin/households/{HOME}/limit", {"limit": 9}),
    ("DELETE", "/admin/invites/x", None),
    ("POST", "/admin/confirm", {"what": "household", "id": HOME}),
    ("POST", f"/admin/households/{HOME}/delete", {"name": "x", "challenge_id": "x", "credential": {}}),
    ("POST", "/admin/users/guestA/delete", {"challenge_id": "x", "credential": {}}),
]  # fmt: skip


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def world(tmp_path):
    """Andreas and a partner in the first household, and two people in another."""
    store, admin = logged_in(tmp_path, "adminA")
    _, partner = logged_in(tmp_path, "partnerA")
    _, guest = logged_in(tmp_path, "guestA", HOME)
    _, guest2 = logged_in(tmp_path, "guestB", HOME)
    data = store._load()
    data.labels[HOME] = "Familien Hansen"
    for p in data.passkeys:
        p.public_key = "cGs"
    store._save(data)
    store.set_admin("adminA", True)
    settings = Settings(data_dir=tmp_path, api_token="t", public_url="https://madplan.example.dk")
    goods = Catalogue(tmp_path / "catalogue.sqlite")
    with TestClient(create_app(settings, DemoGateway(), DemoGateway(), goods=goods)) as c:
        c.store, c.dir = store, tmp_path
        c.admin, c.partner, c.guest, c.guest2 = map(bearer, (admin, partner, guest, guest2))
        yield c


class Answer:
    new_sign_count = 1


@pytest.fixture
def passkey_ok(monkeypatch):
    """The signature is checked for real in test_browser_admin.py."""
    asked = []

    def verify(**kw):
        assert kw["require_user_verification"] and kw["expected_origin"].startswith("https://")
        asked.append(kw)
        return Answer()

    monkeypatch.setattr("madplan.auth.webauthn.verify_authentication_response", verify)
    return asked


def confirmed(c, what, target, credential="adminA"):
    res = c.post("/admin/confirm", json={"what": what, "id": target}, headers=c.admin)
    assert res.status_code == 200, res.text
    allowed = res.json()["options"]["allowCredentials"]
    assert [a["id"] for a in allowed] == ["adminA"]
    assert res.json()["options"]["userVerification"] == "required"
    return {"challenge_id": res.json()["challenge_id"], "credential": {"id": credential}}


def delete_home(c, body, name="Familien Hansen", home=HOME):
    return c.post(f"/admin/households/{home}/delete", json={"name": name, **body}, headers=c.admin)


def test_every_admin_call_refuses_everyone_else(world):
    routes = {
        (method.upper(), re.sub(r"\{\w+\}", "*", path))
        for path, methods in world.app.openapi()["paths"].items()
        if path.startswith("/admin")
        for method in methods
    }
    ids = {HOME, "guestA", "x"}
    tried = {(m, "/".join("*" if s in ids else s for s in p.split("/"))) for m, p, _ in CALLS}
    assert routes == tried  # a new call must be added to CALLS
    before = (world.dir / "auth.json").read_text()
    for who, status in [
        ({}, 401), (bearer("s_forkert"), 401), (bearer("t"), 403),
        (world.partner, 403), (world.guest, 403),
    ]:  # fmt: skip
        for method, path, body in CALLS:
            res = world.request(method, path, json=body, headers=who)
            assert res.status_code == status, (method, path, res.text)
            assert "Hansen" not in res.text
    assert (world.dir / "auth.json").read_text() == before
    assert world.get("/me", headers=world.partner).json()["admin"] is False
    assert world.get("/me", headers=world.admin).json()["admin"] is True


def test_the_role_stops_at_once_and_is_never_inherited(world, monkeypatch):
    fake_register(monkeypatch)
    for how in ({"recovery": "t"}, {"invite": world.store.new_invite("main")[0]}):
        session = register(world, **how).json()["session"]
        assert world.get("/admin/overview", headers=bearer(session)).status_code == 403
    # Someone in the household cannot put their own key in the administrator's place.
    monkeypatch.setattr("madplan.auth.bytes_to_base64url", lambda b: "adminA")
    refused = register(world, invite=world.store.new_invite("main")[0])
    assert refused.status_code == 400 and "i brug" in refused.json()["detail"]
    session = world.admin["Authorization"].removeprefix("Bearer ")
    assert world.get("/admin/overview", headers=bearer(session)).status_code == 200
    world.store.set_admin("adminA", False)
    assert world.get("/admin/overview", headers=bearer(session)).status_code == 403


def test_an_expired_session_is_not_the_administrator(tmp_path):
    store, _ = logged_in(tmp_path)
    store.set_admin("pk1", True)
    data = store._load()
    old = _now() - timedelta(seconds=1)
    data.sessions = [Session(hash=_hash("s_x"), passkey_id="pk1", created=old, expires=old)]
    store.path.write_text(data.model_dump_json())
    assert store.admin_of("s_x") is None and store.passkey_of("s_x") is None


def test_other_websites_cannot_send_an_action(world):
    for bad in ({"Origin": "https://ond.dk"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
        for method, path, body in CALLS:
            res = world.request(method, path, json=body, headers={**world.admin, **bad})
            assert res.status_code == 403
    good = {"Origin": "https://madplan.example.dk", "Sec-Fetch-Site": "same-origin"}
    assert world.get("/admin/overview", headers={**world.admin, **good}).status_code == 200


def test_the_overview_shows_access_and_nothing_private(world):
    profile = world.get("/profile", headers=world.guest).json()
    profile["household_name"], profile["wishes"] = "Hemmelig", ["Hemmelig"]
    profile["members"][0].update(name="Hemmelig", allergies=["mælk"])
    world.post("/households/me/consent", headers=world.guest)
    assert world.put("/profile", json=profile, headers=world.guest).status_code == 200
    code = world.post("/auth/invites", headers=world.guest).json()["code"]
    res = world.get("/admin/overview", headers=world.admin)
    assert res.headers["cache-control"] == "no-store" and "noindex" in res.headers["x-robots-tag"]
    assert not any(w in res.text for w in ("Hemmelig", "mælk", code, "hash", "public_key"))
    assert {s["store"] for s in res.json()["stores"]} == {"nemlig", "bilkatogo", "rema1000"}
    own, other = res.json()["households"]
    assert own["own"] and [u["you"] for u in own["users"]] == [True, False]
    assert set(other) == {"id", "name", "created", "own", "users", "limit"}
    assert other["name"] == "Familien Hansen" and len(other["users"]) == 2
    assert set(other["users"][0]) == {"id", "name", "created", "you"}
    assert [(i["household"], i["first"]) for i in res.json()["invites"]] == [(HOME, False)]


def test_a_household_is_started_by_a_link_that_works_once(world, monkeypatch):
    fake_register(monkeypatch)
    new = world.post("/admin/households", json={"name": " De \n Nye "}, headers=world.admin).json()
    assert new["name"] == "De Nye" and new["url"].startswith("https://madplan.example.dk/#ny=")
    code = new["url"].split("=")[1]
    assert code not in (world.dir / "auth.json").read_text()
    same = world.post("/admin/households", json={"name": "de nye"}, headers=world.admin)
    assert same.status_code == 400
    link = f"/admin/households/{new['household']}/link"
    newer = world.post(link, headers=world.admin).json()["url"].split("=")[1]
    assert register(world, invite=code).status_code == 400  # replaced
    answer = register(world, invite=newer).json()
    assert answer["recovery_code"]
    assert register(world, invite=newer).status_code == 400  # used
    # In use now: a link from the administrator would open somebody else's plan.
    assert world.post(link, headers=world.admin).status_code == 400
    assert world.post(f"/admin/households/{HOME}/link", headers=world.admin).status_code == 400
    assert world.post("/admin/households/main/link", headers=world.admin).status_code == 404


def test_a_household_has_room_for_six_and_nobody_is_removed(world, monkeypatch):
    fake_register(monkeypatch)
    c = world

    def limit(n, home=HOME):
        url = f"/admin/households/{home}/limit"
        return c.put(url, json={"limit": n}, headers=c.admin).status_code

    links = [c.post("/auth/invites", headers=c.guest).json()["code"] for _ in range(5)]
    assert [register(c, invite=x).status_code for x in links] == [200] * 4 + [400]
    assert c.post("/auth/invites", headers=c.guest).status_code == 400
    start = c.post("/auth/register/options", json={"name": "x"}, headers=c.guest)
    assert start.status_code == 400 and "fuld" in start.json()["detail"]
    assert limit(7) == 200
    # Two phones that both began while there was one place left: only one gets it.
    again = c.post("/auth/invites", headers=c.guest).json()["code"]
    starts = [
        c.post("/auth/register/options", json={"name": "x", "invite": i}).json()["challenge_id"]
        for i in (links[4], again)
    ]
    done = [
        c.post("/auth/register", json={"challenge_id": s, "credential": {}, "name": "x", "invite": i})
        for s, i in zip(starts, (links[4], again), strict=True)
    ]  # fmt: skip
    assert [r.status_code for r in done] == [200, 400]
    # Lower than those who are there: everyone stays, and the recovery code still works.
    code = c.post("/auth/recovery-code", headers=c.guest).json()["recovery_code"]
    assert limit(1) == 200 and len(c.store.passkeys(HOME)) == 7
    assert c.get("/profile", headers=c.guest2).status_code == 200
    assert register(c, recovery=code).status_code == 200
    assert len(c.store.passkeys(HOME)) == 8
    assert limit(3, "main") == 200 and c.post("/auth/invites", headers=c.partner).status_code == 200
    assert [limit(n) for n in (0, 21, -1)] == [422] * 3 and limit(5, "findesikke") == 400


def test_any_open_link_can_be_withdrawn(world):
    codes = [
        world.post("/auth/invites", headers=world.guest).json()["code"],
        world.post("/admin/households", json={"name": "Nye"}, headers=world.admin)
        .json()["url"].split("=")[1],
    ]  # fmt: skip
    # The partner neither sees nor withdraws the administrator's links.
    assert world.get("/auth/invites", headers=world.partner).json() == []
    for i in world.get("/admin/overview", headers=world.admin).json()["invites"]:
        assert world.delete(f"/auth/invites/{i['id']}", headers=world.partner).status_code == 404
        assert world.delete(f"/admin/invites/{i['id']}", headers=world.admin).status_code == 200
    assert not any(world.store.invite_valid(c) for c in codes)


def test_links_run_out_and_guessing_is_stopped(world):
    data = world.store._load()
    data.invites = [Invite(hash=_hash("gammel"), expires=_now(), household=HOME, by=HOME)]
    world.store.path.write_text(data.model_dump_json())
    assert register(world, invite="gammel").status_code == 400
    ok = world.store.new_invite(HOME)[0]
    for n in range(9):  # the address the proxy adds is last; the rest is made up by the caller
        h = {"X-Forwarded-For": f"10.0.0.{n}, 9.9.9.9"}
        body = {"name": "x", "invite": f"gæt{n}"}
        assert world.post("/auth/register/options", json=body, headers=h).status_code == 400
    body = {"name": "x", "invite": ok}
    assert world.post("/auth/register/options", json=body, headers=h).status_code == 200
    body["invite"] = "gæt"
    assert world.post("/auth/register/options", json=body, headers=h).status_code == 400
    body["invite"] = ok
    assert world.post("/auth/register/options", json=body, headers=h).status_code == 429
    assert world.post("/auth/register/options", json=body).status_code == 200  # someone else


def test_deleting_needs_the_name_and_the_passkey_for_that_one(world, passkey_ok):
    c = world
    assert delete_home(c, confirmed(c, "household", HOME), name="Familien").status_code == 400
    assert delete_home(c, {"challenge_id": "x", "credential": {"id": "adminA"}}).status_code == 400
    assert delete_home(c, confirmed(c, "household", "other")).status_code == 400
    assert delete_home(c, confirmed(c, "user", HOME)).status_code == 400
    assert delete_home(c, confirmed(c, "household", HOME, "partnerA")).status_code == 400
    login = c.post("/auth/login/options").json()["challenge_id"]
    body = {"challenge_id": login, "credential": {"id": "adminA"}}
    assert delete_home(c, body).status_code == 400
    assert passkey_ok == [] and c.get("/profile", headers=c.guest).status_code == 200
    body = confirmed(c, "household", HOME)
    assert delete_home(c, body, name=" familien  hansen ").status_code == 200
    assert delete_home(c, body).status_code == 404
    assert len(passkey_ok) == 1


def test_a_wrong_signature_deletes_nothing(world):
    assert delete_home(world, confirmed(world, "household", HOME)).status_code == 400
    assert world.get("/profile", headers=world.guest).status_code == 200


def test_deleting_a_household_leaves_nothing(world, passkey_ok):
    c = world
    c.post("/plans", json={"seed": 1}, headers=c.guest)
    folder = c.dir / "households" / HOME
    Vault(folder, HOME).add_key("guestA", "k")
    code = c.post("/auth/invites", headers=c.guest).json()["code"]
    recovery = c.post("/auth/recovery-code", headers=c.guest).json()["recovery_code"]
    ours = c.get("/profile", headers=c.partner).json()
    assert delete_home(c, confirmed(c, "household", HOME)).status_code == 200
    assert not folder.exists() and not list(c.dir.glob("deleted-*"))
    text = (c.dir / "auth.json").read_text()
    assert HOME not in text and "guest" not in text and "Hansen" not in text
    for who in (c.guest, c.guest2):
        assert c.get("/profile", headers=who).status_code == 401
    assert register(c, invite=code).status_code == 400
    assert register(c, recovery=recovery).status_code == 400
    assert not folder.exists()
    assert c.get("/profile", headers=c.partner).json() == ours


def test_a_request_that_is_running_cannot_bring_a_household_back(world, passkey_ok, monkeypatch):
    """It was let in just before, and makes the folder just after."""
    real = PasskeyAuth.check_session
    folder = world.dir / "households" / HOME

    def slow(self, token):
        household = real(self, token)
        if household == HOME:
            world.store.delete_household(HOME)
            remove_household(world.dir, HOME)
        return household

    monkeypatch.setattr(PasskeyAuth, "check_session", slow)
    assert world.get("/profile", headers=world.guest).status_code == 401
    assert not folder.exists()
    with pytest.raises(AuthError):
        world.store.new_invite(HOME)


def test_a_phone_that_is_joining_cannot_bring_a_household_back(world, monkeypatch):
    fake_register(monkeypatch)
    headers = world.guest
    start = world.post("/auth/register/options", json={"name": "x"}, headers=headers).json()
    monkeypatch.setattr(PasskeyAuth, "check_session", lambda *a: HOME)
    world.store.delete_household(HOME)
    body = {"challenge_id": start["challenge_id"], "credential": {}, "name": "x"}
    assert world.post("/auth/register", json=body, headers=headers).status_code == 400
    assert not world.store.exists(HOME)


def test_the_own_household_is_safe(world, passkey_ok):
    c = world
    assert delete_home(c, confirmed(c, "household", "main"), "Din egen husstand", "main").status_code == 400  # fmt: skip
    for user in ("adminA", "partnerA"):
        body = confirmed(c, "user", user)
        res = c.post(f"/admin/users/{user}/delete", json=body, headers=c.admin)
        assert res.status_code == 400
    # The partner cannot lock the administrator out from the settings either.
    assert c.delete("/auth/passkeys/adminA", headers=c.partner).status_code == 400
    assert c.get("/admin/overview", headers=c.admin).status_code == 200
    with pytest.raises(ValueError):
        remove_household(c.dir, "main")


def test_a_deleted_user_has_no_way_back_and_the_others_stay(world, passkey_ok):
    c = world
    c.get("/profile", headers=c.guest)
    vault = Vault(c.dir / "households" / HOME, HOME)
    vault.add_key("guestA", "k1")
    vault.add_key("guestB", "k2")
    recovery = c.post("/auth/recovery-code", headers=c.guest).json()["recovery_code"]
    code = c.post("/auth/invites", headers=c.guest).json()["code"]

    def delete(user):
        body = confirmed(c, "user", user)
        return c.post(f"/admin/users/{user}/delete", json=body, headers=c.admin)

    assert delete("guestA").status_code == 200
    assert c.get("/profile", headers=c.guest).status_code == 401
    assert register(c, recovery=recovery).status_code == 400
    assert register(c, invite=code).status_code == 400
    assert vault.load().keys == {"guestB": "k2"}
    assert c.get("/me", headers=c.guest2).json()["recovery"] is False
    assert delete("guestB").status_code == 400  # nobody could open what is left
    assert delete("guestA").status_code == 400


def test_links_from_before_the_page_are_shown_and_can_be_withdrawn(tmp_path):
    store, _ = logged_in(tmp_path)
    data = store._load()
    end = _now() + timedelta(days=3)
    data.invites = [Invite(hash=_hash("k"), expires=end, household="def456", label="Olsen")]
    data.passkeys.append(Passkey(id="g", public_key="x", name="g", created=_now(), household=HOME))
    raw = data.model_dump(mode="json", exclude={"made"})
    store.path.write_text(json.dumps(raw))
    homes, invites = store.overview("")
    assert [h.name for h in homes] == ["Din egen husstand", "Olsen", "Husstand abc1"]
    assert invites[0].first and store.withdraw_invite(invites[0].id)
    assert not store.invite_valid("k")


def test_the_command_on_the_server_chooses_the_administrator(tmp_path, monkeypatch, capsys):
    store, first = logged_in(tmp_path, "one")
    _, second = logged_in(tmp_path, "two\x1b[2J")
    logged_in(tmp_path, "guest", HOME)
    monkeypatch.setenv("MADPLAN_DATA_DIR", str(tmp_path))

    def run(answer, *args):
        monkeypatch.setattr("sys.argv", ["madplan", "admin", *args])
        monkeypatch.setattr("builtins.input", lambda _: answer)
        cli.main()
        return capsys.readouterr().out

    assert "ændret" in run("")
    for wrong in ("0", "3", "-1", "x"):
        with pytest.raises(SystemExit):
            run(wrong)
    assert not any(p.admin for p in store._load().passkeys)
    out = run("2")
    assert "guest" not in out and "\x1b" not in out
    assert store.admin_of(second) and not store.admin_of(first)
    assert not store.set_admin("guest", True)
    run("1", "--fjern")
    assert not store.admin_of(second)
