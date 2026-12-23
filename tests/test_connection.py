"""The connection to the stores is opened by the first request that needs it, and used by the next."""

import asyncio

import anyio
import httpx

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway


class Connected(DemoGateway):
    """Opens a task group in the first call and keeps it, as the MCP client does."""

    def __init__(self):
        super().__init__()
        self.group = None

    async def call(self, tool, arguments):
        if self.group is None:
            self.group = await anyio.create_task_group().__aenter__()
        assert not self.group.cancel_scope.cancel_called
        return await super().call(tool, arguments)


def test_the_connection_outlives_the_request_that_opened_it(tmp_path):
    async def run():
        app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), Connected())
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://x",
            headers={"Authorization": "Bearer t"},
        ) as c:  # fmt: skip
            for _ in range(3):  # each in a task of its own, as the server does
                res = await asyncio.create_task(c.get("/carts/nemlig"))
                assert res.status_code == 200
                assert res.headers["x-robots-tag"] == "noindex, nofollow"

    asyncio.run(run())
