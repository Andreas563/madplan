"""The server's own backups, and the alarm when the night's work or a backup fails."""

import asyncio
import os
import tarfile
import time
from datetime import datetime

from madplan import backup, push
from madplan import catalogue as cat
from madplan.backup import back_up
from madplan.declarations import Declarations
from madplan.offers import DENMARK
from madplan.storage import Storage


def files(tmp_path, *names):
    for name in names:
        path = tmp_path / "data" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    return tmp_path / "data", tmp_path / "backup"


def test_only_what_the_households_saved(tmp_path):
    keep = ["profile.json", "auth.json", "plans/a.json", "comparisons/bought-a.json.gz",
            "households/x/vault.json"]  # fmt: skip
    data, folder = files(
        tmp_path, *keep, "catalogue.sqlite", "catalogue.sqlite-wal", "pictures/nemlig/1.webp",
        "offers.json.gz", "prices.json.gz", "declarations.json", "comparisons/a.json.gz",
        "deleted-1/profile.json", "auth.lock",
    )  # fmt: skip
    new = backup.back_up(data, folder)
    with tarfile.open(new) as tar:
        assert sorted(tar.getnames()) == sorted(keep)
    assert new.stat().st_mode & 0o777 == 0o600
    assert backup.back_up(data, folder) is None  # nothing changed


def test_the_oldest_go_but_never_the_newest(tmp_path):
    data, folder = files(tmp_path, "profile.json")
    folder.mkdir()
    old = folder / "madplan-20200101-000000-old.tar.gz"
    old.write_bytes(b"x" * 1000)
    new = backup.back_up(data, folder, most=10)
    assert list(folder.glob("madplan-*")) == [new]


def test_a_changed_product_is_not_cleared_by_its_old_list(tmp_path):
    goods = cat.Catalogue(tmp_path / "c.sqlite")
    goods.replace("nemlig", [cat.Product("nemlig", "1", "Sovs", "10.00")])
    goods.put_lists("nemlig", {"1": ("vand, salt", False)})
    with goods._open() as db:
        db.execute("UPDATE lists SET read=read-60")
    goods.replace("nemlig", [cat.Product("nemlig", "1", "Sovs", "12.00")])  # only the price
    assert "declaration" in goods.get("nemlig", ["1"])["1"]
    cache = Declarations(tmp_path / "d.json", night=goods)
    cache._from_the_night("nemlig:1", goods.lists("nemlig", ["1"])["1"])
    assert cache._known("nemlig", "1")
    goods.replace("nemlig", [cat.Product("nemlig", "1", "Sovs ny opskrift", "12.00")])
    assert "declaration" not in goods.get("nemlig", ["1"])["1"]
    cache._from_the_night("nemlig:1", goods.lists("nemlig", ["1"])["1"])
    assert cache._known("nemlig", "1") is None


class Sent:
    def __init__(self):
        self.texts = []

    async def send(self, phone, text):
        self.texts.append(text)
        return True


def test_the_administrator_is_told_once_a_day(tmp_path, monkeypatch):
    homes = [(Storage(tmp_path / "a"), set(), True), (Storage(tmp_path / "b"), set(), False)]
    monkeypatch.setattr(
        push.PhoneBook,
        "load",
        lambda self: [
            push.SavedPhone.model_construct(passkey_id=i) for i in ("adminA", "partnerA")
        ],
    )
    sender, told = Sent(), tmp_path / "told"

    def ring(hour):
        now = datetime(2026, 12, 28, hour, tzinfo=DENMARK)
        asyncio.run(
            push.alarm(sender, lambda: homes, None, tmp_path, told, lambda: {"adminA"}, now)
        )

    ring(3)  # at night
    ring(9)
    ring(10)
    assert sender.texts == ["Sikkerhedskopien er ikke blevet lavet."]


def test_a_failed_night_is_told(tmp_path):
    goods = cat.Catalogue(tmp_path / "c.sqlite")
    for store in ("nemlig", "bilkatogo", "rema1000"):
        goods.started(store, "products")
        goods.ended(store, "products", False)
    said = push.troubles(goods, None, datetime.now(DENMARK))
    assert said == ["Nattens hentning fejlede: nemlig, bilkatogo og rema1000."]


def test_copies_older_than_a_month_go_but_never_the_newest(tmp_path):
    data, folder = tmp_path / "data", tmp_path / "copies"
    data.mkdir()
    for n in range(3):
        (data / "profile.json").write_text(str(n))
        back_up(data, folder)
    long_ago = time.time() - (backup.KEEP_DAYS + 1) * 24 * 3600
    for path in folder.glob("*.gz"):
        os.utime(path, (long_ago, long_ago))
    back_up(data, folder)
    assert len(list(folder.glob("*.gz"))) == 1
