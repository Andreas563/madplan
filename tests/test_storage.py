"""Many families for many years: nothing of theirs is lost, and the server does not fill up."""

import asyncio
import gzip
import json
import os
import shutil
import time
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from madplan import storage as storage_mod
from madplan.api import create_app
from madplan.basket import Comparison
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.planner import Purchase, make_plan
from madplan.profile import Profile
from madplan.storage import PRICES_KEPT, Storage, tidy
from madplan.stores import PooledGateway

TODAY = date(2026, 12, 22)
MONDAY = date(2026, 12, 21)


def add_plan(store, week_start, id, bought=False, created=None, days=7):
    plan = make_plan(Profile(), [], week_start=week_start, seed=1, days=days)
    plan.id = id
    plan.created = created or datetime(2026, 1, 1)
    plan.purchase = Purchase(store="nemlig", at=datetime(2026, 1, 1)) if bought else None
    store.save_plan(plan)
    return plan


def prices(plan_id):
    return Comparison(
        plan_id=plan_id, stores=[], recommended=None, summary="Æbler" * 300, budget_per_week=1
    )


def old_prices(root, plan_id):
    """As the versions before this one wrote them."""
    path = root / "comparisons" / f"{plan_id}.json"
    path.write_text(prices(plan_id).model_dump_json(indent=2), encoding="utf-8")
    return path


def test_prices_are_packed_and_read_back(tmp_path):
    store = Storage(tmp_path)
    old = old_prices(tmp_path, "a")
    assert store.load_comparison("a") == prices("a")  # an old file works before it is packed
    store.save_comparison(prices("a"))
    assert [p.name for p in old.parent.iterdir()] == ["a.json.gz"]
    assert store.load_comparison("a") == prices("a")
    assert (old.parent / "a.json.gz").stat().st_size < 400


def test_tidy_packs_old_files_and_keeps_everything_the_family_made(tmp_path):
    main, other = Storage(tmp_path), Storage(tmp_path / "households" / "abc")
    long_ago = TODAY - PRICES_KEPT - timedelta(days=60)
    for store in (main, other):
        add_plan(store, long_ago, "draft")
        add_plan(store, long_ago, "bought", bought=True)
        add_plan(store, MONDAY, "now")
        for plan_id in ("draft", "bought", "now"):
            old_prices(store.root, plan_id)
        (store.root / "orders" / "2020-01-06.json").write_text("{}")
        store.save_profile(Profile())
        store.tick("now", {"mælk": True})
        store.tick("draft", {"mælk": True})
    before = {
        p: p.read_bytes()
        for p in tmp_path.rglob("*")
        if p.is_file()
        and p.parent.name != "comparisons"
        and p.parts[-2:] != ("ticks", "draft.json")
    }
    assert tidy(tmp_path, TODAY) > 0
    for store in (main, other):
        assert store.ticks("now") == ["mælk"] and not store.ticks("draft")
        names = sorted(p.name for p in (store.root / "comparisons").iterdir())
        assert names == ["bought.json.gz", "now.json.gz"]
        assert store.load_comparison("bought") == prices("bought")
        assert len(store.list_plans()) == 3
    assert before == {p: p.read_bytes() for p in before}
    assert tidy(tmp_path, TODAY) == 0  # again: nothing left to do


def test_prices_go_only_when_the_plan_ended_long_ago(tmp_path):
    store = Storage(tmp_path)
    ends = TODAY - PRICES_KEPT
    add_plan(store, ends - timedelta(days=13), "edge", days=14)
    add_plan(store, ends - timedelta(days=14), "over", days=14)
    for plan_id in ("edge", "over"):
        store.save_comparison(prices(plan_id))
    tidy(tmp_path, TODAY)
    assert store.load_comparison("edge") and not store.load_comparison("over")


def test_after_a_step_back_to_the_old_version_the_newest_prices_count(tmp_path):
    store = Storage(tmp_path)
    store.save_comparison(prices("a").model_copy(update={"summary": "før"}))
    old = old_prices(tmp_path, "a")
    os.utime(old, (time.time() + 5,) * 2)
    assert store.load_comparison("a").summary == prices("a").summary
    tidy(tmp_path, TODAY)
    assert not old.exists() and store.load_comparison("a").summary == prices("a").summary


def test_one_broken_household_does_not_stop_the_others(tmp_path):
    Storage(tmp_path)
    (tmp_path / "plans" / "bad.json").write_text("{")
    old = old_prices(Storage(tmp_path / "households" / "abc").root, "a")
    tidy(tmp_path, TODAY)
    assert not old.exists()


