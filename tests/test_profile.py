import json
from datetime import date, timedelta

from madplan.profile import Member, Profile
from madplan.storage import Storage, forget_birth_dates


def test_default_household_is_two_adults_and_a_baby():
    p = Profile()
    assert len(p.members) == 3
    assert p.gluten_free
    assert p.rules.budget_per_week == 1000
    assert p.rules.offers_only
    assert p.stores == ["nemlig", "bilkatogo"]


def test_a_baby_always_eats_a_small_portion():
    p = Profile(members=[Member(name="A"), Member(name="Baby", age_group="baby")])
    assert p.portions() == 2  # only whole portions, so nobody gets too little
    assert Profile(members=[Member(name="A"), Member(name="B")]).portions() == 2


def old_member(days: int, **more) -> dict:
    born = date.today() - timedelta(days=days)
    return {"name": "Bo", "age_group": "baby", "birth_date": born.isoformat(), **more}


def test_a_birth_date_from_before_is_forgotten_and_the_rest_stands():
    bo = Member.model_validate(old_member(200, allergies=["mælk"], celiac=True, dislikes=["ost"]))
    assert (bo.age_group, bo.allergies, bo.celiac, bo.dislikes) == ("baby", ["mælk"], True, ["ost"])
    assert bo.age_checked == date.today()  # when to ask, not when they were born
    assert "birth_date" not in bo.model_dump()
    # Already counted as a toddler, and a date for an adult never meant anything.
    assert Member.model_validate(old_member(400)).age_group == "småbarn"
    assert Member.model_validate(old_member(9000) | {"age_group": "voksen"}).age_group == "voksen"
    assert Member.model_validate(old_member(1) | {"birth_date": None}).age_group == "baby"


def test_birth_dates_go_from_the_disk_for_every_household(tmp_path):
    for root in (tmp_path, tmp_path / "households" / "abc"):
        Storage(root)
        text = json.dumps({"members": [old_member(200, allergies=["æg"])], "likes": ["laks"]})
        (root / "profile.json").write_text(text)
    broken = tmp_path / "households" / "def"
    Storage(broken)
    (broken / "profile.json").write_text('{"birth_date"')  # must not stop the others
    forget_birth_dates(tmp_path)
    for root in (tmp_path, tmp_path / "households" / "abc"):
        assert "birth" not in (root / "profile.json").read_text()
        profile = Storage(root).load_profile()
        assert profile.members[0].allergies == ["æg"] and profile.likes == ["laks"]
