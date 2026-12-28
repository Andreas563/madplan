"""The connection to the stores, through handle-mcp.

handle-mcp (https://github.com/NJohansen/handle-mcp, MIT) is an MCP server that knows
nemlig.com, BilkaToGo and REMA 1000: offers, prices, stock, basket comparison and filling the
cart. We do not scrape the stores ourselves; we call its tools.

Three ways to reach it, chosen by settings (see ``config.py``):

* ``url``   handle-mcp runs as a hosted server behind ``mcp-proxy`` (Streamable HTTP), e.g.
            on the household's own VPS. Set ``HANDLE_MCP_URL`` (and ``HANDLE_MCP_TOKEN``).
* ``stdio`` this backend starts handle-mcp itself as a subprocess (``uvx handle-mcp@latest``).
            Simplest when everything runs on the same server.
* ``demo``  fixed sample data, no stores and no logins. For tests and for building the app.

The rest of the code only sees the ``StoreGateway`` protocol.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shlex
from contextlib import AsyncExitStack
from typing import Any, Protocol

log = logging.getLogger(__name__)


class StoreError(RuntimeError):
    """handle-mcp or a store answered with an error (message in Danish when it comes from it)."""


class StoreGateway(Protocol):
    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    async def aclose(self) -> None: ...


_LOGIN_HINT = re.compile(r"handle-mcp login (\w+)")


def for_the_app(text: str) -> str:
    """handle-mcp tells people to log in from a terminal. In the app it is a button."""
    m = _LOGIN_HINT.search(text)
    if not m:
        return text
    if m[1] == "rema1000":
        return (
            "REMA 1000 spærrer for login fra andre apps, så kurven kan ikke fyldes herfra. "
            "Priserne virker stadig, og I kan åbne hver vare fra indkøbslisten."
        )
    name = {"nemlig": "nemlig.com", "bilkatogo": "BilkaToGo"}.get(m[1], m[1])
    return f"Log ind på {name} under Indstillinger → Butikker, og prøv igen."


def _leaf(exc: BaseException) -> BaseException:
    """The real error inside nested ExceptionGroups (e.g. '401 Unauthorized')."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _result_to_dict(result: Any) -> dict[str, Any]:
    if getattr(result, "is_error", False):
        text = " ".join(getattr(c, "text", "") for c in result.content).strip()
        raise StoreError(text or "Butikken svarede med en fejl.")
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        # FastMCP wraps non-object returns as {"result": ...}; handle-mcp returns objects.
        return structured
    for block in result.content:
        text = getattr(block, "text", None)
        if text:
            value = json.loads(text)
            return value if isinstance(value, dict) else {"result": value}
    return {}


class McpStoreGateway:
    """Calls handle-mcp over MCP. Keeps one connection open and reconnects once on failure."""

    def __init__(
        self,
        *,
        url: str | None = None,
        token: str | None = None,
        command: str = "uvx handle-mcp@latest",
        env: dict[str, str] | None = None,
        timeout: float = 120.0,
    ) -> None:
        self._url = url
        self._token = token
        self._command = command
        self._env = env
        self._timeout = timeout
        self._stack: AsyncExitStack | None = None
        self._client: Any = None
        self._lock = asyncio.Lock()

    def _make_client(self) -> Any:
        from mcp import Client  # imported here so tests and demo mode need no MCP setup

        if self._url:
            auth = None
            if self._token:
                import httpx2

                token = self._token

                class _Bearer(httpx2.Auth):
                    def auth_flow(self, request):  # type: ignore[override]
                        request.headers["Authorization"] = f"Bearer {token}"
                        yield request

                auth = _Bearer()
            return Client(self._url, auth=auth, read_timeout_seconds=self._timeout)
        from mcp.client.stdio import StdioServerParameters

        parts = shlex.split(self._command)
        # Pass our whole environment on: handle-mcp reads HANDLE_* settings, HOME and proxies.
        env = {**os.environ, **(self._env or {})}
        params = StdioServerParameters(command=parts[0], args=parts[1:], env=env)
        return Client(params, read_timeout_seconds=self._timeout)

    async def _connect(self) -> Any:
        if self._client is None:
            stack = AsyncExitStack()
            self._client = await stack.enter_async_context(self._make_client())
            self._stack = stack
        return self._client

    async def _reset(self) -> None:
        stack, self._stack, self._client = self._stack, None, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception:
                log.debug("closing handle-mcp connection failed", exc_info=True)

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            for attempt in (1, 2):
                try:
                    client = await self._connect()
                    result = await client.call_tool(tool, arguments)
                    return _result_to_dict(result)
                except StoreError:
                    raise
                except Exception as exc:  # connection lost, server restarted ...
                    await self._reset()
                    if attempt == 2:
                        raise StoreError(f"Kunne ikke nå handle-mcp: {_leaf(exc)}") from exc
                    log.warning("handle-mcp call %s failed, reconnecting: %s", tool, _leaf(exc))
        raise AssertionError("unreachable")

    async def aclose(self) -> None:
        async with self._lock:
            await self._reset()


