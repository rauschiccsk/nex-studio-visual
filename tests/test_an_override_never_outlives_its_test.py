"""DEV-983 — no override of the app's dependencies outlives the test that set it.

A test that signed a user in without the ``client`` fixture left the signed-in user behind for every later test of
the same worker; on 29.12.2026 three runs of the whole suite and CI each failed on another test („This Connection is
closed“). Pinned by rule at the repository's root: around every test the overrides are kept to that test.
"""

from __future__ import annotations

from conftest import keep_overrides_to_the_test


def _signed_in() -> str:
    return "signed in"


def _database() -> str:
    return "test database"


def test_what_a_test_puts_in_is_gone_after_it_and_what_was_there_before_stays() -> None:
    overrides: dict = {_database: lambda: "the suite's database"}
    kept = keep_overrides_to_the_test(overrides)
    next(kept)  # the test starts
    overrides[_signed_in] = lambda: "owner"
    overrides[_database] = lambda: "another database"
    assert next(kept, "ended") == "ended"  # the test ends
    assert list(overrides) == [_database] and overrides[_database]() == "the suite's database"


def test_the_rule_runs_around_every_test_of_both_trees_and_clears_the_apps_overrides(request) -> None:
    """Defined at the root and autouse: every test gets it, this one included — the root is above both test trees.
    The fixture pytest runs is driven here once more, over the app's own overrides."""
    from backend.main import app

    assert "_no_override_outlives_its_test" in request.fixturenames
    (fixture,) = request._fixturemanager.getfixturedefs("_no_override_outlives_its_test", request.node)
    assert fixture.baseid == "", "the root's fixture — the same for tests/ and backend/tests/"
    around = fixture.func()
    next(around)
    app.dependency_overrides[_signed_in] = lambda: "owner"
    assert next(around, "ended") == "ended"
    assert _signed_in not in app.dependency_overrides
