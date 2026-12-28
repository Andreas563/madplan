"""Store logins for the other households. Nothing is kept here.

Runs in the handle-mcp-guest container, on a network only the madplan API is on. The API keeps each
login encrypted with a key only the household's phones have. For one piece of work (compare prices,
fill the cart) it sends the opened login here. It then lives in memory (tmpfs) for a private
handle-mcp process, and is deleted when the work is done or after IDLE seconds.

    POST /login   {"store", "email", "password"}   -> {"login": {...}}  the session, not saved here
    POST /open    {"logins": {store: login}}       -> {"id"}
    POST /call    {"id", "tool", "arguments"}      -> the tool's answer
    POST /close   {"id"}                           -> {"logins"}  a store may have renewed them
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import store_login
from store_login import Refused

STORES = ("nemlig", "bilkatogo")  # REMA 1000 refuses logins from apps
MEMORY = os.environ.get("GUEST_LOGIN_DIR", "/run/logins")
COMMAND = os.environ.get(
    "HANDLE_COMMAND", "uvx --from handle-mcp@latest python /opt/handle_madplan.py"
).split()
IDLE, CALL_TIMEOUT, MAX_OPEN = 300, 120, 10


def _files(folder: Path) -> dict:
    found = {}
    for store in STORES:
        try:
            found[store] = json.loads((folder / f"{store}.json").read_text("utf-8"))
        except (OSError, ValueError):
            continue
    return found


class Work:
    """One handle-mcp process with one household's logins. Speaks MCP over stdin and stdout."""

    def __init__(self, logins: dict) -> None:
        self.folder = Path(tempfile.mkdtemp(dir=MEMORY))  # only we can read it
        self.lock = threading.Lock()
        self.used = time.monotonic()
        self._n = 0
        self.process: subprocess.Popen | None = None
        try:
            for store, login in logins.items():
                if store not in STORES or not isinstance(login, dict):
                    raise Refused(422, "Ukendt butik.")
                path = self.folder / f"{store}.json"
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(login, f)
            env = {
                **os.environ,
                "HANDLE_CONFIG_DIR": str(self.folder),
                "HANDLE_STORES": "nemlig,bilkatogo,rema1000",
            }
            self.process = subprocess.Popen(
                COMMAND, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            )  # fmt: skip
            self._ask("initialize", {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "madplan", "version": "1"},
            })  # fmt: skip
            self._send({"method": "notifications/initialized"})
        except BaseException:
            self.close()
            raise

    def _send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.process.stdin.flush()

    def _ask(self, method: str, params: dict) -> dict:
        self._n += 1
        stop = threading.Timer(CALL_TIMEOUT, self.process.kill)
        stop.start()
        try:
            self._send({"id": self._n, "method": method, "params": params})
            for line in self.process.stdout:
                answer = json.loads(line)
                if answer.get("id") == self._n and "method" not in answer:
                    if "error" in answer:
                        raise Refused(502, "Butiksdelen svarede med en fejl.")
                    return answer["result"]
        except (OSError, ValueError):
            pass
        finally:
            stop.cancel()
        raise Refused(502, "Butikken svarer ikke lige nu. Prøv om lidt.")

    def call(self, tool: str, arguments: dict) -> dict:
        with self.lock:
            self.used = time.monotonic()
            result = self._ask("tools/call", {"name": tool, "arguments": arguments})
            self.used = time.monotonic()
            return result

    def close(self) -> dict:
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
        logins = _files(self.folder)
        shutil.rmtree(self.folder, ignore_errors=True)
        return logins


_open: dict[str, Work] = {}
_guard = threading.Lock()


def sweep() -> None:
    """Close what the API forgot, e.g. because it was restarted."""
    now = time.monotonic()
    with _guard:
        old = [i for i, w in _open.items() if now - w.used > IDLE and not w.lock.locked()]
        works = [_open.pop(i) for i in old]
    for work in works:
        work.close()


def open_work(logins: dict) -> dict:
    sweep()
    if len(_open) >= MAX_OPEN:
        raise Refused(503, "Der er travlt lige nu. Prøv igen om lidt.")
    work = Work(logins)
    wid = secrets.token_urlsafe(24)
    with _guard:
        _open[wid] = work
    return {"id": wid}


def call(wid: str, tool: str, arguments: dict) -> dict:
    work = _open.get(wid)
    if work is None:
        raise Refused(410, "Forbindelsen til butikken er lukket. Prøv igen.")
    return work.call(tool, arguments)


def close_work(wid: str) -> dict:
    with _guard:
        work = _open.pop(wid, None)
    if work is None:
        return {"logins": {}}
    with work.lock:
        return {"logins": work.close()}


def login(store: str, email: str, password: str) -> dict:
    if store not in STORES:
        raise Refused(422, "Den butik kan ikke bruges med login her.")
    folder = Path(tempfile.mkdtemp(dir=MEMORY))
    try:
        store_login.run_login(store, email, password, folder, f"{store}:{email.lower()}")
        saved = _files(folder).get(store)
        if not saved:
            raise Refused(502, "Butikken gav intet login tilbage. Prøv igen om lidt.")
        return {"login": saved}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:  # no request log
        pass

    def do_POST(self) -> None:
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > 200_000:
                raise Refused(413, "For meget data.")
            body = json.loads(self.rfile.read(size))
            if self.path == "/login":
                fields = (str(body.get(k) or "") for k in ("store", "email", "password"))
                status, data = 200, login(*fields)
            elif self.path == "/open":
                status, data = 200, open_work(dict(body["logins"]))
            elif self.path == "/call":
                arguments = dict(body.get("arguments") or {})
                status, data = 200, call(str(body["id"]), str(body["tool"]), arguments)
            elif self.path == "/close":
                status, data = 200, close_work(str(body["id"]))
            else:
                status, data = 404, {"detail": "Findes ikke."}
        except Refused as exc:
            status, data = exc.status, {"detail": str(exc)}
        except Exception as exc:  # noqa: BLE001  never a traceback: it could show the input
            print(f"guest_stores: {type(exc).__name__}", flush=True)
            status, data = 500, {"detail": "Noget gik galt. Prøv igen om lidt."}
        answer = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)


def serve(port: int = 8091) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


def _sweeper() -> None:
    while True:
        time.sleep(60)
        sweep()


if __name__ == "__main__":
    threading.Thread(target=_sweeper, daemon=True).start()
    serve().serve_forever()
