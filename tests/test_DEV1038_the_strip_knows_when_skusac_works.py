"""DEV-1038 — a project's tab in the strip „Rozpracované“ says when Skúšač UAT works on its version, or waits in line.

29.12.2026 the Director: „Chcel by som aby sme na to používali radšej rôzne ikonky z ktorého je jednoznačne jasné čo
presne sa deje s daným projektom, plus nejaký znak ak agent pracuje a nejaký znak keď čaká.“ — and Skúšač UAT is an
agent too: while it tries the cards, the agent works. Approved in the package 6.3.0.
"""

from __future__ import annotations

from backend.db.models.skusac import DONE, QUEUED, RUNNING, SkusacRun
from backend.schemas.standing import STEP_PROD_DEPLOY, STEP_UAT_TEST
from tests.test_DEV976_each_project_once_in_the_strip import _customers, _event, _owner, _project, _tabs, _version


def _run(db, customer, version, status: str) -> None:
    db.add(SkusacRun(customer_id=customer.id, version_id=version.id, status=status, cards=[], steps=[]))
    db.flush()


def _world(db):
    owner = _owner(db)
    dualbook = _project(db, owner, "NEX DualBook")
    older = _version(db, dualbook, "0.8.1", 20)
    version = _version(db, dualbook, "0.8.2", 27)
    icc, mager = _customers(db, dualbook, "ICC s.r.o.", "MÁGERSTAV s.r.o.")
    for customer in (icc, mager):
        _event(db, customer, "0.8.2", "uat")
    return owner, older, version, icc, mager


def _skusac(db, owner) -> list[tuple]:
    return [(t["step"], t["skusac"]) for t in _tabs(db, owner)]


def test_a_running_skusac_at_one_customer_is_the_agent_at_work(db_session):
    owner, _older, version, icc, mager = _world(db_session)
    _run(db_session, icc, version, QUEUED)
    _run(db_session, mager, version, RUNNING)

    assert _skusac(db_session, owner) == [(STEP_UAT_TEST, "running")]


def test_a_run_waiting_in_line_is_said_as_waiting(db_session):
    owner, _older, version, icc, _mager = _world(db_session)
    _run(db_session, icc, version, QUEUED)

    assert _skusac(db_session, owner) == [(STEP_UAT_TEST, "queued")]


def test_an_ended_run_or_a_run_of_another_version_is_nothing(db_session):
    owner, older, version, icc, mager = _world(db_session)
    _run(db_session, icc, version, DONE)
    _run(db_session, mager, older, RUNNING)

    assert _skusac(db_session, owner) == [(STEP_UAT_TEST, None)]


def test_accepted_everywhere_a_running_skusac_still_counts(db_session):
    owner, _older, version, icc, mager = _world(db_session)
    for customer in (icc, mager):
        _event(db_session, customer, "0.8.2", "uat", event_type="accept")
    _run(db_session, icc, version, RUNNING)

    assert _skusac(db_session, owner) == [(STEP_PROD_DEPLOY, "running")]
