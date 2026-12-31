"""Other households share the server, never the plans, the cart or the store logins."""

import re

import pytest
from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.auth import AuthData, AuthError, Passkey, PasskeyAuth, _now
from madplan.config import Settings
from madplan.demo import DemoGateway

from .test_auth import fake_register, logged_in, register


class Spy(DemoGateway):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def call(self, tool, arguments):
        self.calls.append(tool)
        return await super().call(tool, arguments)


@pytest.fixture
def world(tmp_path):
    """The app with the owner's phone and a phone from another household."""
    _, owner = logged_in(tmp_path, "owner")
    _, guest = logged_in(tmp_path, "guests12", "abc123")
    ours, theirs = Spy(), Spy()
    PasskeyAuth(tmp_path).set_admin("owner", True)
    settings = Settings(data_dir=tmp_path, api_token="t", store_login_url="http://127.0.0.1:9")
    with TestClient(create_app(settings, ours, theirs)) as c:
        c.ours, c.theirs = ours, theirs
        c.owner = {"Authorization": f"Bearer {owner}"}
        c.guest = {"Authorization": f"Bearer {guest}"}
        yield c


def test_every_store_login_endpoint_is_closed_to_other_households(world):
    plan = world.post("/plans", json={"seed": 1}, headers=world.guest).json()["id"]
    calls = [
        ("GET", "/rema-stores?q=8462", None),
        ("PUT", "/rema-store", {"id": 1}),
        ("POST", f"/plans/{plan}/purchase/check", None),
        ("POST", "/auth/invites", {"new_household": True}),
    ]
    for method, path, body in calls:
        res = world.request(method, path, json=body, headers=world.guest)
        assert res.status_code == 403, (method, path, res.text)
    # These have their own version for other households. Without the service for it: closed.
    login = {"email": "a@b.dk", "password": "x"}
    assert world.get("/store-logins", headers=world.guest).status_code == 404
    assert world.post("/store-logins/nemlig", json=login, headers=world.guest).status_code == 404
    assert world.delete("/store-logins/nemlig", headers=world.guest).status_code == 404
    world.post(f"/plans/{plan}/compare", headers=world.guest)
    res = world.post(f"/plans/{plan}/checkout", json={"confirm": True}, headers=world.guest)
    assert res.status_code == 409
    assert world.post(f"/plans/{plan}/checkout/check", headers=world.guest).status_code == 404
    assert world.ours.calls == []


def test_the_store_connection_with_logins_is_never_used_for_others(world):
    world.get("/profile", headers=world.guest)
    world.get("/offers", headers=world.guest)
    plan = world.post("/plans", json={"seed": 1}, headers=world.guest).json()["id"]
    assert world.post(f"/plans/{plan}/compare", headers=world.guest).status_code == 200
    assert world.ours.calls == []
    assert world.theirs.calls


def test_plans_profiles_and_recipes_are_separate(world):
    mine = world.post("/plans", json={"seed": 1}, headers=world.owner).json()["id"]
    profile = world.get("/profile", headers=world.owner).json()
    profile["household_name"] = "Hemmelig"
    world.put("/profile", json=profile, headers=world.owner)
    assert world.get("/plans", headers=world.guest).json() == []
    for method, path in [
        ("GET", ""), ("GET", "/shopping-list"), ("POST", "/compare"), ("GET", "/compare"),
        ("GET", "/checkout"), ("DELETE", "/purchase"),
    ]:  # fmt: skip
        assert world.request(method, f"/plans/{mine}{path}", headers=world.guest).status_code == 404
    assert "Hemmelig" not in world.get("/profile", headers=world.guest).text
    theirs = world.post("/plans", json={"seed": 1}, headers=world.guest).json()["id"]
    assert world.get(f"/plans/{theirs}", headers=world.owner).status_code == 404


