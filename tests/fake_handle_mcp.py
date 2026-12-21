"""Plays handle-mcp for deploy/guest_stores.py: MCP over stdin/stdout, and ``login --from-env``.
The stores answer only when the config folder holds a login, and renew it at every cart change."""

import asyncio
import json
import os
import pathlib
import sys

from madplan.demo import DemoGateway

folder = pathlib.Path(os.environ["HANDLE_CONFIG_DIR"])

if sys.argv[1:2] == ["login"]:
    store = sys.argv[2]
    if os.environ[f"HANDLE_{store.upper()}_PASSWORD"] != "hemmeligt-kodeord-123":
        sys.exit("Login blev ikke gemt: Butikken afviser login.")
    email = os.environ[f"HANDLE_{store.upper()}_EMAIL"]
    text = json.dumps({"email": email, "session": {"token": "SESSION-0"}})
    (folder / f"{store}.json").write_text(text)
    sys.exit()

demo = DemoGateway()
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    result = {}
    if msg["method"] == "tools/call":
        tool, args = msg["params"]["name"], msg["params"]["arguments"]
        saved = folder / f"{args.get('store', 'nemlig')}.json"
        if not saved.exists():
            result = {"isError": True, "content": [{"type": "text", "text": "Intet login."}]}
        else:
            answer = asyncio.run(demo.call(tool, args))
            if tool == "set_cart_quantities":
                login = json.loads(saved.read_text())
                login["session"]["token"] = "SESSION-1"
                saved.write_text(json.dumps(login))
            text = json.dumps(answer, default=str)
            result = {"content": [{"type": "text", "text": text}]}
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
