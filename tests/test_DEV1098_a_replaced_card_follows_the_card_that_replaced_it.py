"""DEV-1098 — a card a newer version replaced („Nahrádza:“, DEV-750) follows the card that replaced it: once that card
works at the customer — as the UAT page shows it, a record of another customer counting for a change the same for
all (DEV-634) — the replaced card is done and leaves, like a carried card that is green (DEV-995); until then it waits
and names the card that replaced it.

30.12.2026, NEX Finance 0.7.1 at MÁGERSTAV: cards 13 „Sprievodca a skúšobný e-mail“ (0.6.0) and 14 „Obrátené poradie
dátumov v Archíve“ (0.7.0) went on waiting „nahradená zmenou … — skúša sa tá“ although Tester had found the cards of
0.7.1 that replaced them working; the acceptance would have recorded „Otestované 10 z 14. Čaká: …“. The Director:
„súhlasím“.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.uat_check import BROKEN, POSTPONED, TESTED, UatCheck
from backend.db.models.versions import Version
from backend.services import uat_checks
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV727_a_change_tried_at_the_deployment import _get
from tests.test_DEV750_cards_waiting_for_a_day_or_replaced import CLOSING, NEW, OLD, THEME, _world

WAITS_FOR_ITS_DAY = uat_checks.WAITS_FROM.format(day="1. 1. 2027")
REPLACED = uat_checks.REPLACED.format(title=NEW, version="0.3.0")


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


def test_once_the_card_that_replaced_it_works_here_the_replaced_card_is_done(client, project, monkeypatch):  # noqa: F811
    db, customer = _setup(project, monkeypatch)
    _record(db, customer, TESTED)

    found = _get(client, customer)

    assert found["items"] == [CLOSING, THEME]
    assert found["waiting"] == {CLOSING: WAITS_FOR_ITS_DAY}
    assert found["replaced_by"] == {}
    assert (found["total"], found["untested"]) == (2, [THEME])


def test_the_replaced_card_waits_and_names_the_card_while_that_one_does_not_work(client, project, monkeypatch):  # noqa: F811
    db, customer = _setup(project, monkeypatch)
    _record(db, customer, BROKEN, note="Nefunguje.")

    found = _get(client, customer)

    assert found["items"] == [OLD, CLOSING, THEME]
    assert found["waiting"] == {OLD: REPLACED, CLOSING: WAITS_FOR_ITS_DAY}
    assert found["replaced_by"] == {OLD: NEW}


def test_a_replaced_card_waits_and_names_the_card_that_replaced_it_before_it_is_tried(client, project, monkeypatch):  # noqa: F811
    db, customer = _setup(project, monkeypatch)
    _record(db, customer, POSTPONED, note="Čaká na rozvrh.")

    found = _get(client, customer)

    assert found["items"] == [OLD, CLOSING, THEME]
    assert found["waiting"][OLD] == REPLACED
    assert found["replaced_by"] == {OLD: NEW}


def test_a_replacement_postponed_here_and_working_elsewhere_counts_as_on_the_page(client, project, monkeypatch):  # noqa: F811
    db, customer = _setup(project, monkeypatch)
    other = Customer(project_id=customer.project_id, name="ICC s.r.o.", slug="icc")
    db.add(other)
    db.flush()
    _record(db, customer, POSTPONED, note="Čaká na rozvrh.")
    _record(db, other, TESTED)

    found = _get(client, customer)

    assert OLD not in found["items"]
    assert found["replaced_by"] == {}
