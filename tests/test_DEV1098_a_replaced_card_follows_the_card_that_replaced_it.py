"""DEV-1098, changed by DEV-1124 — a card a newer version replaced („Nahrádza:“, DEV-750) leaves the list of cards to
try entirely, whatever the card that replaced it shows: it is never tried, so it neither waits nor counts.

30.12.2026, NEX Finance 0.7.1 at MÁGERSTAV (DEV-1098): cards 13 and 14 went on waiting „nahradená zmenou … — skúša sa
tá“ although Tester had found the cards of 0.7.1 that replaced them working; DEV-1098 let such a card wait until the
card that replaced it was green. 30.12.2026, NEX DualBook 0.8.3 at ICC s.r.o. (DEV-1124): 25 replaced cards still stood
yellow „Teraz sa nedá“, which nobody tries and nobody can do anything with. The Director: „Ak neskúšajú a ani sa nedá
potom aký zmyseľ je v tom, že dávame ich do zoznamu?“ — on the proposal: „Súhlasím“.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.uat_check import BROKEN, POSTPONED, TESTED, UatCheck
from backend.db.models.versions import Version
from backend.services import uat_checks
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV727_a_change_tried_at_the_deployment import _get
from tests.test_DEV750_cards_waiting_for_a_day_or_replaced import CLOSING, NEW, THEME, _world

WAITS_FOR_ITS_DAY = uat_checks.WAITS_FROM.format(day="1. 1. 2027")


def _newer(db, customer):
    return db.execute(
        select(Version).where(Version.project_id == customer.project_id, Version.version_number == "0.3.0")
    ).scalar_one()


def _record(db, customer, status, note=None):
    db.add(UatCheck(customer_id=customer.id, version_id=_newer(db, customer).id, item=NEW, status=status, note=note))
    db.flush()


def _setup(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uat_checks, "today", lambda: date(2026, 12, 30))
    return _world(project)


@pytest.mark.parametrize(
    "replacement",
    [None, TESTED, (BROKEN, "Nefunguje."), (POSTPONED, "Čaká na rozvrh.")],
    ids=["not-tried", "works", "broken", "postponed"],
)
def test_the_replaced_card_leaves_the_list_whatever_the_card_that_replaced_it_shows(
    client,
    project,  # noqa: F811
    monkeypatch,
    replacement,
):
    db, customer = _setup(project, monkeypatch)
    if replacement is not None:
        status, note = replacement if isinstance(replacement, tuple) else (replacement, None)
        _record(db, customer, status, note=note)

    found = _get(client, customer)

    assert found["items"] == [CLOSING, THEME]
    assert found["waiting"] == {CLOSING: WAITS_FOR_ITS_DAY}
    assert (found["total"], found["untested"]) == (2, [THEME])


def test_a_replacement_postponed_here_and_working_elsewhere_changes_nothing_either(client, project, monkeypatch):  # noqa: F811
    db, customer = _setup(project, monkeypatch)
    other = Customer(project_id=customer.project_id, name="ICC s.r.o.", slug="icc")
    db.add(other)
    db.flush()
    _record(db, customer, POSTPONED, note="Čaká na rozvrh.")
    _record(db, other, TESTED)

    found = _get(client, customer)

    assert found["items"] == [CLOSING, THEME]
