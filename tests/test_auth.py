from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.auth import Passkey, PasskeyAuth, _now, relying_party
from madplan.config import Settings
from madplan.demo import DemoGateway


def logged_in(tmp_path, pid="pk1", household="main"):
    """A phone with a passkey, and its session."""
    store = PasskeyAuth(tmp_path)
    data = store._load()
    data.passkeys.append(
        Passkey(id=pid, public_key="x", name=pid, created=_now(), household=household)
    )
    token = store._new_session(data, pid)
    store._save(data)
    return store, token


def make(tmp_path, **kw):
    settings = Settings(data_dir=tmp_path, api_token="hemmelig", **kw)
    return TestClient(create_app(settings, DemoGateway()))


def test_status_is_public(tmp_path):
    with make(tmp_path) as c:
        assert c.get("/auth/status").json() == {"passkeys": False, "setup": True}


def test_register_needs_login_or_invite(tmp_path):
    with make(tmp_path, public_url="https://madplan.example.dk") as c:
        assert c.post("/auth/register/options", json={"name": "x"}).status_code == 401
        bad = c.post("/auth/register/options", json={"name": "x", "invite": "forkert"})
        assert bad.status_code == 400

        auth = {"Authorization": "Bearer hemmelig"}
        ok = c.post("/auth/register/options", json={"name": "iPhone"}, headers=auth).json()
        assert ok["options"]["rp"]["id"] == "madplan.example.dk"
        assert ok["options"]["authenticatorSelection"]["residentKey"] == "required"

        invite = c.post("/auth/invites", headers=auth).json()
        assert invite["url"].startswith("https://madplan.example.dk/#tilmeld=")
        opts = c.post("/auth/register/options", json={"name": "x", "invite": invite["code"]})
        assert opts.status_code == 200


def test_rp_from_proxy_headers(tmp_path):
    with make(tmp_path) as c:
        headers = {"Host": "madplan.wbrun.dk", "X-Forwarded-Proto": "https"}
        opts = c.post("/auth/login/options", headers=headers).json()
        assert opts["options"]["rpId"] == "madplan.wbrun.dk"


def test_bad_login_is_refused(tmp_path):
    with make(tmp_path) as c:
        opts = c.post("/auth/login/options").json()
        res = c.post(
            "/auth/login", json={"challenge_id": opts["challenge_id"], "credential": {"id": "x"}}
        )
        assert res.status_code == 400
        # The challenge is used up.
        again = c.post(
            "/auth/login", json={"challenge_id": opts["challenge_id"], "credential": {"id": "x"}}
        )
        assert "udløbet" in again.json()["detail"]


