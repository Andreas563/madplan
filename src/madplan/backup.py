"""Backups on the server of what the households have saved, and nothing that can be fetched
again from the stores (all products, pictures, offers, prices, ingredient lists).

A new one is made when something has changed. The oldest are deleted when all of them together take
more than ``MOST`` bytes or are older than ``KEEP_DAYS``, but never the newest, and only after a new one has been written and read
back. They hold allergies and logins: only the server's own user can read them.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import tarfile
import time
from datetime import datetime
from pathlib import Path

from .offers import DENMARK

log = logging.getLogger(__name__)

MOST = 1_000_000_000  # bytes, all backups together
KEEP_DAYS = 30  # so that what a household deletes is gone from the copies too
EVERY = 3600  # how often we look for changes
CHECKED = "last-ok"  # touched each time the newest backup is known to hold what is saved
_PATTERN = "madplan-*.tar.gz"


def _can_be_fetched_again(path: Path) -> bool:
    """``path``: relative to the data folder. Everything else is kept, so nothing new that a
    household saves is ever forgotten."""
    top, name = path.parts[0], path.name
    return (
        top == "pictures"
        or top.startswith("deleted-")
        or name.startswith(
            ("catalogue.sqlite", "offers", "prices", "declarations.json", "openfoodfacts.json")
        )
        or name.endswith((".tmp", ".lock"))
        # Prices looked at. Those that something was bought from are the household's.
        or (path.parent.name == "comparisons" and not name.startswith("bought-"))
    )


def _saved(data_dir: Path) -> dict[str, bytes]:
    found = {}
    for folder, _, files in os.walk(data_dir):
        for file in files:
            path = Path(folder) / file
            inside = path.relative_to(data_dir)
            if path.is_symlink() or _can_be_fetched_again(inside):
                continue
            try:
                found[inside.as_posix()] = path.read_bytes()
            except FileNotFoundError:  # replaced or deleted while we looked
                pass
    return found


def _newest_first(folder: Path) -> list[Path]:
    return sorted(folder.glob(_PATTERN), reverse=True)


def back_up(data_dir: Path, folder: Path, most: int = MOST) -> Path | None:
    """Returns the new backup, or None when nothing has changed. Raises when it could not."""
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    files = _saved(data_dir)
    if not files:
        return None
    mark = hashlib.sha256()
    for name, data in sorted(files.items()):
        mark.update(f"{name}\0{len(data)}\0".encode() + data)
    end = f"-{mark.hexdigest()[:16]}.tar.gz"
    new = None
    old = _newest_first(folder)
    if not (old and old[0].name.endswith(end)):
        new = folder / f"madplan-{datetime.now(DENMARK):%Y%m%d-%H%M%S}{end}"
        part = folder / "writing.tmp"
        try:
            part.unlink(missing_ok=True)
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as out:
                with tarfile.open(fileobj=out, mode="w:gz") as tar:
                    for name, data in sorted(files.items()):
                        info = tarfile.TarInfo(name)
                        info.size, info.mode, info.mtime = len(data), 0o600, int(time.time())
                        tar.addfile(info, io.BytesIO(data))
                out.flush()
                os.fsync(out.fileno())
            with tarfile.open(part) as tar:  # read it all back before it counts
                read = {m.name: tar.extractfile(m).read() for m in tar}
            if read != files:
                raise OSError("the backup did not read back the same")
            part.rename(new)
        finally:
            part.unlink(missing_ok=True)
    (folder / CHECKED).touch()
    _prune(folder, most)
    return new


def _prune(folder: Path, most: int) -> None:
    total, oldest = 0, time.time() - KEEP_DAYS * 24 * 3600
    for n, path in enumerate(_newest_first(folder)):
        total += path.stat().st_size
        if n and (total > most or path.stat().st_mtime < oldest):
            path.unlink(missing_ok=True)


async def back_up_forever(data_dir: Path, folder: Path) -> None:
    """Now and every hour. Never stops the app: a failure is told by ``push.alarm``."""
    while True:
        try:
            if new := await asyncio.to_thread(back_up, data_dir, folder):
                log.info("backup: %d kB", new.stat().st_size // 1000)
        except Exception:
            log.warning("the backup failed", exc_info=True)
        await asyncio.sleep(EVERY)
