from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.auth import PasskeyAuth, relying_party
from madplan.config import Settings
from madplan.demo import DemoGateway


def make(tmp_path, **kw):
    settings = Settings(data_dir=tmp_path, api_token="hemmelig", **kw)
    return TestClient(create_app(settings, DemoGateway()))


def test_status_is_public(tmp_path):
    with make(tmp_path) as c:
        assert c.get("/auth/status").json() == {"token_required": True, "passkeys": False}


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
    store = PasskeyAuth(tmp_path)
    data = store._load()
    token = store._new_session(data, "pk1")
    store._save(data)
    with make(tmp_path) as c:
        assert c.get("/profile", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert c.get("/profile", headers={"Authorization": "Bearer s_forkert"}).status_code == 401
        assert (
            "hash" not in (tmp_path / "auth.json").read_text()
            or token not in (tmp_path / "auth.json").read_text()
        )
    store.delete_passkey("pk1")
    assert not store.check_session(token)


def test_logout_ends_session(tmp_path):
    store = PasskeyAuth(tmp_path)
    data = store._load()
    token = store._new_session(data, "pk1")
    store._save(data)
    with make(tmp_path) as c:
        h = {"Authorization": f"Bearer {token}"}
        assert c.post("/auth/logout", headers=h).status_code == 200
        assert c.get("/profile", headers=h).status_code == 401


def test_relying_party():
    assert relying_party("https://a.dk:8443/x") == ("a.dk", "https://a.dk:8443")
