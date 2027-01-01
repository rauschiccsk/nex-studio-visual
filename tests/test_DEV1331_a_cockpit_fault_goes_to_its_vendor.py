"""DEV-1331 — a fault of NEX Studio Visual itself, found by the sorting after Tester UAT (group 5), goes to the
cockpit's vendor by itself: kept once per card, rule and version, sent by the Plane-follow loop as the setting
``vendor_report_mode`` says — a ticket in the cockpit's module, a POST to the vendor's intake, or nowhere — and tried
again with a growing wait up to a cap (:mod:`backend.services.vendor_report`).
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from backend.config.settings import settings
from backend.db.models.cockpit_fault import FAILED, PENDING, SENT, CockpitFault
from backend.db.models.skusac import HUMAN, REASON_DATA, REASON_OTHER, UNFINISHED
from backend.db.models.skusac import REASON_TIME as TIME
from backend.db.models.uat_card_decision import BY_AGENT, UatCardDecision
from backend.services import plane_tickets, uat_card_decisions, uat_triage, vendor_report
from backend.services.skusac import runner
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _drive, wired  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import DETAIL, EXPORT
from tests.test_DEV1325_a_removed_card_is_not_carried import _world
from tests.test_DEV1331_the_latest_run_is_sorted import _Ctx, _run
from tests.test_poradca_proposes_a_ticket_and_a_click_founds_it import (  # noqa: F401 — the fixtures are used by name
    NSV_ANSWER,
    _answer,
    plane,
    setup,
)

INTAKE = "https://intake.vendor.test/faults"
VENDORS_PEOPLE = ("Andros Dedo", "Dedo", "ICC", "icc.sk")


def _faults(db) -> list[CockpitFault]:
    return db.query(CockpitFault).order_by(CockpitFault.created_at).all()


def _enqueue(db, version, card: str = DETAIL, kind: str = uat_triage.RULE_OUT_OF_TIME) -> bool:
    return vendor_report.enqueue(
        db,
        kind=kind,
        version_id=version.id,
        card=card,
        title=f"Tester UAT: došiel čas — karta „{card}“",
        body=f"{uat_triage.WHY_OUT_OF_TIME}\n\nKarta: „{card}“",
    )


def _pass(db) -> list[str]:
    return asyncio.run(vendor_report.follow_once(db))


@pytest.fixture
def fake_plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


class _Intake:
    """The vendor's intake as ``httpx.post`` — what it got, and its answer (or the error it raises)."""

    def __init__(self, answer=None):
        self.answer, self.got = answer, []

    def __call__(self, url, **given):
        self.got.append((url, given))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer or httpx.Response(201, json={"id": "F-7"}, request=httpx.Request("POST", url))


@pytest.fixture
def intake(monkeypatch):
    fake = _Intake()
    monkeypatch.setattr(vendor_report.httpx, "post", fake)
    monkeypatch.setattr(settings, "vendor_report_mode", vendor_report.MODE_HTTP)
    monkeypatch.setattr(settings, "vendor_report_url", INTAKE)
    return fake


# --- once -------------------------------------------------------------------------------------------------------------


def test_one_fault_is_kept_once_per_card_kind_and_version(project) -> None:  # noqa: F811
    db, _customer, v020, v030 = _world(project, later_020=None)

    assert _enqueue(db, v030) is True
    assert _enqueue(db, v030, card=f"  {DETAIL.upper()} ") is False, "the same card, spaces and case aside"
    assert _enqueue(db, v030, kind=uat_triage.RULE_REFUSED_WRITE) is True
    assert _enqueue(db, v020) is True

    assert len(_faults(db)) == 3


# --- the ways ---------------------------------------------------------------------------------------------------------