def test_a_full_disk_costs_nothing_that_was_saved(tmp_path, monkeypatch):
    store = Storage(tmp_path)
    store.save_profile(Profile(home_store="nemlig"))
    saved = (tmp_path / "profile.json").read_bytes()

    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(storage_mod.os, "replace", full)
    with pytest.raises(OSError, match="No space"):
        store.save_profile(Profile())
    assert (tmp_path / "profile.json").read_bytes() == saved
    assert not list(tmp_path.glob("*.tmp"))


def test_plans_are_found_without_reading_them_all(tmp_path, monkeypatch):
    store = Storage(tmp_path)
    for n in range(10):
        add_plan(store, MONDAY - timedelta(weeks=n), f"w{n}")
    add_plan(store, MONDAY, "newer", created=datetime(2026, 2, 1))
    assert [p.id for p in store.periods(3)] == ["newer", "w1", "w2"]
    assert [p.id for p in store.periods(2, before=MONDAY - timedelta(weeks=2))] == ["w3", "w4"]
    read = []
    real = Storage.load_plan
    monkeypatch.setattr(Storage, "load_plan", lambda s, i: read.append(i) or real(s, i))
    # Another request has its own Storage, but not its own list.
    assert [p.id for p in Storage(tmp_path).list_plans(lambda i: i.week_start == MONDAY)]
    assert sorted(read) == ["newer", "w0"]
    # A change is seen at once, also from another request, and so is a deleted file.
    add_plan(Storage(tmp_path), MONDAY, "w0", bought=True)
    assert {i.id for i in store.plan_infos() if i.bought} == {"w0"}
    (tmp_path / "plans" / "w9.json").unlink()
    assert "w9" not in {i.id for i in store.plan_infos()}
    shutil.rmtree(tmp_path / "plans")
    assert store.plan_infos() == []


def test_households_never_see_each_others_plans(tmp_path):
    ours, theirs = Storage(tmp_path), Storage(tmp_path / "households" / "abc")
    add_plan(ours, MONDAY, "same", bought=True)
    add_plan(theirs, MONDAY, "same")
    assert [i.bought for i in ours.plan_infos()] == [True]
    assert [i.bought for i in theirs.plan_infos()] == [False]


def test_the_app_gets_the_latest_periods_and_older_ones_when_asked(tmp_path):
    store = Storage(tmp_path)
    for n in range(5):
        add_plan(store, MONDAY - timedelta(weeks=n), f"w{n}")
    add_plan(store, MONDAY, "newer", created=datetime(2026, 2, 1))
    with TestClient(create_app(Settings(data_dir=tmp_path), DemoGateway())) as c:

        def ids(query=""):
            res = c.get(f"/plans{query}")
            assert res.status_code == 200, res.text
            return [p["id"] for p in res.json()]

        assert len(ids()) == 6  # an app that is open from before the update
        assert ids("?periods=2") == ["newer", "w1"]
        assert ids(f"?periods=9&before={MONDAY - timedelta(weeks=1)}") == ["w2", "w3", "w4"]
        assert c.get("/plans?periods=0").status_code == 422


def test_the_server_packs_old_prices_when_it_starts(tmp_path):
    Storage(tmp_path)
    old = old_prices(tmp_path, "a")
    with TestClient(create_app(Settings(data_dir=tmp_path), DemoGateway())) as c:
        for _ in range(100):
            if not old.exists():
                break
            time.sleep(0.02)
        assert c.get("/health").status_code == 200
    packed = old.with_name("a.json.gz")
    assert json.loads(gzip.decompress(packed.read_bytes()))["plan_id"] == "a"


async def test_families_do_not_wait_for_each_other():
    class Slow:
        busy = most = 0
        closed = False

        async def call(self, tool, arguments):
            assert self.busy == 0  # one thing at a time on each connection
            self.busy += 1
            Slow.most = max(Slow.most, sum(gw.busy for gw in all_of_them))
            await asyncio.sleep(0.01)
            self.busy -= 1
            if tool == "bad":
                raise ValueError
            return arguments

        async def aclose(self):
            self.closed = True

    all_of_them = [Slow(), Slow(), Slow()]
    pool = PooledGateway(all_of_them)
    calls = [pool.call("x", {"n": n}) for n in range(8)]
    assert await asyncio.gather(*calls) == [{"n": n} for n in range(8)]
    assert Slow.most == 3
    for _ in range(4):  # a call that fails or is given up gives its connection back
        with pytest.raises(ValueError):
            await pool.call("bad", {})
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.001):
                await pool.call("x", {})
        for gw in all_of_them:
            gw.busy = 0
    assert await pool.call("x", {"n": 1}) == {"n": 1}
    await pool.aclose()
    assert all(gw.closed for gw in all_of_them)