def test_sessions_open_the_api_and_end_with_the_passkey(tmp_path):
    store, token = logged_in(tmp_path)
    logged_in(tmp_path, "pk2")
    with make(tmp_path) as c:
        assert c.get("/profile", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert c.get("/profile", headers={"Authorization": "Bearer s_forkert"}).status_code == 401
        assert (
            "hash" not in (tmp_path / "auth.json").read_text()
            or token not in (tmp_path / "auth.json").read_text()
        )
    store.delete_passkey("pk1", "main")
    assert not store.check_session(token)


def test_logout_ends_session(tmp_path):
    _, token = logged_in(tmp_path)
    logged_in(tmp_path, "pk2")
    with make(tmp_path) as c:
        h = {"Authorization": f"Bearer {token}"}
        assert c.post("/auth/logout", headers=h).status_code == 200
        assert c.get("/profile", headers=h).status_code == 401


def test_relying_party():
    assert relying_party("https://a.dk:8443/x") == ("a.dk", "https://a.dk:8443")


class FakeVerified:
    def __init__(self, n):
        self.credential_id = bytes([n]) * 16
        self.credential_public_key = b"pk"
        self.sign_count = 0


def fake_register(monkeypatch):
    counter = iter(range(1, 100))
    monkeypatch.setattr(
        "madplan.auth.webauthn.verify_registration_response",
        lambda **kw: FakeVerified(next(counter)),
    )


def register(c, **body):
    opts = c.post("/auth/register/options", json={"name": "Telefon", **body})
    if opts.status_code != 200:
        return opts
    cid = opts.json()["challenge_id"]
    return c.post(
        "/auth/register",
        json={"challenge_id": cid, "credential": {}, "name": "Telefon", **body},
    )


def test_first_visitor_sets_up_then_setup_closes(tmp_path, monkeypatch):
    fake_register(monkeypatch)
    with make(tmp_path / "new") as c:  # a folder that does not exist yet
        first = register(c, setup=True)
        assert first.status_code == 200
        answer = first.json()
        assert answer["session"].startswith("s_")
        assert len(answer["recovery_code"]) == 29  # 5 groups of 5 with dashes
        assert c.get("/auth/status").json() == {"passkeys": True, "setup": False}
        # Nobody else can set up now.
        assert register(c, setup=True).status_code == 409
        # The data needs a login now.
        assert c.get("/profile").status_code == 401
        h = {"Authorization": f"Bearer {answer['session']}"}
        assert c.get("/profile", headers=h).status_code == 200


def test_recovery_code_works_once_and_is_replaced(tmp_path, monkeypatch):
    fake_register(monkeypatch)
    with make(tmp_path) as c:
        code = register(c, setup=True).json()["recovery_code"]
        assert register(c, recovery="FORKERT-KODE").status_code == 400
        again = register(c, recovery=code.lower().replace("-", " "))  # forgiving typing
        assert again.status_code == 200
        new_code = again.json()["recovery_code"]
        assert new_code and new_code != code
        assert register(c, recovery=code).status_code == 400  # used up
        # The server token also works as a recovery code.
        assert register(c, recovery="hemmelig").status_code == 200


def test_too_many_wrong_recovery_codes(tmp_path, monkeypatch):
    fake_register(monkeypatch)
    with make(tmp_path) as c:
        register(c, setup=True)
        for _ in range(10):
            assert register(c, recovery="nej").status_code == 400
        assert register(c, recovery="nej").status_code == 429


def test_new_recovery_code_needs_login(tmp_path, monkeypatch):
    fake_register(monkeypatch)
    with make(tmp_path) as c:
        session = register(c, setup=True).json()["session"]
        assert c.post("/auth/recovery-code").status_code == 401
        h = {"Authorization": f"Bearer {session}"}
        code = c.post("/auth/recovery-code", headers=h).json()["recovery_code"]
        assert register(c, recovery=code).status_code == 200


def test_wrong_codes_only_lock_out_the_one_who_guesses(tmp_path, monkeypatch):
    fake_register(monkeypatch)
    with make(tmp_path) as c:
        code = register(c, setup=True).json()["recovery_code"]
        c.headers["X-Forwarded-For"] = "203.0.113.9"
        for _ in range(10):
            assert register(c, recovery="nøgle æøå").status_code == 400
        assert register(c, recovery=code).status_code == 429
        c.headers["X-Forwarded-For"] = "203.0.113.9, 198.51.100.7"  # the proxy adds the last one
        assert register(c, recovery=code).status_code == 200


def test_odd_letters_in_a_token_are_just_wrong(tmp_path):
    with make(tmp_path) as c:
        header = {"Authorization": "Bearer hemmelig\u00e6".encode("latin-1")}
        assert c.get("/profile", headers=header).status_code == 401


def test_every_answer_is_guarded(tmp_path):
    with make(tmp_path, public_url="https://madplan.example.dk") as c:
        for path in ("/", "/profile", "/auth/status", "/app/app.js", "/findes-ikke"):
            h = c.get(path).headers
            assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"], path
            assert h["strict-transport-security"] and "camera=()" in h["permissions-policy"]
        token = {"Authorization": "Bearer hemmelig"}
        assert c.get("/profile", headers=token).headers["cache-control"] == "no-store"
        for path in ("/docs", "/redoc", "/openapi.json"):  # a map for a burglar
            assert c.get(path).status_code == 404


def test_nobody_can_send_a_mountain(tmp_path):
    with make(tmp_path) as c:
        big = b'{"challenge_id": "' + b"x" * 1_100_000
        assert c.post("/auth/login", content=big).status_code == 413
        parts = (big[n : n + 50_000] for n in range(0, len(big), 50_000))
        assert c.post("/auth/login", content=parts).status_code == 413  # without a length


def test_a_visitor_cannot_choose_the_address(tmp_path):
    with make(tmp_path) as c:
        headers = {"Host": "madplan.wbrun.dk", "X-Forwarded-Host": "ond.example"}
        opts = c.post("/auth/login/options", headers=headers).json()
        assert opts["options"]["rpId"] == "madplan.wbrun.dk"