def test_by_default_a_fault_is_a_bug_in_the_cockpits_module_for_its_doer(project, fake_plane) -> None:  # noqa: F811
    db, _customer, _v020, v030 = _world(project, later_020=None)
    _enqueue(db, v030)

    assert settings.vendor_report_mode == vendor_report.MODE_PLANE
    assert _pass(db) == []

    (issue,) = fake_plane.issues.values()
    assert issue["name"] == f"Tester UAT: došiel čas — karta „{DETAIL}“"
    assert {"l-bug", "l-andros"} <= set(issue["labels"]), "Typ: Bug and Zodpovedný: the cockpit's doer"
    assert issue["description_html"].startswith(f"<p>Robí: {settings.cockpit_doer}</p>")
    assert uat_triage.WHY_OUT_OF_TIME in issue["description_html"]
    (module,) = fake_plane.modules
    assert module["name"] == "NEX Studio Visual" and fake_plane.module_issues[module["id"]] == [issue["id"]]
    (fault,) = _faults(db)
    assert (fault.status, fault.vendor_ref, fault.attempts) == (SENT, "DEV-1", 0)

    _pass(db)

    assert len(fake_plane.issues) == 1, "a fault that went goes once"


def test_the_cockpits_doer_is_a_setting(project, fake_plane, monkeypatch) -> None:  # noqa: F811
    db, _customer, _v020, v030 = _world(project, later_020=None)
    monkeypatch.setattr(settings, "cockpit_doer", "Zoltán")
    _enqueue(db, v030)

    _pass(db)

    (issue,) = fake_plane.issues.values()
    assert "l-zoltan" in issue["labels"] and issue["description_html"].startswith("<p>Robí: Zoltán</p>")


def test_the_poradca_gives_a_problem_of_the_cockpit_to_the_same_doer(setup, db_session, monkeypatch) -> None:  # noqa: F811
    *_rest, conversation, client = setup
    monkeypatch.setattr(settings, "cockpit_doer", "Zoltán")
    msg = _answer(db_session, conversation, NSV_ANSWER)

    body = client.get(f"/api/v1/poradca/messages/{msg.id}/plane-ticket").json()

    assert (body["responsible_options"], body["responsible"]) == (["Zoltán"], "Zoltán")


def test_a_vendor_without_our_plane_gets_the_fault_as_json_naming_none_of_our_people(
    project,  # noqa: F811
    intake,
    fake_plane,
    monkeypatch,
) -> None:
    db, _customer, _v020, v030 = _world(project, later_020=None)
    monkeypatch.setattr(settings, "vendor_report_token", "intake-key")
    _enqueue(db, v030)

    assert _pass(db) == []

    ((url, given),) = intake.got
    assert url == INTAKE
    sent = given["json"]
    assert set(sent) == {"fingerprint", "kind", "title", "body", "cockpit_version", "app_version"}
    assert (sent["kind"], sent["app_version"]) == ("out_of_time", "0.3.0")
    assert sent["cockpit_version"] == settings.app_version
    text = json.dumps(sent, ensure_ascii=False)
    assert not [name for name in (*VENDORS_PEOPLE, settings.cockpit_doer) if name in text]
    assert given["headers"] == {"Authorization": "Bearer intake-key"}
    assert fake_plane.requests == [], "not our Plane"
    (fault,) = _faults(db)
    assert (fault.status, fault.vendor_ref) == (SENT, "F-7")


def test_an_intake_without_a_key_gets_no_authorization(project, intake) -> None:  # noqa: F811
    db, _customer, _v020, v030 = _world(project, later_020=None)
    _enqueue(db, v030)

    _pass(db)

    assert intake.got[0][1]["headers"] == {}


def test_none_sends_nothing_and_keeps_the_fault(project, intake, fake_plane, monkeypatch) -> None:  # noqa: F811
    db, _customer, _v020, v030 = _world(project, later_020=None)
    monkeypatch.setattr(settings, "vendor_report_mode", vendor_report.MODE_NONE)
    _enqueue(db, v030)

    assert _pass(db) == []

    assert intake.got == [] and fake_plane.requests == []
    (fault,) = _faults(db)
    assert (fault.status, fault.attempts, fault.last_error) == (PENDING, 0, None)


# --- again, and no more -----------------------------------------------------------------------------------------------


