"""DEV-1065 — a newer result of Skúšač UAT „Pre človeka“ takes away its older „Nefunguje“ of the same card.

29.12.2026 at Tibor's customer the first run of Chat Desk 0.2.0 never got into the app and marked the card „Uložiť do
súboru s prázdnou cestou“ „Nefunguje“ (14:21:18). The second run got in and left the card for a person (15:22:28) — and
the UAT page still showed it red: only „Vyskúšané“ and „Nefunguje“ are records, so the person-left result was dropped
and the stale red one stayed. A red mark says the app is broken; the newer run did not find that, so the mark goes.
A green mark of the same version stays (the newer run only could not decide), and a person's record is his.
"""

from __future__ import annotations

from backend.db.models.skusac import BROKEN, HUMAN, TESTED, UNFINISHED, SkusacResult, SkusacRun
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.uat_check import UatCheck
from backend.services import uat_checks
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import wired  # noqa: F401 — the fixture is used by name
from tests.test_DEV981_skusac_results_in_uat_checks import _progress, _records, plane  # noqa: F401 — fixture by name
from tests.test_uat_checks import DETAIL, ISDOC


def _result(wired, outcome, item=DETAIL) -> SkusacResult:  # noqa: F811
    run = SkusacRun(customer_id=wired.customer.id, version_id=wired.version.id, status=RUN_DONE, cards=[], steps=[])
    wired.db.add(run)
    wired.db.flush()
    result = SkusacResult(run_id=run.id, item=item, outcome=outcome, said="Skúšač.")
    wired.db.add(result)
    wired.db.flush()
    return result


def _skusac_says(wired, outcome, item=DETAIL) -> None:  # noqa: F811
    uat_checks.record_skusac(wired.db, wired.customer.id, wired.version, _result(wired, outcome, item))


def test_a_later_result_for_a_person_takes_skusacs_red_mark_away(wired) -> None:  # noqa: F811
    _skusac_says(wired, BROKEN)
    assert _records(wired.db)[DETAIL].status == BROKEN

    assert uat_checks.record_skusac(wired.db, wired.customer.id, wired.version, _result(wired, HUMAN)) is False

    assert DETAIL not in _records(wired.db)
    assert _progress(wired).broken == []


def test_an_unfinished_later_result_takes_it_away_too(wired) -> None:  # noqa: F811
    _skusac_says(wired, BROKEN)

    _skusac_says(wired, UNFINISHED)

    assert DETAIL not in _records(wired.db)


def test_skusacs_green_mark_stays_when_a_later_run_cannot_decide(wired) -> None:  # noqa: F811
    _skusac_says(wired, TESTED)

    _skusac_says(wired, HUMAN)

    assert _records(wired.db)[DETAIL].status == TESTED


def test_a_persons_red_mark_stays(wired) -> None:  # noqa: F811
    uat_checks.record(
        wired.db, wired.customer.id, wired.version, [DETAIL, ISDOC], DETAIL, BROKEN, "Nejde.", wired.owner.id
    )

    _skusac_says(wired, HUMAN)

    record = _records(wired.db)[DETAIL]
    assert (record.status, record.checked_by) == (BROKEN, wired.owner.id)


def test_only_the_card_of_the_result_changes(wired) -> None:  # noqa: F811
    _skusac_says(wired, BROKEN, DETAIL)
    _skusac_says(wired, BROKEN, ISDOC)

    _skusac_says(wired, HUMAN, DETAIL)

    assert {item: r.status for item, r in _records(wired.db).items()} == {ISDOC: BROKEN}
    assert isinstance(_records(wired.db)[ISDOC], UatCheck)
