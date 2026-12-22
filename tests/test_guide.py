"""The guide for new households, and a partner who joins with their own passkey."""

import pytest

from madplan.auth import Passkey, _hash, _now
from madplan.profile import Member, Profile, merge_profile
from madplan.storage import Storage

from .test_auth import logged_in, make


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def join(store, code, pid):
    """What ``register`` does with an invitation, without a real passkey."""
    data = store._load()
    invite = next(i for i in data.invites if i.hash == _hash(code))
    data.invites.remove(invite)
    data.passkeys.append(Passkey(id=pid, public_key="x", name=pid, created=_now(),
                                 household=invite.household, guide="own"))  # fmt: skip
    token = store._new_session(data, pid)
    store._save(data)
    return token


def test_only_a_new_household_gets_the_guide(tmp_path):
    new = Storage(tmp_path / "new").load_profile()
    assert new.guide_step == 0 and new.gluten_free and len(new.members) == 1
    old = Storage(tmp_path / "old")
    old.save_profile(Profile(household_name="Os"))
    assert old.load_profile().guide_step is None
    (tmp_path / "old" / "profile.json").write_text('{"household_name": "Os"}')  # before the guide
    assert old.load_profile().guide_step is None
    planned = Storage(tmp_path / "planned")
    (tmp_path / "planned" / "plans" / "a.json").write_text("{}")
    assert planned.load_profile().guide_step is None


def test_the_step_is_saved_and_shared_by_the_household(tmp_path):
    _, a = logged_in(tmp_path, "pk1")
    _, b = logged_in(tmp_path, "pk2")
    with make(tmp_path) as c:
        before = c.get("/profile", headers=bearer(a)).json()
        after = {**before, "guide_step": 3, "likes": ["laks"]}
        c.patch("/profile", json={"before": before, "after": after}, headers=bearer(a))
        seen = c.get("/profile", headers=bearer(b)).json()
        assert seen["guide_step"] == 3 and seen["likes"] == ["laks"]
        done = {**seen, "guide_step": None}
        c.patch("/profile", json={"before": seen, "after": done}, headers=bearer(b))
        assert c.get("/profile", headers=bearer(a)).json()["guide_step"] is None


def test_two_phones_never_lose_an_allergy():
    before = Profile(members=[Member(name="A"), Member(name="B")])
    ours, theirs = before.model_copy(deep=True), before.model_copy(deep=True)
    ours.members[0].allergies = ["mælk"]
    theirs.members[1].celiac = True
    theirs.members.append(Member(name="C", allergies=["æg"]))
    for first, last in ((ours, theirs), (theirs, ours)):
        got = merge_profile(before, last, merge_profile(before, first, before))
        assert [m.name for m in got.members] == ["A", "B", "C"]
        assert got.allergies() == ["æg", "mælk"] and got.members[1].celiac


def test_a_person_never_gets_the_allergies_of_another():
    before = Profile(members=[Member(name="A"), Member(name="B")])
    now = Profile(members=[Member(name="B")])  # the other phone removed A
    after = before.model_copy(deep=True)
    after.members[0].allergies = ["mælk"]
    got = merge_profile(before, after, now)
    assert {m.name: m.allergies for m in got.members} == {"A": ["mælk"], "B": []}


@pytest.mark.parametrize("household", ["main", "abc123"])
def test_a_partner_joins_the_household_and_can_be_removed(tmp_path, household):
    store, ours = logged_in(tmp_path, "ours", household)
    _, other = logged_in(tmp_path, "other", "def456")
    with make(tmp_path, guest_mcp_url="http://127.0.0.1:9") as c:
        code = c.post("/auth/invites", headers=bearer(ours)).json()["code"]
        waiting = c.get("/auth/invites", headers=bearer(ours)).json()
        assert len(waiting) == 1 and not waiting[0]["new_household"] and code not in str(waiting)
        # Another household neither sees nor can cancel it.
        assert c.get("/auth/invites", headers=bearer(other)).json() == []
        url = f"/auth/invites/{waiting[0]['id']}"
        assert c.delete(url, headers=bearer(other)).status_code == 404

        theirs = join(store, code, "partner")
        assert not store.invite_valid(code)
        me = c.get("/me", headers=bearer(theirs)).json()
        assert me["passkey_id"] == "partner" and me["guide"] == "own"
        assert me["main"] == (household == "main")
        assert c.get("/me", headers=bearer(ours)).json()["guide"] is None
        c.post("/me/guide-done", headers=bearer(theirs))
        assert c.get("/me", headers=bearer(theirs)).json()["guide"] == "done"
        names = [p["name"] for p in c.get("/auth/passkeys", headers=bearer(ours)).json()]
        assert names == ["ours", "partner"]

        # Removed: logged out at once, and a link they made to come back with is gone.
        back = c.post("/auth/invites", headers=bearer(theirs)).json()["code"]
        assert c.delete("/auth/passkeys/partner", headers=bearer(ours)).status_code == 200
        assert c.get("/profile", headers=bearer(theirs)).status_code == 401
        assert not store.invite_valid(back)


def test_a_link_can_be_taken_back_and_a_family_link_lasts_longer(tmp_path):
    store, ours = logged_in(tmp_path, "ours")
    with make(tmp_path, guest_mcp_url="http://127.0.0.1:9") as c:
        body = {"new_household": True, "label": "  Familien   Hansen "}
        code = c.post("/auth/invites", json=body, headers=bearer(ours)).json()["code"]
        link = c.get("/auth/invites", headers=bearer(ours)).json()[0]
        assert link["label"] == "Familien Hansen" and link["new_household"]
        partner = store.new_invite("main")[1]
        assert store._load().invites[0].expires > partner
        assert c.delete(f"/auth/invites/{link['id']}", headers=bearer(ours)).status_code == 200
        assert not store.invite_valid(code)
