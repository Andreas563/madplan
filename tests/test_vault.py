"""The other households' own store logins, locked with a key only their phones have."""

import os
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from webauthn.helpers import bytes_to_base64url

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.vault import Locked, Vault

from .test_auth import logged_in

ROOT = Path(__file__).parent.parent
SECRET = "hemmeligt-kodeord-123"
KEY, OTHER = (bytes_to_base64url(bytes([n]) * 32) for n in (1, 2))


@pytest.fixture
def world(tmp_path, monkeypatch):
    memory, data = tmp_path / "memory", tmp_path / "data"
    memory.mkdir()
    data.mkdir()
    fake = f"{sys.executable} {ROOT / 'tests' / 'fake_handle_mcp.py'}"
    monkeypatch.setenv("HANDLE_LOGIN_COMMAND", fake)
    monkeypatch.setenv("HANDLE_COMMAND", fake)
    monkeypatch.setenv("GUEST_LOGIN_DIR", str(memory))
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    for name in ("store_login", "guest_stores"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import guest_stores

    server = guest_stores.serve(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    phones = {}
    for pid, home in (("owner", "main"), ("guests12", "abc123"), ("others12", "def456")):
        phones[pid] = {"Authorization": f"Bearer {logged_in(data, pid, home)[1]}"}
    settings = Settings(
        data_dir=data, api_token="t", guest_store_url=f"http://127.0.0.1:{server.server_port}"
    )
    with TestClient(create_app(settings, DemoGateway(), DemoGateway())) as c:
        c.guest, c.other, c.owner = phones["guests12"], phones["others12"], phones["owner"]
        c.data, c.memory, c.service = data, memory, guest_stores
        yield c
    server.shutdown()


def login(c, phone, key=KEY, store="nemlig", password=SECRET):
    headers = {**phone, **({"X-Store-Key": key} if key else {})}
    body = {"email": "gaest@b.dk", "password": password}
    return c.post(f"/store-logins/{store}", json=body, headers=headers)


def on_disk(c):
    return b"".join(p.read_bytes() for p in [*c.data.rglob("*"), *c.memory.rglob("*")]
                    if p.is_file())  # fmt: skip


def test_nothing_readable_is_saved(world):
    answer = login(world, world.guest)
    assert answer.status_code == 200 and SECRET not in answer.text
    saved = on_disk(world)
    for secret in (SECRET, "SESSION-0", "gaest@b.dk", KEY):
        assert secret.encode() not in saved
    assert list(world.memory.iterdir()) == []
    status = world.get("/store-logins", headers=world.guest).json()
    assert status["nemlig"] == {"logged_in": True, "email": None}


def test_fills_the_cart_with_the_key_and_forgets_it_again(world):
    login(world, world.guest)
    plan = world.post("/plans", json={"seed": 1}, headers=world.guest).json()["id"]
    unlocked = {**world.guest, "X-Store-Key": KEY}
    for path, body in (("compare", None), ("checkout", {"store": "nemlig", "confirm": True})):
        url = f"/plans/{plan}/{path}"
        assert world.post(url, json=body, headers=world.guest).status_code == 423
        wrong = {**world.guest, "X-Store-Key": OTHER}
        assert world.post(url, json=body, headers=wrong).status_code == 423
        res = world.post(url, json=body, headers=unlocked)
        assert res.status_code == 200, res.text
    assert res.json()["added"]
    assert world.service._open == {} and list(world.memory.iterdir()) == []
    # The store renewed the session: saved again, still locked.
    vault = Vault(world.data / "households" / "abc123", "abc123")
    opened = vault.open_all(b"\x01" * 32)
    assert opened["nemlig"]["session"]["token"] == "SESSION-1"
    assert b"SESSION-1" not in on_disk(world)


def test_a_locked_login_does_not_open_for_another_household_or_store(world):
    login(world, world.guest)
    ours = Vault(world.data / "households" / "abc123", "abc123")
    moved = Vault(ours.path.parent, "def456")
    with pytest.raises(Locked):
        moved.open_all(b"\x01" * 32)
    data = ours.load()
    data.logins["bilkatogo"] = data.logins.pop("nemlig")
    ours._save(data)
    with pytest.raises(Locked):
        ours.open_all(b"\x01" * 32)


def test_households_do_not_see_each_others_logins(world):
    login(world, world.guest)
    world.put("/vault/key", json={"passkey_id": "guests12", "locked_key": "x"}, headers=world.guest)
    for phone in (world.other, world.owner):
        assert world.get("/vault", headers=phone).json() == {"keys": {}, "stores": []}
        body = {"passkey_id": "guests12", "locked_key": "y"}
        assert world.put("/vault/key", json=body, headers=phone).status_code == 404
    assert world.get("/vault", headers=world.guest).json()["keys"] == {"guests12": "x"}


def test_login_needs_the_same_key_as_the_others(world):
    assert login(world, world.guest, key=None).status_code == 423
    assert login(world, world.guest, key="kort").status_code == 423
    assert login(world, world.guest).status_code == 200
    assert login(world, world.guest, key=OTHER, store="bilkatogo").status_code == 423
    assert login(world, world.guest, store="rema1000").status_code == 422


def test_wrong_passwords_are_counted_per_account(world):
    for _ in range(5):
        assert login(world, world.guest, password="forkert").status_code == 400
    assert login(world, world.guest).status_code == 429
    assert login(world, world.guest, store="bilkatogo").status_code == 200


def test_logout_and_start_over_delete_the_login(world):
    login(world, world.guest)
    assert "bilkatogo" not in world.get("/profile", headers=world.guest).json()["stores"]
    assert world.delete("/store-logins/nemlig", headers=world.guest).status_code == 200
    assert world.get("/vault", headers=world.guest).json()["stores"] == []
    login(world, world.guest)
    world.delete("/vault", headers=world.guest)
    assert login(world, world.guest, key=OTHER).status_code == 200  # a new key now


def test_a_deleted_login_does_not_come_back_after_the_work(tmp_path):
    vault, key = Vault(tmp_path, "abc123"), os.urandom(32)
    vault.seal(key, "nemlig", {"session": "1"})
    before = vault.open_all(key)
    vault.forget("nemlig")
    vault.reseal(key, before, {"nemlig": {"session": "2"}})
    assert vault.load().logins == {}


def test_forgotten_work_is_closed(world):
    work = world.service.open_work({"nemlig": {"session": {}}})
    assert len(list(world.memory.iterdir())) == 1
    world.service._open[work["id"]].used -= 1000
    world.service.sweep()
    assert world.service._open == {} and list(world.memory.iterdir()) == []
