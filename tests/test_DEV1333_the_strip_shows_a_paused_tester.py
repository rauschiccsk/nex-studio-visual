"""DEV-1333 — a run of Tester UAT an update of NEX Studio Visual paused at a card's boundary is shown paused in the
strip „Rozpracované“, not at work: the agent does not work now, it goes on by itself after the update (DEV-1038 for the
rest).
"""

from __future__ import annotations

from backend.db.models.skusac import PAUSED, QUEUED, RUNNING
from backend.schemas.standing import STEP_UAT_TEST
from tests.test_DEV1038_the_strip_knows_when_skusac_works import _run, _skusac, _world


def test_a_run_paused_for_an_update_is_shown_paused(db_session):
    owner, _older, version, icc, _mager = _world(db_session)
    _run(db_session, icc, version, PAUSED)

    assert _skusac(db_session, owner) == [(STEP_UAT_TEST, "paused")]


def test_a_paused_run_outweighs_one_waiting_in_line(db_session):
    owner, _older, version, icc, mager = _world(db_session)
    _run(db_session, icc, version, QUEUED)
    _run(db_session, mager, version, PAUSED)

    assert _skusac(db_session, owner) == [(STEP_UAT_TEST, "paused")]


def test_a_run_at_work_at_another_customer_outweighs_a_paused_one(db_session):
    owner, _older, version, icc, mager = _world(db_session)
    _run(db_session, icc, version, PAUSED)
    _run(db_session, mager, version, RUNNING)

    assert _skusac(db_session, owner) == [(STEP_UAT_TEST, "running")]