def test_others_only_get_stores_that_work_without_login(world):
    profile = world.get("/profile", headers=world.guest).json()
    assert profile["stores"] == ["nemlig"]
    profile["stores"], profile["home_store"] = ["bilkatogo"], "bilkatogo"
    saved = world.put("/profile", json=profile, headers=world.guest).json()
    assert saved["stores"] == ["nemlig", "rema1000"] and saved["home_store"] == "nemlig"
    assert "bilkatogo" in world.get("/profile", headers=world.owner).json()["stores"]


def test_passkeys_and_recovery_codes_stay_in_the_household(world):
    assert [p["id"] for p in world.get("/auth/passkeys", headers=world.guest).json()] == [
        "guests12"
    ]
    assert world.delete("/auth/passkeys/owner", headers=world.guest).status_code == 404
    options = world.post("/auth/register/options", json={"name": "x"}, headers=world.guest).json()
    assert len(options["options"]["excludeCredentials"]) == 1  # not the owner's


def test_recovery_code_opens_only_its_own_household(world, monkeypatch):
    fake_register(monkeypatch)
    code = world.post("/auth/recovery-code", headers=world.guest).json()["recovery_code"]
    session = register(world, recovery=code).json()["session"]
    assert world.get("/me", headers={"Authorization": f"Bearer {session}"}).json()["main"] is False


def test_invitations_join_or_start_a_household(world, monkeypatch):
    fake_register(monkeypatch)

    def accept(headers, path="/auth/invites", **body):
        res = world.post(path, json=body, headers=headers).json()
        answer = register(world, invite=res["url"].split("=")[1]).json()
        return res["url"], answer, {"Authorization": f"Bearer {answer['session']}"}

    url, answer, phone = accept(world.owner)
    assert "/#tilmeld=" in url and answer["recovery_code"] is None
    assert world.get("/me", headers=phone).json()["store_login"] is True

    url, answer, family = accept(world.owner, "/admin/households", name="Familien Hansen")
    assert "/#ny=" in url and answer["recovery_code"]
    assert world.get("/me", headers=family).json() == {
        "main": False, "store_login": False, "sealed_login": False, "admin": False,
        "recovery": True, "ai": False, "consent": False, "passkey_id": world.get("/auth/passkeys", headers=family).json()[0]["id"], "guide": None,
    }  # fmt: skip

    _, answer, partner = accept(family)  # their partner joins them, not us
    assert answer["recovery_code"] is None
    plan = world.post("/plans", json={"seed": 1}, headers=family).json()["id"]
    assert world.get(f"/plans/{plan}", headers=partner).status_code == 200
    assert world.get("/me", headers=partner).json()["main"] is False


def test_a_passkey_cannot_be_taken_over_from_another_household(world, monkeypatch):
    class Same:
        credential_id, credential_public_key, sign_count = b"\x01" * 16, b"pk", 0

    monkeypatch.setattr("madplan.auth.webauthn.verify_registration_response", lambda **kw: Same())
    assert register(world, recovery="t").status_code == 200  # ours
    code = world.post("/auth/invites", headers=world.guest).json()["code"]
    assert register(world, invite=code).status_code == 400


def test_deleting_a_household_removes_its_data_and_access(world, tmp_path):
    world.post("/plans", json={"seed": 1}, headers=world.guest)
    folder = tmp_path / "households" / "abc123"
    assert folder.exists()
    assert world.delete("/households/me", headers=world.owner).status_code == 400
    assert world.delete("/households/me", headers=world.guest).status_code == 200
    assert not folder.exists()
    assert world.get("/profile", headers=world.guest).status_code == 401
    assert world.get("/profile", headers=world.owner).status_code == 200


def test_the_last_passkey_stays_so_setup_never_reopens(tmp_path):
    store = PasskeyAuth(tmp_path)
    store._save(AuthData(passkeys=[Passkey(id="a", public_key="x", name="a", created=_now())]))
    with pytest.raises(AuthError):
        store.delete_passkey("a", "main")
    store.new_recovery_code("main")
    data = store._load()
    data.passkeys = []
    store._save(data)
    assert not store.setup_open()


