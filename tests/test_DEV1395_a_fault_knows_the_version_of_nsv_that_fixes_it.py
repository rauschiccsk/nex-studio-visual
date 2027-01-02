"""DEV-1395 — a fault of NEX Studio Visual knows the version of NEX Studio Visual that fixes it: its ticket carries the
label „Verzia: NEX Studio Visual X.Y.Z“ (the label of every ticket of a version, DEV-935) from the moment work on it
starts; the Plane-follow loop reads it, and once this cockpit runs that version the card on the UAT page says it is
fixed and the label goes, as an application's does at its PROD deploy.

02.01.2027 the Director: „…chcel by som, aby tiket na chybu NSV by sa zmenil v momente, keď už začneš pracovať nad
daným tiketom s informáciou, v ktorej verzie bude problém odstránený, taktiež zmeniť kartu, keď nová verzia bude
vydaná.“ — „Implementuj balík tiketov kokpitu.“
"""

# ruff: noqa: F401, F811 — pytest fixtures are imported and used by name
from __future__ import annotations

import asyncio

import pytest

from backend.api.routes import skusac as skusac_routes
from backend.config.settings import settings
from backend.db.models.cockpit_fault import CockpitFault
from backend.db.models.customers import Customer
from backend.db.models.skusac import DONE, HUMAN, REASON_DATA, REASON_TESTER, SkusacResult, SkusacRun
from backend.services import plane_tickets, uat_triage, vendor_report, version_labels
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project
from tests.test_DEV935_a_ticket_carries_the_label_of_its_version import left_behind, plane, setup

CARD = "Moje farnosti ukážu farnosti, o ktorých rozhoduje vedenie"
DATA_CARD = "Zápis krstu"
FIX_LABEL = "Verzia: NEX Studio Visual 6.20.0"


@pytest.fixture
def fake_plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    monkeypatch.setattr(plane_tickets, "background_gateway", lambda: gateway_for(fake))
    monkeypatch.setattr(vendor_report, "_fix_read_at", None)
    monkeypatch.setattr(settings, "app_version", "6.19.0")
    return fake


def _sent(project, card: str = CARD, kind: str = uat_triage.RULE_TESTER_LIMIT):
    db, _root, _owner, version, *_rest = project
    vendor_report.enqueue(
        db,
        kind=kind,
        version_id=version.id,
        card=card,
        title=f"Tester UAT: nástroj Testera kartu neurobí — karta „{card}“",
        body=f"Karta: „{card}“",
    )
    db.flush()
    asyncio.run(vendor_report.follow_once(db))
    return db, version


def _label(fake: FakePlane, ticket: str, name: str) -> None:
    """Dedo starts the work: the ticket carries the version's label (the group „Verzia“ founded when missing)."""
    group = next((lab for lab in fake.labels if lab["name"] == "Verzia"), None)
    if group is None:
        group = {"id": "l-verzia", "name": "Verzia", "parent": None}
        fake.labels.append(group)
    label = next((lab for lab in fake.labels if lab["name"] == name), None)
    if label is None:
        label = {"id": f"l-{len(fake.labels) + 1}", "name": name, "parent": group["id"]}
        fake.labels.append(label)
    issue = next(i for i in fake.issues.values() if f"DEV-{i['sequence_id']}" == ticket)
    issue["labels"] = [*issue.get("labels", []), label["id"]]


def _fixes(db) -> list[str]:
    return asyncio.run(vendor_report.follow_fixes_once(db))


def _fault(db) -> CockpitFault:
    (fault,) = db.query(CockpitFault).all()
    db.refresh(fault)
    return fault


# -- the ticket says it ------------------------------------------------------------------------------------------------


def test_the_version_is_the_label_of_nsv_the_highest_of_them() -> None:
    assert vendor_report.fix_version_of(["Typ: Bug", FIX_LABEL, "Zodpovedný: Andros Dedo"]) == "6.20.0"
    assert vendor_report.fix_version_of(["Verzia: NEX Studio Visual 6.9.0", "Verzia: NEX Studio Visual 6.10.0"]) == (
        "6.10.0"
    ), "compared as numbers"
    assert vendor_report.fix_version_of(["Verzia: NEX Team Calendar 0.5.2", "Verzia: NEX Studio Visual"]) is None
    assert vendor_report.fix_version_of(["Verzia:  NEX Studio  Visual 6.20.0"]) == "6.20.0", "spaces aside"


def test_released_is_this_cockpit_running_the_version_or_a_later_one() -> None:
    assert [vendor_report.released("6.20.0", running) for running in ("6.19.0", "6.20.0", "6.21.0", "7.0.0")] == [
        False,
        True,
        True,
        True,
    ]


def test_the_loop_reads_the_version_from_the_ticket_and_the_card_changes_when_it_runs(project, fake_plane) -> None:
    db, _version = _sent(project)
    assert _fixes(db) == []
    assert (_fault(db).fix_version, _fault(db).fix_released_at) == (None, None), "no label yet — no version"

    _label(fake_plane, "DEV-1", FIX_LABEL)
    vendor_report._fix_read_at = None
    assert _fixes(db) == []
    assert (_fault(db).fix_version, _fault(db).fix_released_at) == ("6.20.0", None)
    assert any(lab["name"] == FIX_LABEL for lab in fake_plane.labels), "the label stays until the version runs"

    settings.app_version = "6.20.0"
    fake_plane.requests.clear()
    assert _fixes(db) == []
    assert _fault(db).fix_released_at is not None
    assert not any(lab["name"] == FIX_LABEL for lab in fake_plane.labels), "the version runs — its label goes"
    assert not any("modules/" in str(r.url) and "issues" in str(r.url) for r in fake_plane.requests), (
        "known already and read within the interval — the tickets are not listed again"
    )

    fake_plane.requests.clear()
    vendor_report._fix_read_at = None
    assert _fixes(db) == [] and fake_plane.requests == [], "a fixed fault is never read again"


