"""DEV-1097 — a postponement the Manažér made before a newer version came to the customer's UAT is the carried card's
history, as its other earlier records are (DEV-995): the card is tried again, and Tester's result — or a UAT tester's —
goes in its place. A postponement made since stands.

30.12.2026, NEX Finance 0.7.1 at MÁGERSTAV: card 12 „Začiatok evidencie sa nastaví sám podľa NEX DualBook“, carried from
0.2.0, which the Manažér had postponed on 9.12. („Čaká na NEX DualBook 0.5.0 v UAT“). The run tried it and found it
working, but the record took every postponement for the Manažér's standing decision and dropped the result — the card
stayed „Neotestovaná“ on the UAT page and in the acceptance. The Director: „súhlasím“.
"""

from __future__ import annotations

from sqlalchemy import select

from backend.db.models.skusac import TESTED as SKUSAC_TESTED
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import POSTPONED, TESTED, UatCheck
from backend.services import uat_checks, uat_guide
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import (
    AFTER,
    BEFORE,
    DETAIL,
    EXPORT,
    ISDOC,
    _get,
    _record,
    _world,
)

WHY = "Čaká na NEX DualBook 0.5.0 v UAT."
FOUND = "Kód z ISDOC je pri položke."


def _tester_found(db, customer, version_on_uat, origin, item=ISDOC):
    """A run on the version on UAT tried *item* and found it working; its result goes where the card came from."""
    run = SkusacRun(customer_id=customer.id, version_id=version_on_uat.id, status="running", cards=[item], steps=[])
    db.add(run)
    db.flush()
    result = SkusacResult(run_id=run.id, item=item, outcome=SKUSAC_TESTED, said=FOUND)
    db.add(result)
    db.flush()
    runner._into_uat(db, run.id, result, uat_guide.Section(title=item), origin.id)
    return result


def _records(db):
    return [
        tuple(r)
        for r in db.execute(select(UatCheck.version_id, UatCheck.item, UatCheck.status, UatCheck.note)).all()
        if r.item != DETAIL
    ]


def test_tester_s_result_takes_the_place_of_a_postponement_from_before_the_newer_version(client, project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    _record(db, customer, v020, ISDOC, POSTPONED, BEFORE, note=WHY)
    assert ISDOC in [s.title for s in runner.cards_to_try(db, customer, v030).sections]

    result = _tester_found(db, customer, v030, v020)

    assert _records(db) == [(v020.id, ISDOC, TESTED, FOUND)]
    found = _get(client, customer, "0.2.0")
    assert [(c["item"], c["status"], c["skusac_result_id"]) for c in found["checks"]] == [
        (ISDOC, TESTED, str(result.id))
    ]
    assert (found["tested"], found["total"], found["untested"]) == (1, 1, [])


def test_a_postponement_made_since_the_newer_version_came_stands(project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    _record(db, customer, v020, ISDOC, POSTPONED, AFTER, note=WHY)

    _tester_found(db, customer, v030, v020)

    assert _records(db) == [(v020.id, ISDOC, POSTPONED, WHY)]


def test_a_postponement_of_the_version_on_uat_stands_whenever_it_was_made(project):  # noqa: F811
    db, customer, _v020, v030 = _world(project)
    _record(db, customer, v030, EXPORT, POSTPONED, BEFORE, note=WHY)

    _tester_found(db, customer, v030, v030, item=EXPORT)

    assert _records(db) == [(v030.id, EXPORT, POSTPONED, WHY)]


def test_a_uat_tester_records_over_a_postponement_from_before_the_newer_version_only(project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _record(db, customer, v020, ISDOC, POSTPONED, BEFORE, note=WHY)
    _record(db, customer, v020, DETAIL, POSTPONED, AFTER, note=WHY)
    _record(db, customer, v030, EXPORT, POSTPONED, BEFORE, note=WHY)

    def refusal(version, item):
        return uat_checks.tester_refusal(db, customer.id, version, item, TESTED, customer.id)

    assert refusal(v020, ISDOC) is None
    assert refusal(v020, DETAIL) == uat_checks.TESTER_OVER_POSTPONED
    assert refusal(v030, EXPORT) == uat_checks.TESTER_OVER_POSTPONED
