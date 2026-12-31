"""The key for Home Assistant reads tonight's dinner of one household, and nothing else."""

from tests.test_households import world  # noqa: F401


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


def test_a_key_reads_only_its_own_dinner(world):  # noqa: F811
    assert world.get("/read/tonight").status_code == 401
    assert world.get("/read/tonight", headers=world.owner).status_code == 401  # not a login
    ours = world.post("/households/me/read-key", headers=world.owner).json()["key"]
    theirs = world.post("/households/me/read-key", headers=world.guest).json()["key"]
    world.post("/plans", json={"seed": 1, "week_start": "2026-12-28"}, headers=world.owner)

    mine = world.get("/read/tonight", headers=bearer(ours)).json()
    assert mine["dinner"] and set(mine) == {"date", "dinner", "minutes", "leftover", "text"}
    assert world.get("/read/tonight", headers=bearer(theirs)).json()["dinner"] is None
    # One household's secret under another's name opens nothing, and the key is no login.
    swapped = f"{theirs.partition('.')[0]}.{ours.partition('.')[2]}"
    for bad in (swapped, "mp_../x.y", "mp_main.", ours + "x"):
        assert world.get("/read/tonight", headers=bearer(bad)).status_code == 401
    assert world.get("/profile", headers=bearer(ours)).status_code == 401
    assert world.get("/plans", headers=bearer(theirs)).status_code == 401


def test_a_new_key_and_no_key(world):  # noqa: F811
    first = world.post("/households/me/read-key", headers=world.guest).json()["key"]
    second = world.post("/households/me/read-key", headers=world.guest).json()["key"]
    assert world.get("/read/tonight", headers=bearer(first)).status_code == 401
    assert world.get("/read/tonight", headers=bearer(second)).status_code == 200
    world.delete("/households/me/read-key", headers=world.guest)
    assert world.get("/read/tonight", headers=bearer(second)).status_code == 401