def test_the_tickets_are_read_once_per_interval(project, fake_plane) -> None:
    db, _version = _sent(project)
    _fixes(db)
    _label(fake_plane, "DEV-1", FIX_LABEL)

    _fixes(db)

    assert _fault(db).fix_version is None, "read a moment ago — Plane is spared until the interval passes"
    vendor_report._fix_read_at -= settings.vendor_fix_read_seconds
    _fixes(db)
    assert _fault(db).fix_version == "6.20.0"


def test_a_later_label_moves_the_fix_to_a_later_version(project, fake_plane) -> None:
    db, _version = _sent(project)
    _label(fake_plane, "DEV-1", FIX_LABEL)
    _fixes(db)
    issue = next(iter(fake_plane.issues.values()))
    issue["labels"] = [
        lab for lab in issue["labels"] if lab != next(x["id"] for x in fake_plane.labels if x["name"] == FIX_LABEL)
    ]
    _label(fake_plane, "DEV-1", "Verzia: NEX Studio Visual 6.21.0")
    settings.app_version = "6.20.0"
    vendor_report._fix_read_at = None

    _fixes(db)

    assert (_fault(db).fix_version, _fault(db).fix_released_at) == ("6.21.0", None)


def test_plane_failing_is_a_sentence_and_the_fault_waits(project, fake_plane) -> None:
    db, _version = _sent(project)
    fake_plane.status = 503

    warnings = _fixes(db)

    assert len(warnings) == 1 and warnings[0].startswith(
        "Verzia opravy chýb NEX Studio Visual sa z Plane neprečítala: "
    )
    assert (_fault(db).fix_version, _fault(db).fix_released_at) == (None, None)


def test_an_installation_reporting_elsewhere_reads_nothing(project, fake_plane, monkeypatch) -> None:
    db, _version = _sent(project)
    monkeypatch.setattr(settings, "vendor_report_mode", vendor_report.MODE_HTTP)
    fake_plane.requests.clear()

    assert _fixes(db) == [] and fake_plane.requests == []


# -- the card says it --------------------------------------------------------------------------------------------------


def _run(db, version, results: list[tuple[str, str, str | None]]) -> SkusacRun:
    customer = Customer(project_id=version.project_id, name="Farnosť", slug="farnost")
    db.add(customer)
    db.flush()
    run = SkusacRun(customer_id=customer.id, version_id=version.id, status=DONE, cards=[r[0] for r in results])
    db.add(run)
    db.flush()
    for card, outcome, reason in results:
        db.add(SkusacResult(run_id=run.id, item=card, outcome=outcome, said="…", reason=reason))
    db.flush()
    return run


def _fix_of(read, card: str):
    return next(r.cockpit_fix for r in read.results if r.item == card)


def test_the_card_of_the_run_carries_the_version_and_whether_it_runs(project, fake_plane) -> None:
    db, version = _sent(project)
    run = _run(
        db, version, [(CARD, HUMAN, REASON_TESTER), (DATA_CARD, HUMAN, REASON_DATA), ("Prehľad", "tested", None)]
    )

    assert _fix_of(skusac_routes.run_read(db, run), CARD) is None, "no version yet"

    _label(fake_plane, "DEV-1", FIX_LABEL)
    vendor_report._fix_read_at = None
    _fixes(db)
    read = skusac_routes.run_read(db, run)
    assert _fix_of(read, CARD).model_dump() == {"version": "6.20.0", "released": False}
    assert _fix_of(read, DATA_CARD) is None and _fix_of(read, "Prehľad") is None, "only a card for the cockpit"

    settings.app_version = "6.20.0"
    _fixes(db)
    assert _fix_of(skusac_routes.run_read(db, run), CARD).model_dump() == {"version": "6.20.0", "released": True}


def test_a_card_of_another_version_of_the_app_is_not_fixed_by_this_fault(project, fake_plane) -> None:
    db, version = _sent(project)
    _label(fake_plane, "DEV-1", FIX_LABEL)
    _fixes(db)

    assert vendor_report.fixes_of_cards(db, version.id, [CARD, DATA_CARD]).keys() == {CARD}
    assert vendor_report.fixes_of_cards(db, version.project_id, [CARD]) == {}, "another version's id"
    assert vendor_report.fixes_of_cards(db, version.id, []) == {}


# -- the sync of the projects' labels leaves it ------------------------------------------------------------------------


def test_the_sync_of_the_projects_version_labels_leaves_the_label_of_nsv(db_session, plane, left_behind) -> None:
    """The label of a version of NEX Studio Visual is of no project's version: the sync (DEV-935) would have deleted
    it as left behind, and the card would never learn its fix."""
    plane.labels.append({"id": "l-nsv", "name": FIX_LABEL, "parent": "l-group"})

    plan = version_labels.plan_sync(db_session, plane_tickets.gateway())

    assert plan.deletes == (f"Verzia: {left_behind.name} 1.0.0",)
    assert version_labels.cockpits_own(FIX_LABEL) and not version_labels.cockpits_own(
        "Verzia: NEX Studio Visualize 1.0"
    )
    assert not version_labels.cockpits_own("Verzia: NEX Studio Visual beta")
