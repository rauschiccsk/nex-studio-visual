"""DEV-1092 — while Tester UAT runs, the strip counts the tested cards the way the UAT page shows them: a card the live
run still tries is not tested (the page shows it „Čaká“ since DEV-1084), whatever an earlier run recorded for it.

30.12.2026, the Director's screenshot of NEX Finance 0.7.0 at MÁGERSTAV during a run: the strip „Skúška v UAT MÁGERSTAV
s.r.o. · otestované 11 z 15“, the UAT page „Vyskúšané 5 · Nefunguje 1 · Skúša Tester 1 · Čaká 8“. The Director approved
the package with this ticket: „súhlasím“. One rule — which cards the live run still tries — is the backend's
(``uat_checks.still_to_try``); the strip counts by it and the run's answer carries it to the page (``left``).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select, update

from backend.api.routes.skusac import run_read
from backend.db.models.skusac import DONE, QUEUED, RUNNING, STOPPED, SkusacResult, SkusacRun
from backend.db.models.uat_check import TESTED
from backend.db.models.versions import Version
from backend.services import uat_checks
from tests.test_a_change_that_cannot_be_tried_now_waits import MAIL, THEMES, _put, _world
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV976_each_project_once_in_the_strip import _tabs


def _at(day: int) -> datetime:
    return datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def tested_one(client, project):  # noqa: F811
    """MÁGERSTAV tests 0.2.0 of the project (DEV-976's world): „Farebné témy“ tested by a run before, 1 of 3."""
    db, customer, _dualbook_customer = _world(project)
    _db, _root, owner, v010, v011, *_ = project
    for version, day in ((v010, 1), (v011, 5)):
        db.execute(update(Version).where(Version.id == version.id).values(created_at=_at(day)))
    db.execute(
        update(Version)
        .where(Version.project_id == customer.project_id, Version.version_number == "0.2.0")
        .values(created_at=_at(10))
    )
    db.flush()
    _put(client, customer, THEMES, "tested")
    version = db.execute(
        select(Version).where(Version.project_id == customer.project_id, Version.version_number == "0.2.0")
    ).scalar_one()
    return db, customer, owner, version


def _counted(db, owner) -> tuple[int, int]:
    [tab] = _tabs(db, owner)
    return tab["tested"], tab["total"]


def test_a_card_the_live_run_still_tries_is_not_tested_in_the_strip(tested_one) -> None:
    db, customer, owner, version = tested_one
    assert _counted(db, owner) == (1, 3)

    run = SkusacRun(customer_id=customer.id, version_id=version.id, status=RUNNING, cards=[THEMES, MAIL])
    db.add(run)
    db.flush()
    assert _counted(db, owner) == (0, 3), "the page shows „Farebné témy“ waiting for the run"

    db.add(SkusacResult(run_id=run.id, item=THEMES, outcome=TESTED, said="Témy sa prepnú."))
    db.flush()
    assert _counted(db, owner) == (1, 3), "the run tried it — counted again"

    run.status = DONE
    db.flush()
    assert _counted(db, owner) == (1, 3)


@pytest.mark.parametrize("status", [QUEUED, RUNNING])
def test_a_queued_run_counts_as_live_and_an_ended_one_does_not(tested_one, status) -> None:
    db, customer, owner, version = tested_one
    run = SkusacRun(customer_id=customer.id, version_id=version.id, status=status, cards=[THEMES])
    db.add(run)
    db.flush()
    assert _counted(db, owner) == (0, 3)

    run.status = STOPPED
    db.flush()
    assert _counted(db, owner) == (1, 3)


def test_a_run_of_another_version_or_customer_changes_nothing(tested_one, project) -> None:  # noqa: F811
    db, customer, owner, version = tested_one
    _db, _root, _owner, v010, *_ = project
    db.add(SkusacRun(customer_id=customer.id, version_id=v010.id, status=RUNNING, cards=[THEMES]))
    db.flush()
    assert _counted(db, owner) == (1, 3)


def test_the_run_tells_the_page_the_cards_it_still_tries(tested_one) -> None:
    db, customer, _owner, version = tested_one
    run = SkusacRun(customer_id=customer.id, version_id=version.id, status=RUNNING, cards=[THEMES, MAIL])
    db.add(run)
    db.flush()
    db.add(SkusacResult(run_id=run.id, item=THEMES, outcome=TESTED, said="Témy sa prepnú."))
    db.flush()

    assert run_read(db, run).left == [MAIL]
    run.status = DONE
    db.flush()
    assert run_read(db, run).left == []


def test_the_rule_is_the_cards_without_a_result_of_a_live_run_in_their_order() -> None:
    assert uat_checks.still_to_try(["A", "B", "C"], {"B"}, RUNNING) == ["A", "C"]
    assert uat_checks.still_to_try(["A", "B"], set(), QUEUED) == ["A", "B"]
    for ended in (DONE, STOPPED, "failed"):
        assert uat_checks.still_to_try(["A", "B"], set(), ended) == []
