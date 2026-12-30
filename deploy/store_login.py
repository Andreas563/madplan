"""Log in to the stores from the app, so nobody has to use a terminal.

Runs next to mcp-proxy in the handle-mcp container, on the internal network only, and needs the
same token. The password goes to `handle-mcp login <store> --from-env`, which checks it with the
store and saves only the session. It is never written to disk, logged or sent back.

    GET  /logins                     {"nemlig": {"logged_in": true, "email": "..."}, ...}
    POST /login                      {"store", "email", "password"}
    POST /logout                     {"store"}: delete the saved session
    GET  /rema-stores?q=8462         REMA stores with Køb & Hent
    POST /rema-store                 {"id"}
"""

from __future__ import annotations

import json
import os
import secrets
import signal
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STORES = ("nemlig", "bilkatogo", "rema1000")
CONFIG = Path(os.environ.get("HANDLE_CONFIG_DIR", "/root/.config/handle-mcp"))
TOKEN = os.environ.get("HANDLE_MCP_TOKEN", "")
COMMAND = os.environ.get("HANDLE_LOGIN_COMMAND", "/opt/handle/bin/handle-mcp").split()
REMA = "https://api.digital.rema1000.dk/api/v3/stores"
MAX_FAILED, WINDOW = 5, 900  # stop before the store locks the account

# Since December 2026 REMA's firewall wants a bot check solved in a real browser before a login. We
# never work around it. After one refusal the password is not asked for again for a day.
REMA_REST = 24 * 3600
REMA_BLOCKED = (
    "REMA 1000 spærrer for login fra andet end deres egen app og hjemmeside. "
    "Der er ikke noget galt med jeres kodeord."
)
NOT_YOU = "Fejlen er hos butikken, ikke jeres kodeord. Prøv igen om lidt."

_busy = threading.Lock()
_failed: dict[str, list[float]] = {}
_rema: dict[str, float | None] = {"seen": None}


