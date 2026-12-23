"""Small pictures of the products, from the stores' own picture servers.

Fetched the first time somebody looks at the product, made small, and kept. The phone gets them
from us, so no store sees who is looking.

* We fetch only the link the night's catalogue has, and only from the three stores' known picture
  servers, never through a redirect. Nobody can make the server ask another address.
* Every picture is drawn anew as a WebP of our own size, so nothing else than pixels gets through.
* A picture's address holds a signature that only a logged-in household is given. The pictures
  belong to the stores and are for the households here, not for the open internet.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from .catalogue import Catalogue
from .files import write_whole

log = logging.getLogger(__name__)

HOSTS = {
    "nemlig": "product-images.nemlig.io",
    "rema1000": "rema-product-images.digital.rema1000.dk",
    "bilkatogo": "digitalassets.sallinggroup.com",
}
SIZE = 240  # shown at 56 to 80, so it is sharp on a phone with three pixels to each
QUALITY = 80
MAX_BYTES = 3_000_000
MAX_PIXELS = 30_000_000
ROOM = 200_000_000  # bytes for all of them: about 25,000 pictures
UNUSED = 90 * 24 * 3600
AT_ONCE = 6  # fetched from the stores at the same time
REST = 600.0  # a picture that failed is left alone this long
_SALLING_SIZE = re.compile(r"\bw_\d+,h_\d+\b")


def small_link(store: str, link: str) -> str | None:
    """The address to fetch, or None when it is not one of the stores' own. Two of the servers can
    send a smaller picture themselves."""
    try:
        parts = urlsplit(link)
        port = parts.port
    except ValueError:
        return None
    if (
        parts.scheme != "https" or parts.hostname != HOSTS.get(store) or port not in (None, 443)
        or parts.username or parts.password
    ):  # fmt: skip
        return None
    if store == "nemlig":
        return f"https://{parts.hostname}{parts.path}?w={SIZE}"
    if store == "bilkatogo":
        path = _SALLING_SIZE.sub(f"w_{SIZE},h_{SIZE}", parts.path)
        return f"https://{parts.hostname}{path.replace('f_auto', 'f_webp')}"
    return f"https://{parts.hostname}{parts.path}"


def make_small(data: bytes) -> bytes:
    """A WebP on white, at most ``SIZE`` on each side. Raises on anything that is no picture."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data), formats=("WEBP", "JPEG", "PNG")) as im:
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("picture too large")
        im.draft("RGB", (SIZE * 2, SIZE * 2))
        im = ImageOps.exif_transpose(im).convert("RGBA")
        im.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
        paper = Image.new("RGB", im.size, "white")
        paper.paste(im, mask=im.getchannel("A"))
    out = io.BytesIO()
    paper.save(out, "WEBP", quality=QUALITY, method=6)
    return out.getvalue()


class Pictures:
    def __init__(
        self,
        folder: Path,
        catalogue: Catalogue,
        proxy: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._catalogue = catalogue
        self._secret = self._read_secret()
        options: dict[str, Any] = {
            "timeout": 10.0, "follow_redirects": False,
            "headers": {"Accept": "image/webp,image/*", "User-Agent": "Mozilla/5.0 (compatible)"},
        }  # fmt: skip
        if transport:
            options["transport"] = transport
        self._direct = httpx.AsyncClient(**options)
        self._danish = httpx.AsyncClient(**options, proxy=proxy) if proxy else self._direct
        self._slots = asyncio.Semaphore(AT_ONCE)
        self._running: dict[str, asyncio.Task[bytes | None]] = {}
        self._failed: dict[str, float] = {}

    def _read_secret(self) -> bytes:
        path = self._folder / "key"
        try:
            if len(key := path.read_bytes()) == 32:
                return key
        except OSError:
            pass
        key = secrets.token_bytes(32)
        write_whole(path, key)
        return key

    def _sign(self, store: str, pid: str, link: str) -> str:
        text = f"{store}\n{pid}\n{link}".encode()
        return hmac.new(self._secret, text, hashlib.sha256).hexdigest()[:32]

    def address(self, store: str, pid: str, link: str | None) -> str | None:
        """Where the app gets the picture. It changes with the picture, so it can be kept."""
        if not link or small_link(store, link) is None:
            return None
        return f"/pictures/{store}/{pid}/{self._sign(store, pid, link)}.webp"

    async def get(self, store: str, pid: str, signature: str) -> bytes | None:
        """The picture, when the signature is ours."""
        product = (await asyncio.to_thread(self._catalogue.get, store, [pid])).get(pid)
        link = product and product["image"]
        if not link or not hmac.compare_digest(
            self._sign(store, pid, link).encode(), signature.encode()
        ):
            return None
        path = self._folder / f"{hashlib.sha256(link.encode()).hexdigest()[:32]}.webp"
        if saved := await asyncio.to_thread(self._read, path):
            return saved
        if time.monotonic() < self._failed.get(link, 0):
            return None
        task = self._running.get(link)
        if task is None:
            task = asyncio.create_task(self._fetch(store, link, path))
            self._running[link] = task
            task.add_done_callback(lambda _: self._running.pop(link, None))
        return await asyncio.shield(task)

    @staticmethod
    def _read(path: Path) -> bytes | None:
        try:
            data = path.read_bytes()
            if time.time() - path.stat().st_mtime > 24 * 3600:
                os.utime(path)  # in use, so it is kept
            return data
        except OSError:
            return None

    async def _fetch(self, store: str, link: str, path: Path) -> bytes | None:
        client = self._direct if store == "nemlig" else self._danish
        try:
            async with self._slots:
                body = bytearray()
                async with client.stream("GET", str(small_link(store, link))) as resp:
                    if resp.status_code != 200:
                        raise ValueError(f"status {resp.status_code}")
                    async for part in resp.aiter_bytes():
                        body += part
                        if len(body) > MAX_BYTES:
                            raise ValueError("picture too large")
                small = await asyncio.to_thread(make_small, bytes(body))
        except Exception as exc:  # Pillow has many of its own
            log.info("%s: a picture failed: %r", store, exc)
            now = time.monotonic()
            self._failed = {k: t for k, t in self._failed.items() if t > now}
            self._failed[link] = now + REST
            return None
        try:
            await asyncio.to_thread(write_whole, path, small)
        except OSError:
            log.warning("a picture could not be saved", exc_info=True)
        return small

    def tidy(self, room: int = ROOM) -> int:
        """Remove those nobody has looked at for long, and the oldest when there are too many."""
        files = []
        for path in self._folder.glob("*.webp"):
            stat = path.stat()
            files.append((stat.st_mtime, stat.st_size, path))
        total, freed = sum(f[1] for f in files), 0
        for used, size, path in sorted(files):
            if total - freed <= room and time.time() - used < UNUSED:
                break
            path.unlink(missing_ok=True)
            freed += size
        return freed

    async def aclose(self) -> None:
        for task in list(self._running.values()):
            task.cancel()
        await self._direct.aclose()
        if self._danish is not self._direct:
            await self._danish.aclose()
