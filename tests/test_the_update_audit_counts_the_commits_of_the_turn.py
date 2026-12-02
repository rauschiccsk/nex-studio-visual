"""DEV-614 — after a turn that outlived an update, NEX Studio Visual counts the commits that turn made.

02.12.2026 NEX Inbox 2.0.0: four times a turn of the Staviteľ outlived an update and four times the cockpit said
„Staviteľ dokončil ťah… — žiadna zmena nezistená“, though task #65.2.2 committed twice during it (11:35, 11:57).
The old backend, shutting down, ran the dispatch's cleanup (``pipeline_runner._clear_dispatch_flags``) and erased the
turn's baseline while the turn lived on; the new backend then compared HEAD with itself. Director: „Súhlasím“.

And in Programovanie the audit counts from the task the turn worked on (its ``baseline_sha``), not from the start of
the whole round of tasks — the sentence is about the work the cut-off turn did.
"""

from __future__ import annotations

import pytest

from backend.db.models.pipeline import PipelineState
from backend.services import claude_agent, orchestrator, pipeline_runner, turn_survival
from tests.test_orchestrator_v2_dispatch_lifecycle import _msgs
from tests.test_slovak_without_diacritics_is_caught_in_the_task import _build, _commit, _git, _task


def _said(n: int) -> str:
    return (
        f"Staviteľ dokončil ťah, ktorý bežal počas aktualizácie NEX Studio Visual — môžu byť zapísané zmeny "
        f"({n} commitov), over 'git log'. Stavba pokračuje tam, kde ťah skončil."
    )


@pytest.fixture
def build(db_session, monkeypatch, tmp_path):
    projects = tmp_path / "projects"
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    monkeypatch.setattr(db_session, "commit", db_session.flush)  # the runner's cleanup commits; keep the savepoint
    version, work = _build(db_session, projects)
    return db_session, version, work


def _state(db, version) -> PipelineState:
    return db.query(PipelineState).filter_by(version_id=version.id).one()


def _update_lets_the_turn_go(monkeypatch, db, version) -> None:
    """The old backend shuts down while the turn works: it lets the turn go and its dispatch ends."""
    monkeypatch.setattr(turn_survival, "detaching", lambda: True)
    pipeline_runner._clear_dispatch_flags(db, version.id)
    monkeypatch.setattr(turn_survival, "detaching", lambda: False)


def test_the_update_keeps_the_baseline_of_the_turn_it_lets_go(build, monkeypatch):
    db, version, work = build
    state = _state(db, version)
    state.dispatch_baseline_sha, state.dispatch_in_flight = _git(work, "rev-parse", "HEAD"), True
    db.flush()

    _update_lets_the_turn_go(monkeypatch, db, version)

    assert (state.dispatch_baseline_sha, state.dispatch_in_flight) == (_git(work, "rev-parse", "HEAD"), True)


def test_a_dispatch_that_really_ended_still_clears_it(build):
    db, version, work = build
    state = _state(db, version)
    state.dispatch_baseline_sha, state.dispatch_in_flight = _git(work, "rev-parse", "HEAD"), True
    db.flush()

    pipeline_runner._clear_dispatch_flags(db, version.id)

    assert (state.dispatch_baseline_sha, state.dispatch_in_flight) == (None, False)


async def test_a_turn_of_navrh_that_outlived_the_update_is_counted(build, monkeypatch):
    db, version, work = build
    state = _state(db, version)
    state.current_stage = "navrh"
    state.dispatch_baseline_sha, state.dispatch_in_flight = _git(work, "rev-parse", "HEAD"), True
    db.flush()

    _update_lets_the_turn_go(monkeypatch, db, version)
    _commit(work, "docs/design.md", "# Návrh\n")
    orchestrator.settle_after_surviving_turn(db, version.id)

    assert _msgs(db, version.id)[-1].content == _said(1)


async def test_a_task_of_programovanie_that_outlived_the_update_counts_its_own_commits(build, monkeypatch):
    db, version, work = build
    state = _state(db, version)
    state.dispatch_baseline_sha, state.dispatch_in_flight = _git(work, "rev-parse", "HEAD"), True
    _commit(work, "backend/app/earlier.py", "x = 1\n")  # an earlier task of the same round
    task = _task(db, version)
    task.status, task.baseline_sha = "in_progress", _git(work, "rev-parse", "HEAD")
    db.flush()

    _update_lets_the_turn_go(monkeypatch, db, version)
    _commit(work, "backend/app/processed.py", "PROCESSED = 'processed'\n")
    _commit(work, "backend/app/counts.py", "COUNTS = ('exported', 'processed')\n")
    orchestrator.settle_after_surviving_turn(db, version.id)

    assert _msgs(db, version.id)[-1].content == _said(2)