class Refused(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status = status


def _saved(store: str) -> dict | None:
    try:
        data = json.loads((CONFIG / f"{store}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("session") else None


def rema_blocked() -> bool:
    """Did REMA's bot check stop a login within the last day? Learned from a real attempt only:
    we never call REMA by ourselves to find out."""
    seen = _rema["seen"]
    return seen is not None and time.monotonic() - seen < REMA_REST


def logins() -> dict:
    out = {}
    for store in STORES:
        saved = _saved(store)
        out[store] = {"logged_in": bool(saved), "email": (saved or {}).get("email")}
        if store == "rema1000":
            out[store]["blocked"] = rema_blocked()
            if saved:
                out[store]["pickup_id"] = saved["session"].get("store_ids") or None
    return out


def run_login(store: str, email: str, password: str, config: Path, who: str) -> None:
    """Check the login with the store and save its session in ``config``. ``who``: whose wrong
    attempts are counted together."""
    if store not in STORES:
        raise Refused(422, "Ukendt butik.")
    if not email or not password:
        raise Refused(422, "Skriv både e-mail og kodeord.")
    now = time.monotonic()
    recent = _failed[who] = [t for t in _failed.get(who, []) if now - t < WINDOW]
    if len(recent) >= MAX_FAILED:
        raise Refused(429, "For mange forkerte forsøg. Vent et kvarter, så kontoen ikke låses.")
    prefix = f"HANDLE_{store.upper()}_"
    env = {**os.environ, prefix + "EMAIL": email, prefix + "PASSWORD": password}
    env["HANDLE_CONFIG_DIR"] = str(config)
    try:
        done = subprocess.run(
            [*COMMAND, "login", store, "--from-env"], env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=90, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise Refused(504, "Butikken svarede ikke. Prøv igen om lidt.") from None
    if done.returncode != 0:
        reason = next(
            (ln.split(":", 1)[1].strip() for ln in done.stderr.splitlines()
             if ln.startswith("Login blev ikke gemt:")), "",
        )  # fmt: skip
        if reason == "nemlig.com afviste kaldet (400).":  # its answer to a wrong login
            reason = "nemlig.com afviser login. Tjek e-mail og kodeord."
        if "bot-tjek på login" in reason:  # stopped before REMA looked at the login
            _rema["seen"] = now
            raise Refused(409, REMA_BLOCKED)
        recent.append(now)  # the store may have counted it too
        reason = reason.replace(password, "***").replace("Tjek email", "Tjek e-mail")
        if reason and "afviser login" not in reason:
            reason = f"{reason} {NOT_YOU}"
        raise Refused(400, reason or "Login fejlede. Prøv igen om lidt.")
    recent.clear()


def login(store: str, email: str, password: str) -> dict:
    if store == "rema1000" and rema_blocked():
        raise Refused(409, REMA_BLOCKED)  # the password goes no further than this
    before = _saved(store) if store in STORES else None
    run_login(store, email, password, CONFIG, store)
    # The running handle-mcp keeps an old login in memory, so a changed one needs a restart.
    return {"ok": True, "restart": before is not None}


def logout(store: str) -> dict:
    if store not in STORES:
        raise Refused(422, "Ukendt butik.")
    path = CONFIG / f"{store}.json"
    had = path.exists()
    path.unlink(missing_ok=True)
    return {"ok": True, "restart": had}  # the running handle-mcp has it in memory


def _rema_rows() -> list[dict]:
    rows: list[dict] = []
    for page in range(1, 11):
        req = urllib.request.Request(
            f"{REMA}?per_page=100&page={page}",
            headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
        rows += data.get("data") or []
        last = ((data.get("meta") or {}).get("pagination") or {}).get("last_page") or 1
        if page >= last or not data.get("data"):
            break
    return rows


def rema_stores(query: str) -> list[dict]:
    q = query.strip().lower()
    if len(q) < 2:
        raise Refused(422, "Skriv et postnummer eller en by.")
    try:
        rows = _rema_rows()
    except (OSError, ValueError):
        raise Refused(502, "REMA 1000 svarer ikke lige nu. Prøv igen om lidt.") from None
    found = []
    for r in rows:
        place = f"{r.get('postal_code') or ''} {r.get('city') or ''}".strip()
        name = str(r.get("name") or "").strip()
        if (
            isinstance(r.get("id"), int)
            and r.get("is_click_and_collect_active") is True
            and q in f"{name} {place}".lower()
        ):
            found.append({"id": r["id"], "name": name, "place": place})
    return found[:20]


def choose_rema(store_id: object) -> dict:
    saved = _saved("rema1000")
    if saved is None:
        raise Refused(409, "Log ind på REMA 1000 først.")
    if not isinstance(store_id, int) or isinstance(store_id, bool) or store_id < 1:
        raise Refused(422, "Ukendt butik.")
    saved["session"]["store_ids"] = str(store_id)
    path = CONFIG / "rema1000.json"
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(saved, f)
    tmp.replace(path)
    return {"ok": True, "restart": True}


def restart() -> None:
    """Stop the container's main process: Docker starts it again, with the new login."""
    os.kill(1, signal.SIGTERM)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:  # no request log
        pass

    def _send(self, status: int, data: object) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self, work) -> None:
        given = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if not TOKEN or not secrets.compare_digest(given.encode(), TOKEN.encode()):
            return self._send(401, {"detail": "Forkert token."})
        try:
            result = work()
        except Refused as exc:
            return self._send(exc.status, {"detail": str(exc)})
        except Exception as exc:  # noqa: BLE001  never a traceback: it could show the input
            print(f"store_login: {type(exc).__name__}", flush=True)
            return self._send(500, {"detail": "Noget gik galt. Prøv igen om lidt."})
        self._send(200, result)
        if isinstance(result, dict) and result.get("restart"):
            threading.Timer(0.5, restart).start()

    def do_GET(self) -> None:
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/logins":
            self._handle(logins)
        elif url.path == "/rema-stores":
            q = urllib.parse.parse_qs(url.query).get("q", [""])[0]
            self._handle(lambda: rema_stores(q))
        else:
            self._send(404, {"detail": "Findes ikke."})

    def do_POST(self) -> None:
        def work() -> dict:
            size = int(self.headers.get("Content-Length") or 0)
            if size > 10_000:
                raise Refused(413, "For meget data.")
            body = json.loads(self.rfile.read(size))
            if not _busy.acquire(timeout=5):
                raise Refused(409, "Et andet login er i gang. Vent et øjeblik.")
            try:
                if self.path == "/login":
                    return login(*(str(body.get(k) or "") for k in ("store", "email", "password")))
                if self.path == "/logout":
                    return logout(str(body.get("store") or ""))
                if self.path == "/rema-store":
                    return choose_rema(body.get("id"))
            finally:
                _busy.release()
            raise Refused(404, "Findes ikke.")

        self._handle(work)


def serve(port: int = 8091) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


if __name__ == "__main__":
    serve().serve_forever()
