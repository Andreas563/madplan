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


def test_gluten_notes_leave_the_shopping_to_the_app():
    """The app picks and checks the products, so the notes give no shopping advice."""
    import re

    for rid, guides in GUIDES.items():
        for guide in guides:
            for line in guide.splitlines():
                if line.startswith("🌾") and "har I selv" not in line:
                    assert not re.search(
                        r"\bkøb\b|der skal stå|mærket glutenfri", line, re.IGNORECASE
                    ), (
                        rid,
                        line,
                    )