def test_a_failed_attempt_waits_longer_each_time_and_stops_at_the_cap(project, intake, monkeypatch) -> None:  # noqa: F811
    db, _customer, _v020, v030 = _world(project, later_020=None)
    intake.answer = httpx.ConnectError("intake down")
    monkeypatch.setattr(settings, "vendor_report_attempts", 3)
    monkeypatch.setattr(settings, "vendor_report_retry_seconds", 60)
    _enqueue(db, v030)
    (fault,) = _faults(db)
    waits = []

    for attempt in (1, 2):
        before = datetime.now(timezone.utc)
        said = _pass(db)
        assert said == [vendor_report.NOT_SENT.format(title=fault.title, attempts=attempt, error="intake down")]
        assert (fault.status, fault.attempts, fault.last_error) == (PENDING, attempt, "intake down")
        waits.append(round((fault.next_attempt_at - before).total_seconds() / 60))
        assert _pass(db) == [] and len(intake.got) == attempt, "not again before its time"
        fault.next_attempt_at = before - timedelta(seconds=1)
        db.flush()

    assert waits == [1, 2], "the wait doubles"
    assert _pass(db) == [vendor_report.GAVE_UP.format(title=fault.title, attempts=3)]
    assert (fault.status, fault.attempts, fault.next_attempt_at) == (FAILED, 3, None)
    assert _pass(db) == [] and len(intake.got) == 3, "a failed fault is not tried again"


def test_an_intake_without_its_address_fails_the_attempt_and_says_why(project, intake, monkeypatch) -> None:  # noqa: F811
    db, _customer, _v020, v030 = _world(project, later_020=None)
    monkeypatch.setattr(settings, "vendor_report_url", "")
    _enqueue(db, v030)

    _pass(db)

    assert intake.got == [] and _faults(db)[0].last_error == vendor_report.NO_URL


# --- from the sorting -------------------------------------------------------------------------------------------------


def test_a_cockpit_fault_of_a_run_is_kept_for_the_vendor_once_however_often_met(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _, _root, owner, *_more = project
    first = _run(db, customer, v030, [(DETAIL, UNFINISHED, TIME), (EXPORT, HUMAN, REASON_DATA)], hours=1)
    first.started_by = owner.id
    db.flush()

    asyncio.run(uat_card_decisions.settle_run(first.id, lambda: _Ctx(db)))
    again = _run(db, customer, v030, [(DETAIL, UNFINISHED, TIME)], hours=2)
    asyncio.run(uat_card_decisions.settle_run(again.id, lambda: _Ctx(db)))

    (fault,) = _faults(db)
    assert (fault.kind, fault.customer_id, fault.reported_by) == (uat_triage.RULE_OUT_OF_TIME, customer.id, owner.id)
    assert DETAIL in fault.title and "0.2.0" in fault.body and uat_triage.WHY_OUT_OF_TIME in fault.body
    assert f"Tester o karte {DETAIL}." in fault.body, "what Tester said"
    assert customer.name not in fault.body + fault.title, "the installation is not the vendor's business"


def test_the_agents_verdict_goes_to_the_vendor_only_once_a_person_confirms_it(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    run = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_OTHER)])
    verdict = UatCardDecision(
        customer_id=customer.id,
        version_id=v030.id,
        item=EXPORT,
        run_id=run.id,
        group=uat_triage.GROUP_COCKPIT,
        rule=uat_triage.RULE_AGENT,
        why="Tester nevedel stlačiť tlačidlo, ktoré človek stlačí.",
        decided_by=BY_AGENT,
    )
    db.add(verdict)
    db.flush()

    asyncio.run(uat_card_decisions.settle_run(run.id, lambda: _Ctx(db)))
    assert _faults(db) == []

    verdict.confirmed_at = datetime.now(timezone.utc)
    db.flush()
    asyncio.run(uat_card_decisions.settle_run(run.id, lambda: _Ctx(db)))

    (fault,) = _faults(db)
    assert fault.kind == uat_triage.RULE_AGENT and "Tester nevedel stlačiť tlačidlo" in fault.body


def test_a_run_of_tester_uat_that_ran_out_of_its_time_reports_its_cards(wired, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "skusac_run_seconds", -1)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    faults = _faults(wired.db)
    assert faults and {f.kind for f in faults} == {uat_triage.RULE_OUT_OF_TIME}
    assert {f.reported_by for f in faults} == {wired.owner.id}
