"""Shared by all tests."""

from datetime import date

import pytest

from madplan import planner
from madplan.profile import PlanRules, Profile

TODAY = date(2026, 12, 28)  # a Monday: the tests' weeks begin here or later


@pytest.fixture(autouse=True)
def pinned_today(request, monkeypatch):
    """The plans leave out days that have passed, so a test must not depend on when it runs.
    The browser tests keep the real day: the page in the browser has it too."""
    if not request.module.__name__.rsplit(".", 1)[-1].startswith("test_browser"):
        monkeypatch.setattr(planner, "today", lambda: TODAY)


@pytest.fixture(autouse=True)
def whole_library(request, monkeypatch):
    """Most tests are about how a plan is made, and need the whole library. So they allow the
    app's own recipes, which households do not by default. ``test_known_recipes`` does not."""
    if request.module.__name__.rsplit(".", 1)[-1] == "test_known_recipes":
        return
    field = PlanRules.model_fields["own_recipes"]
    monkeypatch.setattr(field, "default", True)
    _rebuild()
    request.addfinalizer(_rebuild_after(field))


def _rebuild() -> None:
    PlanRules.model_rebuild(force=True)
    Profile.model_rebuild(force=True)


def _rebuild_after(field):
    def back() -> None:
        field.default = False
        _rebuild()

    return back
