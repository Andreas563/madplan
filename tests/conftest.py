"""Shared by all tests."""

from datetime import date

import pytest

from madplan import planner

TODAY = date(2026, 12, 28)  # a Monday: the tests' weeks begin here or later


@pytest.fixture(autouse=True)
def pinned_today(request, monkeypatch):
    """The plans leave out days that have passed, so a test must not depend on when it runs.
    The browser tests keep the real day: the page in the browser has it too."""
    if not request.module.__name__.rsplit(".", 1)[-1].startswith("test_browser"):
        monkeypatch.setattr(planner, "today", lambda: TODAY)
