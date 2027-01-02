"""DEV-1388 — Dedo's bell rings for a fault of NEX Studio Visual too, not only for an agent's question.

02.01.2027: a card Tester cannot do with its own tool became a fault the cockpit sends to its vendor — on this
installation a Bug in DEV for Andros Dedo (``vendor_report_mode`` = plane_module, ``cockpit_doer``) — but the bell rang
only for an agent's question (``backend/services/poradca/tools.py``); four such tickets were made that morning and Dedo
learned of them only when he looked. Director: „Súhlasím, založ tiket…“ and „Implementuj balík tiketov kokpitu.“
"""

# ruff: noqa: F401, F811 — pytest fixtures are imported and used by name
from __future__ import annotations

import asyncio
import threading
import uuid

import pytest

from backend.config.settings import settings
from backend.db.models.cockpit_fault import FAILED, SENT, CockpitFault
from backend.db.models.projects import Project
from backend.services import dedo_bell, plane_tickets, uat_triage, vendor_report
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project
from tests.test_DEV767_the_bell_tells_dedo_at_once import (
    _frames_until_listening,
    _listen,
    dedo_token,
    published,
)

CARD = "Moje farnosti ukážu farnosti, o ktorých rozhoduje vedenie"
TITLE = f"Tester UAT: nástroj Testera kartu neurobí — karta „{CARD}“"


@pytest.fixture
def rings(monkeypatch) -> list[None]:
    heard: list[None] = []
    monkeypatch.setattr(dedo_bell.bell, "ring", lambda: heard.append(None))
    return heard


@pytest.fixture
def fake_plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


def _fault(project, card: str = CARD) -> tuple:
    db, _root, _owner, version, *_rest = project
    vendor_report.enqueue(
        db,
        kind=uat_triage.RULE_TESTER_LIMIT,
        version_id=version.id,
        card=card,
        title=f"Tester UAT: nástroj Testera kartu neurobí — karta „{card}“",
        body=f"Karta: „{card}“",
    )
    db.flush()
    return db, version


def _pass(db) -> list[str]:
    return asyncio.run(vendor_report.follow_once(db))


def _within(ws, seconds: float = 10.0) -> dict:
    """The next frame, or a failure after *seconds* — a bell that does not ring fails the test, not hangs it."""
    got: list[dict] = []
    reader = threading.Thread(target=lambda: got.append(ws.receive_json()), daemon=True)
    reader.start()
    reader.join(seconds)
    assert got, f"the bell said nothing in {seconds:g} s"
    return got[0]


# -- the ring ---------------------------------------------------------------------------------------------------------


def test_a_fault_sent_to_dedos_plane_rings_once_and_is_his(project, fake_plane, rings) -> None:
    db, version = _fault(project)

    assert _pass(db) == []
    assert rings == [None], "rung once, for the pass that made the ticket"
    (fault,) = vendor_report.for_dedo(db)
    name = db.get(Project, version.project_id).name
    assert vendor_report.dedo_said(db, fault) == {
        "id": str(fault.id),
        "ticket": "DEV-1",
        "where": f"{name} {version.version_number}",
        "title": TITLE,
    }

    assert _pass(db) == [] and rings == [None], "a pass with nothing to send does not ring"


def test_a_fault_plane_refused_does_not_ring(project, monkeypatch, rings) -> None:
    db, _version = _fault(project)

    def refused():
        raise RuntimeError("Plane neodpovedá")

    monkeypatch.setattr(plane_tickets, "gateway", refused)
    monkeypatch.setattr(settings, "vendor_report_attempts", 1)

    assert _pass(db) != []
    assert rings == [] and vendor_report.for_dedo(db) == []
    assert db.query(CockpitFault).one().status == FAILED


@pytest.mark.parametrize(
    "setting", [("vendor_report_mode", vendor_report.MODE_HTTP), ("cockpit_doer", "")], ids=["http", "no-doer"]
)
def test_an_installation_without_dedo_has_no_fault_for_him(project, fake_plane, monkeypatch, rings, setting) -> None:
    db, _version = _fault(project)
    _pass(db)
    rings.clear()
    fault = db.query(CockpitFault).one()
    assert fault.status == SENT

    monkeypatch.setattr(settings, *setting)

    assert vendor_report.for_dedo(db) == []
    assert vendor_report.got_by_dedo(db, [fault.id]) == [] and fault.dedo_got_at is None


def test_the_intake_of_the_vendor_does_not_ring(project, monkeypatch, rings) -> None:
    """A customer's installation sends its faults to its vendor's intake — it has no Dedo, nothing rings."""
    db, _version = _fault(project)
    monkeypatch.setattr(settings, "vendor_report_mode", vendor_report.MODE_HTTP)
    monkeypatch.setattr(settings, "vendor_report_url", "https://intake.vendor.test/faults")

    class _Sent:
        status_code = 201

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"id": "F-7"}

    monkeypatch.setattr(vendor_report.httpx, "post", lambda url, **given: _Sent())

    assert _pass(db) == []
    assert db.query(CockpitFault).one().status == SENT
    assert rings == []


def test_only_a_fault_dedo_has_not_got_is_noted_and_only_once(project, fake_plane, rings) -> None:
    db, _version = _fault(project)
    _fault(project, card="Web na telefóne má nízke riadky")
    _pass(db)
    first, second = vendor_report.for_dedo(db)

    assert vendor_report.got_by_dedo(db, [first.id, uuid.uuid4()]) == [first.id], "an id it does not know is ignored"
    assert first.dedo_got_at is not None
    assert vendor_report.got_by_dedo(db, [first.id]) == [], "got already"
    assert vendor_report.for_dedo(db) == [second]


# -- the bell brings it -----------------------------------------------------------------------------------------------


def test_a_fault_made_while_dedo_was_away_comes_when_he_connects(
    client,
    project,
    fake_plane,
    dedo_token,
    published,
) -> None:
    db, version = _fault(project)
    _pass(db)
    (fault,) = vendor_report.for_dedo(db)
    name = db.get(Project, version.project_id).name

    with _listen(client) as ws:
        frames = _frames_until_listening(ws)
        assert frames == [
            {
                "type": "faults",
                "faults": [
                    {
                        "id": str(fault.id),
                        "ticket": "DEV-1",
                        "where": f"{name} {version.version_number}",
                        "title": TITLE,
                    }
                ],
            }
        ]
        ws.send_json({"type": "seen", "ids": [], "faults": [str(fault.id)]})
        assert ws.receive_json() == {"type": "noted", "ids": [], "faults": [str(fault.id)]}

    db.refresh(fault)
    assert fault.dedo_got_at is not None
    with _listen(client) as ws:
        assert _frames_until_listening(ws) == [], "a fault Dedo got never rings again"


def test_a_fault_sent_while_dedo_listens_rings_at_once(client, project, fake_plane, dedo_token, published) -> None:
    db, _version = _fault(project)

    with _listen(client) as ws:
        assert _frames_until_listening(ws) == []
        _pass(db)  # the real bell rings here
        frame = _within(ws)

    assert frame["type"] == "faults" and [f["title"] for f in frame["faults"]] == [TITLE]


def test_a_fault_the_bell_brought_but_dedo_did_not_confirm_comes_again(
    client,
    project,
    fake_plane,
    dedo_token,
    published,
) -> None:
    db, _version = _fault(project)
    _pass(db)

    with _listen(client) as ws:
        assert [f["type"] for f in _frames_until_listening(ws)] == ["faults"]
    with _listen(client) as ws:
        assert [f["type"] for f in _frames_until_listening(ws)] == ["faults"]
