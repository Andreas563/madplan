"""The containers see the store sessions and the household's data, so all they run is locked."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONTAINER = [
    "docker-compose.yml",
    "deploy/handle-mcp.Dockerfile",
    "deploy/guest_stores.py",
    "deploy/store_login.py",
    "server/madplan-login",
    "server/madplan-kode",
]


def read(name: str) -> str:
    return (ROOT / name).read_text()


def test_handle_mcp_has_the_same_version_everywhere():
    locked = re.findall(r"^handle-mcp==([\d.]+)", read("deploy/handle-mcp.lock"), re.MULTILINE)
    assert len(locked) == 1
    for name in ["src/madplan/config.py", "src/madplan/stores.py", "skills/madplan/README.md"]:
        assert set(re.findall(r"handle-mcp@([\w.]+)", read(name))) == set(locked), name


def test_every_locked_package_has_a_hash():
    for name in ["deploy/handle-mcp.lock", "deploy/mcp-proxy.lock", "deploy/build.lock"]:
        text = read(name).replace("\\\n", " ")
        lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
        assert lines and all("==" in ln and "--hash=sha256:" in ln for ln in lines), name


def test_the_store_containers_fetch_nothing_while_running():
    for name in CONTAINER:
        assert not re.search(r"\buvx\b(?! /usr)|handle-mcp@", read(name)), name
    dockerfile = read("deploy/handle-mcp.Dockerfile")
    assert dockerfile.count("--require-hashes") == 2
    images = re.findall(r"^(?:FROM|COPY --from=)\s*(\S+)", dockerfile, re.MULTILINE)
    assert len(images) == 2 and all("@sha256:" in i for i in images)


def test_the_app_is_built_on_the_same_locked_images():
    def images(name):
        return re.findall(r"^(?:FROM|COPY --from=)\s*(\S+)", read(name), re.MULTILINE)

    locked = images("deploy/handle-mcp.Dockerfile")
    assert [i for i in images("Dockerfile") if i not in ("base", "test")] == locked
    for line in read("Dockerfile").splitlines():
        assert "uv sync" not in line or "--frozen --no-build-isolation" in line, line


def test_a_release_rebuilds_the_stores_when_any_of_their_files_change():
    """server/udgiv leaves the store containers alone otherwise, so its list must be complete."""
    root = Path(__file__).parent.parent
    dockerfile = (root / "deploy/handle-mcp.Dockerfile").read_text()
    copied = [
        word
        for line in re.findall(r"^COPY (deploy/.*)$", dockerfile, re.MULTILINE)
        for word in line.split()
        if word.startswith("deploy/")
    ]
    script = (root / "server/udgiv").read_text()
    assert copied
    assert [name for name in copied if name not in script] == []