def test_data_from_before_households_belongs_to_the_owner(tmp_path):
    (tmp_path / "auth.json").write_text(
        '{"passkeys":[{"id":"a","public_key":"x","name":"a","created":"2026-12-01T00:00:00Z"}],'
        '"invites":[],"sessions":[],"recovery_hash":null}'
    )
    assert [p.id for p in PasskeyAuth(tmp_path).passkeys("main")] == ["a"]


def test_other_households_are_off_without_their_own_store_connection(tmp_path):
    settings = Settings(store_mode="url", data_dir=tmp_path, api_token="t")
    _, guest = logged_in(tmp_path, "guests12", "abc123")
    with TestClient(create_app(settings, DemoGateway())) as c:
        store, owner = logged_in(tmp_path)
        store.set_admin("pk1", True)
        owner = {"Authorization": f"Bearer {owner}"}
        assert c.get("/admin/overview", headers=owner).json()["can_invite"] is False
        res = c.post("/admin/households", json={"name": "x"}, headers=owner)
        assert res.status_code == 404
        assert c.get("/profile", headers={"Authorization": f"Bearer {guest}"}).status_code == 503


def test_every_endpoint_needs_a_login_except_the_public_ones(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), DemoGateway())
    public = {
        "/health", "/auth/status", "/auth/register/options", "/auth/register",
        "/auth/login/options", "/auth/login", "/", "/sw.js", "/manifest.webmanifest",
    }  # fmt: skip
    paths = {p: m for p, m in app.openapi()["paths"].items() if p not in public}
    assert len(paths) > 30 and "/admin/overview" in paths
    with TestClient(app) as c:
        for path, methods in paths.items():
            for method in methods:
                res = c.request(method.upper(), path.replace("{day}", "0"), json={})
                assert res.status_code == 401, (method, path)


def test_only_our_own_scripts_run_in_the_page(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path), DemoGateway())) as c:
        res = c.get("/")
        assert "script-src 'self';" in res.headers["content-security-policy"]
        assert "<script>" not in res.text
        scripts = re.findall(r'src="(/app/[\w-]+\.js)', res.text)
        assert "/app/app.js" in scripts
        assert not [f for f in scripts if "onclick" in c.get(f).text]


def test_two_phones_tick_the_same_list_and_no_other_household_sees_it(world):
    plan = world.post("/plans", json={"seed": 1}, headers=world.owner).json()["id"]
    path = f"/plans/{plan}/ticks"

    def tick(**changes):
        return world.put(path, json={"changes": changes}, headers=world.owner).json()["items"]

    assert tick(mælk=True) == ["mælk"]
    assert tick(ris=True) == ["mælk", "ris"]  # the other phone did not know about the milk
    assert tick(mælk=False, løg=False) == ["ris"]
    before = world.get(path, headers=world.owner).json()
    assert before["items"] == ["ris"]
    world.post("/groceries", json={"name": "Kaffe", "quantity": 1}, headers=world.owner)
    assert world.get(path, headers=world.owner).json()["goods"] != before["goods"]
    assert world.get(path, headers=world.guest).status_code == 404
    assert world.put(path, json={"changes": {"x": True}}, headers=world.guest).status_code == 404
    assert world.get(path).status_code == 401
    too_long = {"changes": {"x" * 301: True}}
    assert world.put(path, json=too_long, headers=world.owner).status_code == 422


def test_another_family_says_yes_before_allergies_are_stored(world):
    profile = world.get("/profile", headers=world.guest).json()
    assert world.get("/me", headers=world.guest).json()["consent"] is False
    changed = {**profile, "members": [{"name": "Ida", "allergies": ["æg"]}]}
    assert world.put("/profile", json=changed, headers=world.guest).status_code == 403
    patch = {"before": profile, "after": changed}
    assert world.patch("/profile", json=patch, headers=world.guest).status_code == 403
    assert world.post("/households/me/consent", headers=world.guest).status_code == 200
    assert world.get("/me", headers=world.guest).json()["consent"] is True
    assert world.put("/profile", json=changed, headers=world.guest).status_code == 200
    assert world.get("/me", headers=world.owner).json()["consent"] is True
