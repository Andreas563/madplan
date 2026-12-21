"""Store logins for the other households, locked with a key the server does not keep.

The household's phones share a random key. Each phone keeps it only as a copy that its own passkey
can open (WebAuthn PRF), and the server stores those locked copies. So neither a stolen disk or
backup, nor someone who reads the server's files, can open a login.

The phone sends the key along when it asks for something that needs the store: compare prices or
fill the cart. The login is then opened in memory for that work and locked again (see
deploy/guest_stores.py). The honest limit: whoever can change the program on the server could catch
the key, or the password, while it is in use.
"""

from __future__ import annotations

import binascii
import json
import os
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, Field
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

from . import stores as st
from .store_login import LoginRefused

SEALED_STORES = ("nemlig", "bilkatogo")  # REMA 1000 refuses logins from apps


class VaultData(BaseModel):
    keys: dict[str, str] = Field(
        default_factory=dict, description="{passkey-id: nøglen, låst med den passkey}"
    )
    logins: dict[str, str] = Field(default_factory=dict, description="{butik: krypteret login}")


class Locked(Exception):
    """No key, or not the household's key."""


def parse_key(text: str | None) -> bytes:
    try:
        key = base64url_to_bytes(text or "")
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise Locked("Lås op med din passkey først.")
    return key


class Vault:
    """One household's ``vault.json``. Only locked values are ever written."""

    def __init__(self, root: Path, household: str) -> None:
        self.path = root / "vault.json"
        self.household = household

    def load(self) -> VaultData:
        if not self.path.exists():
            return VaultData()
        return VaultData.model_validate_json(self.path.read_text("utf-8"))

    def _save(self, data: VaultData) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")  # 0600
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data.model_dump_json(indent=2))
        os.replace(tmp, self.path)

    def _bound_to(self, store: str) -> bytes:
        """A locked login only opens for the household and store it was locked for."""
        return f"madplan:{self.household}:{store}".encode()

    def _open(self, key: bytes, store: str, sealed: str) -> dict[str, Any]:
        raw = base64url_to_bytes(sealed)
        try:
            return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], self._bound_to(store)))
        except InvalidTag:
            raise Locked("Nøglen passer ikke. Lås op med din passkey igen.") from None

    def open_all(self, key: bytes) -> dict[str, dict[str, Any]]:
        return {s: self._open(key, s, v) for s, v in self.load().logins.items()}

    def seal(self, key: bytes, store: str, login: dict[str, Any]) -> None:
        nonce = os.urandom(12)
        text = json.dumps(login).encode()
        data = self.load()
        data.logins[store] = bytes_to_base64url(
            nonce + AESGCM(key).encrypt(nonce, text, self._bound_to(store))
        )
        self._save(data)

    def reseal(self, key: bytes, before: dict[str, Any], after: dict[str, Any]) -> None:
        """Save logins the store renewed, unless they were deleted or replaced meanwhile."""
        for store, login in after.items():
            if login == before.get(store):
                continue
            sealed = self.load().logins.get(store)
            try:
                same = sealed is not None and self._open(key, store, sealed) == before.get(store)
            except Locked:
                same = False
            if same:
                self.seal(key, store, login)

    def forget(self, store: str) -> None:
        data = self.load()
        if data.logins.pop(store, None) is not None:
            self._save(data)

    def add_key(self, passkey_id: str, locked_key: str) -> None:
        data = self.load()
        data.keys[passkey_id] = locked_key
        self._save(data)

    def remove_key(self, passkey_id: str) -> None:
        data = self.load()
        if data.keys.pop(passkey_id, None) is not None:
            if not data.keys:
                data.logins = {}  # nobody can open them any more
            self._save(data)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


class _WorkGateway:
    def __init__(self, service: GuestStores, wid: str) -> None:
        self._service, self._id = service, wid

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        body = {"id": self._id, "tool": tool, "arguments": arguments}
        try:
            result = await self._service.post("/call", body)
        except LoginRefused as exc:
            raise st.StoreError(str(exc)) from exc
        text = " ".join(c.get("text", "") for c in result.get("content") or []).strip()
        if result.get("isError"):
            raise st.StoreError(text or "Butikken svarede med en fejl.")
        value = result.get("structuredContent")
        if value is None:
            value = json.loads(text) if text else {}
        return value if isinstance(value, dict) else {"result": value}

    async def aclose(self) -> None:
        pass


class GuestStores:
    """The service in the handle-mcp-guest container."""

    def __init__(self, url: str) -> None:
        self._url = url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=130, trust_env=False)

    async def post(self, path: str, body: dict[str, Any]) -> Any:
        try:
            resp = await self._client.post(self._url + path, json=body)
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            raise LoginRefused(502, "Butiksdelen svarer ikke lige nu. Prøv om lidt.") from None
        if resp.status_code != 200:
            raise LoginRefused(resp.status_code, data.get("detail") or "Noget gik galt.")
        return data

    async def login(self, store: str, email: str, password: str) -> dict[str, Any]:
        body = {"store": store, "email": email, "password": password}
        return (await self.post("/login", body))["login"]

    @asynccontextmanager
    async def opened(self, vault: Vault, key: bytes) -> AsyncIterator[st.StoreGateway]:
        """A connection to the stores with the household's logins, only for this work."""
        logins = vault.open_all(key)
        wid = (await self.post("/open", {"logins": logins}))["id"]
        try:
            yield _WorkGateway(self, wid)
        finally:
            try:
                after = (await self.post("/close", {"id": wid}))["logins"]
            except LoginRefused:
                after = {}  # the service closes it by itself
            vault.reseal(key, logins, after)

    async def aclose(self) -> None:
        await self._client.aclose()
