"""handle-mcp sees the store sessions, so its version is locked, and the same everywhere."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
FILES = [
    "docker-compose.yml",
    "deploy/handle-mcp.Dockerfile",
    "deploy/guest_stores.py",
    "deploy/store_login.py",
    "server/madplan-login",
    "src/madplan/config.py",
    "src/madplan/stores.py",
]


def test_handle_mcp_has_one_locked_version():
    found = {f: set(re.findall(r"handle-mcp@([\w.]+)", (ROOT / f).read_text())) for f in FILES}
    versions = set().union(*found.values())
    assert all(found.values()) and len(versions) == 1, found
    assert re.fullmatch(r"\d+\.\d+\.\d+", versions.pop())
