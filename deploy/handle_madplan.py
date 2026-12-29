"""handle-mcp with two tools more, for nemlig.com: what is sold out in the cart, and "Ryd kurv".

nemlig takes a sold-out product in the cart and only marks its line. handle-mcp leaves that mark
out, and it empties a cart one product at a time. Both tools use its own login and connection.
They touch only the cart: never an order, a payment or a delivery time.

Runs in the place of `handle-mcp`: uvx --from handle-mcp@1.19.0 python /opt/handle_madplan.py
If a new handle-mcp does not fit any more, it runs as it is, and the app does without the two.
"""

from __future__ import annotations

import sys

from handle_mcp import server

SOLD_OUT, DISCONTINUED, LOWERED = 1, 2, 3  # CheckoutHistoricalRecord.AvailabilityStatus


def short_lines(basket: dict) -> list[dict]:
    """The lines nemlig cannot deliver in full, and how many of each it can."""
    lines = list(basket.get("Lines") or [])
    lines += [ln for r in basket.get("Recipes") or [] for ln in r.get("RecipeLineItems") or []]
    short = []
    for ln in lines:
        record = ln.get("CheckoutHistoricalRecord") or {}
        status = record.get("AvailabilityStatus")
        if status in (SOLD_OUT, DISCONTINUED, LOWERED) and int(ln.get("Quantity") or 0) > 0:
            left = int(record.get("AdjustedToQuantity") or 0) if status == LOWERED else 0
            short.append({"product_id": str(ln["Id"]), "left": left})
    return short


def add_tools() -> None:
    from handle_mcp.app import READ, WRITE, _call, _out, _tool
    from handle_mcp.stores.nemlig import BASE, NemligStore

    async def cart_short(self: NemligStore) -> dict:
        basket = await self._basket()
        return {"lines": short_lines(basket), "order": bool(basket.get("BackedByOrderNumber"))}

    async def clear_cart(self: NemligStore) -> dict:
        basket = await self._basket()  # also stops when the login is gone
        if basket.get("BackedByOrderNumber"):  # they are changing an order that is placed
            return {"cleared": False, "order": True}
        await self._api("POST", f"{BASE}/webapi/basket/ClearBasket", content="")
        return {"cleared": True}

    NemligStore.madplan_cart_short = cart_short
    NemligStore.madplan_clear_cart = clear_cart

    @_tool(READ)
    async def get_cart_short() -> dict:
        """nemlig: the products in the cart that are sold out, and how many can be delivered.
        ``order``: an order that is placed is being changed."""
        return _out(await _call("nemlig", "madplan_cart_short"))

    @_tool(WRITE)
    async def clear_nemlig_cart() -> dict:
        """nemlig: take everything out of the cart at once. Never while an order is changed."""
        return _out(await _call("nemlig", "madplan_clear_cart"))


if __name__ == "__main__":
    try:
        add_tools()
    except Exception as exc:  # noqa: BLE001  the stores must work without them
        print(f"handle_madplan: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    server.main()
