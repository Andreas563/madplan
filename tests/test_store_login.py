import importlib.util
import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway

SERVICE = Path(__file__).parent.parent / "deploy" / "store_login.py"
SECRET = "hemmeligt-kodeord-123"

# Plays `handle-mcp login <store> --from-env`: one right password, saves only a session.
FAKE = """
import json, os, pathlib, sys
store = sys.argv[2]
email = os.environ[f"HANDLE_{store.upper()}_EMAIL"]
password = os.environ[f"HANDLE_{store.upper()}_PASSWORD"]
if password != "hemmeligt-kodeord-123":
    sys.exit(f"Login blev ikke gemt: Butikken afviser login {password}.\\nUændret.")
path = pathlib.Path(os.environ["HANDLE_CONFIG_DIR"]) / f"{store}.json"
path.write_text(json.dumps({"email": email, "session": {"token": "s"}}))
"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    config = tmp_path / "logins"
    config.mkdir()
    fake = tmp_path / "fake.py"
    fake.write_text(FAKE)
    monkeypatch.setenv("HANDLE_CONFIG_DIR", str(config))
    monkeypatch.setenv("HANDLE_MCP_TOKEN", "intern")
    monkeypatch.setenv("HANDLE_LOGIN_COMMAND", f"python {fake}")
    spec = importlib.util.spec_from_file_location("store_login_service", SERVICE)
    service = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(service)
    service.restarts = []
    service.restart = lambda: service.restarts.append(1)
    server = service.serve(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    settings = Settings(
        data_dir=tmp_path / "data", api_token="t", handle_mcp_token="intern", store_login_url=url
    )
    with TestClient(
        create_app(settings, DemoGateway()), headers={"Authorization": "Bearer t"}
    ) as c:
        c.service, c.config, c.url = service, config, url
        yield c
    server.shutdown()


def login(c, store="nemlig", password=SECRET):
    return c.post(f"/store-logins/{store}", json={"email": "a@b.dk", "password": password})


@pytest.mark.parametrize("store", ["nemlig", "bilkatogo", "rema1000"])
def test_login_from_the_app_never_saves_the_password(client, tmp_path, store):
    assert client.get("/store-logins").json()[store]["logged_in"] is False
    answer = login(client, store)
    assert answer.status_code == 200 and SECRET not in answer.text
    status = client.get("/store-logins")
    assert status.json()[store]["logged_in"] is True
    assert status.json()[store]["email"] == "a@b.dk"
    saved = "".join(p.read_text() for p in tmp_path.rglob("*.json"))
    assert SECRET not in saved


def test_wrong_password_says_why_and_stops_before_the_account_locks(client):
    first = login(client, password="forkert-kode")
    assert first.status_code == 400
    assert first.json()["detail"] == "Butikken afviser login ***."
    for _ in range(4):
        login(client, password="forkert-kode")
    assert login(client).status_code == 429
    assert login(client, "bilkatogo").status_code == 200  # another store is not affected


def test_rema_bot_check_is_remembered_and_the_password_not_used_again(client, tmp_path):
    says = "REMA 1000 har sat et bot-tjek på login. handle-mcp omgår det ikke."
    (tmp_path / "fake.py").write_text(f"import sys; sys.exit('Login blev ikke gemt: {says}')")
    assert client.get("/store-logins").json()["rema1000"]["blocked"] is False
    assert login(client, "rema1000").status_code == 409
    client.service.run_login = None  # would fail if it was called
    for _ in range(6):  # never "for mange forkerte forsøg"
        answer = login(client, "rema1000")
        assert answer.status_code == 409
        assert "ikke noget galt med jeres kodeord" in answer.json()["detail"]
    assert client.get("/store-logins").json()["rema1000"]["blocked"] is True
    client.service._rema["seen"] -= client.service.REMA_REST  # a day later
    assert client.get("/store-logins").json()["rema1000"]["blocked"] is False


@pytest.mark.parametrize(
    "said, ours",
    [
        ("REMA 1000 afviser login. Tjek email og kodeord.", False),
        ("REMA 1000 login fejlede (500).", True),
        ("REMA 1000 har kø eller et bot-tjek lige nu. Prøv igen senere.", True),
    ],
)
def test_a_wrong_password_and_a_store_in_trouble_are_told_apart(client, tmp_path, said, ours):
    (tmp_path / "fake.py").write_text(f"import sys; sys.exit('Login blev ikke gemt: {said}')")
    detail = login(client, "rema1000").json()["detail"]
    assert ("ikke jeres kodeord" in detail) is ours


def test_only_the_household_can_log_in(client):
    for call in (
        client.get("/store-logins", headers={"Authorization": "Bearer nej"}),
        client.post(
            "/store-logins/nemlig",
            json={"email": "a", "password": "b"},
            headers={"Authorization": "Bearer nej"},
        ),
    ):
        assert call.status_code == 401
    import httpx

    assert httpx.get(client.url + "/logins").status_code == 401  # the service itself


def test_rema_pickup_store(client):
    rows = [
        {"id": 1, "name": "Harlev", "postal_code": "8462", "city": "Harlev J",
         "is_click_and_collect_active": True},
        {"id": 2, "name": "Uden", "postal_code": "8462", "city": "Harlev J",
         "is_click_and_collect_active": False},
    ]  # fmt: skip
    client.service._rema_rows = lambda: rows
    assert client.put("/rema-store", json={"id": 1}).status_code == 409  # not logged in yet
    login(client, "rema1000")
    assert [s["id"] for s in client.get("/rema-stores?q=8462").json()] == [1]
    assert client.put("/rema-store", json={"id": 1}).status_code == 200
    saved = json.loads((client.config / "rema1000.json").read_text())
    assert saved["session"] == {"token": "s", "store_ids": "1"}
    assert client.get("/store-logins").json()["rema1000"]["pickup_id"] == "1"


def test_no_login_in_the_app_without_the_service(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, api_token="t"), DemoGateway())
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        assert c.get("/store-logins").status_code == 404


def test_terminal_hints_become_app_hints():
    from madplan.stores import for_the_app

    hint = "Intet login til bilkatogo. Kør i en terminal: handle-mcp login bilkatogo."
    assert for_the_app(hint) == "Log ind på BilkaToGo under Indstillinger → Butikker, og prøv igen."
    assert "terminal" not in for_the_app(hint.replace("bilkatogo", "rema1000"))
    assert for_the_app("Udsolgt.") == "Udsolgt."


def test_logout_deletes_the_session_from_the_server(client):
    login(client)
    assert (client.config / "nemlig.json").exists()
    assert client.delete("/store-logins/nemlig").status_code == 200
    assert not (client.config / "nemlig.json").exists()
    assert client.get("/store-logins").json()["nemlig"]["logged_in"] is False
    assert client.delete("/store-logins/../auth").status_code in (404, 405, 422)
    assert client.delete("/store-logins/ukendt").status_code == 422
