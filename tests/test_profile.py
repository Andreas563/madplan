from datetime import date

from madplan.profile import Member, Profile, baby_portion


def test_default_household_is_two_adults_and_a_baby():
    p = Profile()
    assert len(p.members) == 3
    assert p.gluten_free
    assert p.rules.budget_per_week == 1000
    assert p.rules.offers_only
    assert p.stores == ["nemlig", "bilkatogo"]


def test_baby_eats_from_six_months():
    born = date(2026, 10, 21)
    assert baby_portion(born, date(2026, 12, 21)) == 0
    assert baby_portion(born, date(2027, 4, 21)) == 0.1
    assert baby_portion(born, date(2027, 8, 1)) == 0.25
    assert baby_portion(born, date(2027, 11, 1)) == 0.4


def test_portions_grow_with_the_baby():
    p = Profile(
        members=[
            Member(name="A"),
            Member(name="B", celiac=True),
            Member(name="Baby", age_group="baby", birth_date=date(2026, 10, 21)),
        ]
    )
    assert p.portions(date(2026, 12, 28)) == 2.0
    assert p.portions(date(2027, 5, 1)) == 2.1
    assert len(p.eaters(date(2026, 12, 28))) == 2