class PooledGateway:
    """A few connections to the same handle-mcp. One connection does one thing at a time, so with
    only one, a family would wait for every other family's prices. Not for carts: two calls from
    here may cross each other."""

    def __init__(self, gateways: list[StoreGateway]) -> None:
        self._all = gateways
        self._free: asyncio.LifoQueue[StoreGateway] = asyncio.LifoQueue()
        for gw in reversed(gateways):  # the first is used most, the last only when it is busy
            self._free.put_nowait(gw)

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        gw = await self._free.get()
        try:
            return await gw.call(tool, arguments)
        finally:
            self._free.put_nowait(gw)

    async def aclose(self) -> None:
        for gw in self._all:
            await gw.aclose()


# High-level helpers: one per handle-mcp tool we use. Arguments follow docs/tools.md upstream.


async def list_offers(
    gw: StoreGateway,
    stores: list[str],
    category: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    args: dict[str, Any] = {"stores": stores}
    if category:
        args["category"] = category
    if limit:
        args["limit"] = limit
    if offset:
        args["offset"] = offset
    return await gw.call("list_offers", args)


async def search_products(
    gw: StoreGateway, query: str, stores: list[str], limit: int = 10
) -> dict[str, Any]:
    return await gw.call("search_products", {"query": query, "stores": stores, "limit": limit})


async def compare_basket(gw: StoreGateway, items: list[str], stores: list[str]) -> dict[str, Any]:
    return await gw.call("compare_basket", {"items": items, "stores": stores})


async def get_cart(gw: StoreGateway, store: str) -> dict[str, Any]:
    return await gw.call("get_cart", {"store": store})


async def set_cart_quantities(
    gw: StoreGateway, store: str, items: dict[str, int]
) -> dict[str, Any]:
    return await gw.call("set_cart_quantities", {"store": store, "items": items})


# Two tools of our own, only for nemlig: see deploy/handle_madplan.py. A handle-mcp without them
# answers with an error, and then we do without.


async def cart_short(gw: StoreGateway, store: str) -> dict[str, int]:
    """{product: how many can be delivered} for what is sold out in the cart, or nearly."""
    if store != "nemlig":
        return {}
    try:
        found = (await gw.call("get_cart_short", {})).get("lines")
    except StoreError:
        return {}
    return {str(x["product_id"]): int(x.get("left") or 0) for x in found or []}


async def changing_order(gw: StoreGateway, store: str) -> bool:
    """Is a placed order open in the cart? Then its goods are there too. Only nemlig says so."""
    if store != "nemlig":
        return False
    try:
        return bool((await gw.call("get_cart_short", {})).get("order"))
    except StoreError:
        return False


async def clear_cart(gw: StoreGateway, store: str) -> bool:
    """Everything out at once. False: the store cannot, so take the products out one by one."""
    if store != "nemlig":
        return False
    try:
        done = await gw.call("clear_nemlig_cart", {})
    except StoreError:
        return False
    if done.get("order"):
        raise StoreError(
            "I er ved at ændre en bestilt ordre hos nemlig.com. Gør den færdig dér, "
            "før kurven tømmes."
        )
    return bool(done.get("cleared"))
