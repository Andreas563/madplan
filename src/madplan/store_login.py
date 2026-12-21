"""Store logins from the app. The work is done by deploy/store_login.py, next to handle-mcp.

The password passes through and is never saved or logged here either.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx


class LoginRefused(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status = status


class StoreLogin:
    def __init__(
        self, url: str, token: str | None, mcp_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:  # fmt: skip
        self._url = url.rstrip("/")
        self._mcp_url = mcp_url
        # trust_env off: the service is a neighbour, never behind a proxy.
        self._client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {token or ''}"}, timeout=100, trust_env=False,
            transport=transport,
        )  # fmt: skip

    async def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = await self._client.request(method, self._url + path, **kwargs)
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            raise LoginRefused(502, "Butiksdelen svarer ikke lige nu. Prøv om lidt.") from None
        if resp.status_code != 200:
            status = resp.status_code if resp.status_code != 401 else 502  # 401 logs the app out
            raise LoginRefused(status, data.get("detail") or "Noget gik galt.")
        if isinstance(data, dict) and data.pop("restart", False):
            await self._wait_until_back()
        return data

    async def _wait_until_back(self) -> None:
        """A changed login restarts handle-mcp. Wait, so the next price call works."""
        if not self._mcp_url:
            return
        await asyncio.sleep(3)
        parts = urlsplit(self._mcp_url)
        status = urlunsplit((parts.scheme, parts.netloc, "/status", "", ""))
        for _ in range(45):
            try:
                await self._client.get(status, timeout=3)
                return
            except httpx.HTTPError:
                await asyncio.sleep(1)

    async def logins(self) -> dict[str, Any]:
        return await self._call("GET", "/logins")

    async def login(self, store: str, email: str, password: str) -> Any:
        body = {"store": store, "email": email, "password": password}
        return await self._call("POST", "/login", json=body)

    async def logout(self, store: str) -> Any:
        return await self._call("POST", "/logout", json={"store": store})

    async def rema_stores(self, query: str) -> Any:
        return await self._call("GET", "/rema-stores", params={"q": query})

    async def choose_rema(self, store_id: int) -> Any:
        return await self._call("POST", "/rema-store", json={"id": store_id})

    async def aclose(self) -> None:
        await self._client.aclose()
