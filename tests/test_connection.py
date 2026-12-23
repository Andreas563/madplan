"""The connection to the stores is opened by the first request that needs it, and used by the next."""

import asyncio
import sys

import anyio
import httpx

from madplan.api import create_app
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.stores import McpStoreGateway

# The other tests use a store that keeps nothing open, so they cannot see a connection being lost.
SERVER = """
import json, pathlib, sys
with pathlib.Path(sys.argv[1]).open("a") as log:
    log.write("start\\n")
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    result = {"tools": []}
    if msg["method"] == "initialize":
        version = msg["params"]["protocolVersion"]
        info = {"name": "fake", "version": "1"}
        result = {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": info}
    elif msg["method"] == "tools/call":
        result = {"content": [{"type": "text", "text": json.dumps({"lines": [], "total": 0})}]}
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
"""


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


def three_requests(tmp_path, gateway):
    async def run():
        app = create_app(Settings(store_mode="demo", data_dir=tmp_path, api_token="t"), gateway)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://x",
            headers={"Authorization": "Bearer t"},
        ) as c:  # fmt: skip
            for _ in range(3):  # each in a task of its own, as the server does
                res = await asyncio.create_task(c.get("/carts/nemlig"))
                assert res.status_code == 200, res.text
                assert res.headers["x-robots-tag"] == "noindex, nofollow"
        await gateway.aclose()

    asyncio.run(run())


def test_the_connection_outlives_the_request_that_opened_it(tmp_path):
    three_requests(tmp_path, Connected())


def test_the_real_client_connects_once_for_many_requests(tmp_path):
    server, log = tmp_path / "server.py", tmp_path / "starts"
    server.write_text(SERVER)
    gateway = McpStoreGateway(command=f"{sys.executable} {server} {log}", timeout=20)
    three_requests(tmp_path / "data", gateway)
    assert log.read_text().splitlines() == ["start"]
