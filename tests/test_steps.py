from madplan.more_dinners import MORE_DINNERS
from madplan.recipes import DINNERS
from madplan.steps import by_step


def test_ingredients_stand_under_the_step_that_uses_them():
    salmon = next(r for r in DINNERS if r.id == "ovnlaks-kartofler-broccoli")
    assert by_step(salmon.steps, salmon.ingredients) == [
        ["kartofler", "olivenolie"], ["laksefilet", "broccoli", "citron"],
        ["gulerødder", "dild"],
    ]  # fmt: skip


def test_most_ingredients_find_their_step():
    total = placed = 0
    for r in [*DINNERS, *MORE_DINNERS]:
        if not isinstance(r, dict) and r.steps:
            total += len(r.ingredients)
            placed += len({n for names in by_step(r.steps, r.ingredients) for n in names})
    assert placed / total > 0.9
