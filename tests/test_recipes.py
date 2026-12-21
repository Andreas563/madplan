from madplan.guides import GUIDES
from madplan.recipes import DINNERS, MADPAKKER, find


def test_every_step_has_a_guide():
    for recipe in DINNERS:
        assert len(recipe.guides) == len(recipe.steps), recipe.id
        assert all(len(g) > 60 for g in recipe.guides), recipe.id


def test_guides_belong_to_real_recipes():
    ids = {r.id for r in [*DINNERS, *MADPAKKER]}
    assert set(GUIDES) <= ids


def test_find_returns_the_guides():
    recipe = find("shakshuka")
    assert recipe is not None
    assert "brødrister" in recipe.guides[2]
