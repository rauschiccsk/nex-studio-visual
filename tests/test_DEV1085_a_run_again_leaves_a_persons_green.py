"""DEV-1085 — a run of Tester UAT again leaves a card a person marked „Vyskúšané“: it does not try it and does not
overwrite it; every other card that is not postponed or waiting it tries — its own green and a person's „Nefunguje“
too, so that a fix is checked.

29.12.2026 the Director, asked whether a run again should skip the cards a person marked „Vyskúšané“ — so far the run
tried them again and its record replaced the person's, and who checked the card was no longer seen: „Súhlasím“.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from backend.db.models.foundation import User
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import TESTED as SKUSAC_TESTED
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import BROKEN, POSTPONED, TESTED, UatCheck
from backend.services import uat_checks
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import (
    AFTER,
    BEFORE,
    DETAIL,
    EXPORT,
    ISDOC,
    _record,
)
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import _world as _carrying


def _world(project):  # noqa: F811
    """0.3.0 (EXPORT) on MÁGERSTAV's UAT carries 0.2.0, of which only ISDOC was not green when 0.3.0 came."""
    db, customer, v020, v030 = _carrying(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    return db, customer, v020, v030


def _skusac_result(db, customer, version, item, outcome=SKUSAC_TESTED):
    run = SkusacRun(customer_id=customer.id, version_id=version.id, status="done", cards=[item], steps=[])
    db.add(run)
    db.flush()
    result = SkusacResult(run_id=run.id, item=item, outcome=outcome, said="Funguje.")
    db.add(result)
    db.flush()
    return result


def _person_record(db, customer, version, item, status, at=AFTER):
    """What a person recorded on the UAT page — the account is kept, no result of Tester behind it."""
    person = db.execute(select(User.id)).scalars().first()
    assert person is not None
    db.add(
        UatCheck(
            customer_id=customer.id, version_id=version.id, item=item, status=status, checked_by=person, updated_at=at
        )
    )
    db.flush()


def _skusac_record(db, customer, version, item, status, at=AFTER):
    result = _skusac_result(db, customer, version, item, SKUSAC_TESTED if status == TESTED else SKUSAC_BROKEN)
    db.add(
        UatCheck(
            customer_id=customer.id,
            version_id=version.id,
            item=item,
            status=status,
            skusac_result_id=result.id,
            updated_at=at,
        )
    )
    db.flush()


def _titles(db, customer, version):
    return [s.title for s in runner.cards_to_try(db, customer, version).sections]


def test_a_run_leaves_the_version_s_card_a_person_marked_tested(project):  # noqa: F811
    db, customer, _v020, v030 = _world(project)
    _person_record(db, customer, v030, EXPORT, TESTED)

    assert _titles(db, customer, v030) == [ISDOC]


def test_a_run_tries_again_its_own_green_and_a_person_s_red(project):  # noqa: F811
    db, customer, _v020, v030 = _world(project)
    _skusac_record(db, customer, v030, EXPORT, TESTED)
    assert _titles(db, customer, v030) == [EXPORT, ISDOC]

    db.execute(UatCheck.__table__.delete().where(UatCheck.item == EXPORT))
    _person_record(db, customer, v030, EXPORT, BROKEN)
    assert _titles(db, customer, v030) == [EXPORT, ISDOC]


def test_a_carried_card_a_person_marked_tested_since_is_left_too(project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _person_record(db, customer, v020, ISDOC, TESTED, at=AFTER)

    assert _titles(db, customer, v030) == [EXPORT]


def test_a_carried_card_skusac_found_working_since_is_tried_again(project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _skusac_record(db, customer, v020, ISDOC, TESTED, at=AFTER)

    assert _titles(db, customer, v030) == [EXPORT, ISDOC]


def test_a_persons_green_is_tested_without_a_result_of_skusac():
    check = uat_checks.Check(item=EXPORT, status=TESTED, note=None, checked_by="Mária", updated_at=AFTER)

    assert uat_checks.a_persons_green(check)
    assert not uat_checks.a_persons_green(uat_checks.Check(EXPORT, BROKEN, None, "Mária", AFTER))
    assert not uat_checks.a_persons_green(uat_checks.Check(EXPORT, POSTPONED, None, "Mária", AFTER))
    assert not uat_checks.a_persons_green(
        uat_checks.Check(EXPORT, TESTED, None, uat_checks.SKUSAC, AFTER, skusac_result_id=ISDOC_ID)
    )


ISDOC_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


def _status(db, version, item):
    return db.execute(
        select(UatCheck.status, UatCheck.skusac_result_id).where(
            UatCheck.version_id == version.id, UatCheck.item == item
        )
    ).one()


def test_a_run_that_tried_it_anyway_does_not_overwrite_a_persons_green(project):  # noqa: F811
    """A run started before the person recorded the card tried it — its „Nefunguje“ stays in its results, the
    person's „Vyskúšané“ on the card."""
    db, customer, _v020, v030 = _world(project)
    _person_record(db, customer, v030, EXPORT, TESTED)
    found = _skusac_result(db, customer, v030, EXPORT, SKUSAC_BROKEN)

    assert uat_checks.record_skusac(db, customer.id, v030, found) is False
    assert tuple(_status(db, v030, EXPORT)) == (TESTED, None)


def test_a_run_records_over_its_own_green_and_over_a_persons_red(project):  # noqa: F811
    db, customer, _v020, v030 = _world(project)
    _person_record(db, customer, v030, EXPORT, BROKEN)
    found = _skusac_result(db, customer, v030, EXPORT, SKUSAC_TESTED)

    assert uat_checks.record_skusac(db, customer.id, v030, found) is True
    assert tuple(_status(db, v030, EXPORT)) == (TESTED, found.id)

    again = _skusac_result(db, customer, v030, EXPORT, SKUSAC_BROKEN)
    assert uat_checks.record_skusac(db, customer.id, v030, again) is True
    assert tuple(_status(db, v030, EXPORT)) == (BROKEN, again.id)
