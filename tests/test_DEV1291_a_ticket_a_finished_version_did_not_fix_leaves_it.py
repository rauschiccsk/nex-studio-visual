"""DEV-1291 — a ticket a finished version did not fix leaves the version: Tester UAT (or a person) found its card not
working again on a UAT that carries the version, so the ticket goes back to Todo, is offered for a new version, and no
PROD deploy closes it.

31.12.2026 NEX Knowledge: 1.6.1 was to fix DEV-881. Tester UAT found its card broken on 1.6.2 twice and wrote both
results to the same ticket — which stayed the finished version's: „Nová verzia“ did not offer it and the PROD deploy of
1.6.2 would have closed it.

The world (:func:`tests.test_DEV1119_the_uat_ticket_names_the_version_tried.world`): MÁGERSTAV accepted 0.1.1, its UAT
carries the finished 0.2.0 and runs the finished 0.3.0; Tester tries 0.3.0.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from backend.core.local_time import local_time
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import HUMAN, REASON_DATA, SkusacResult, SkusacRun
from backend.db.models.uat_check import TICKET_BROKEN, TICKET_PREPARATION, UatTicket
from backend.db.models.version_tickets import UnfixedTicket, VersionTicket
from backend.db.models.versions import Version
from backend.services import uat_guide, unfixed_tickets, version_labels, version_tickets
from backend.services.skusac import runner
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import EXPORT, ISDOC
from tests.test_DEV1119_the_uat_ticket_names_the_version_tried import world  # noqa: F401 — used by name

FOUND_BROKEN = (
    "Verzia v0.3.0 projektu {project}, do ktorej bol tiket zaradený, ho nevyriešila: Tester UAT našiel kartu "
    "„Objednávkový kód z ISDOC“ u zákazníka MÁGERSTAV vo verzii 0.3.0 {when} znova nefunkčnú. Tiket je z verzie "
    "v0.3.0 vyradený a čaká na ďalšiu verziu — nasadenie do PROD ho nezatvorí."
)


def _run(db, customer, version, owner_id) -> SkusacRun:
    run = SkusacRun(
        customer_id=customer.id, version_id=version.id, status="running", cards=[], steps=[], started_by=owner_id
    )
    db.add(run)
    db.flush()
    return run


def _broken(db, run, item: str, origin) -> SkusacResult:
    row = SkusacResult(run_id=run.id, item=item, outcome=SKUSAC_BROKEN, said="Tlačidlo nereaguje.", quote="Chyba")
    db.add(row)
    db.flush()
    runner._into_uat(db, run.id, row, uat_guide.Section(title=item, steps=["Otvor položku."]), origin.id)
    return row


def _lacking(db, run, item: str, origin) -> SkusacResult:
    row = SkusacResult(run_id=run.id, item=item, outcome=HUMAN, said="V UAT chýba faktúra.", reason=REASON_DATA)
    db.add(row)
    db.flush()
    runner._into_uat(db, run.id, row, uat_guide.Section(title=item, steps=["Otvor položku."]), origin.id)
    return row


def _into(db, version, issue: dict, identifier: str) -> VersionTicket:
    link = VersionTicket(
        version_id=version.id, plane_issue_id=issue["id"], plane_identifier=identifier, title=issue["name"], text=""
    )
    db.add(link)
    db.flush()
    return link


def _unfinished(db, project_id, number: str) -> Version:
    version = Version(project_id=project_id, version_number=number, name=number, status="active")
    db.add(version)
    db.flush()
    return version


def _filed(db, run, fake, item=ISDOC, origin=None):
    """Tester files the ticket of a broken card — the one the next version is to fix."""
    first = _broken(db, run, item, origin)
    issue = next(i for i in fake.issues.values() if i["name"] == f"Nefunguje v UAT: {item}")
    return first.ticket, issue


def _follow(db, fake: FakePlane) -> list[str]:
    told, warnings = unfixed_tickets.follow(lambda: gateway_for(fake), unfixed_tickets.due(db))
    unfixed_tickets.mark_told(db, told)
    return warnings


def _comments(fake: FakePlane, issue: dict) -> list[str]:
    return [c["comment_html"] for c in fake.comments.get(issue["id"], [])]


@pytest.fixture
def filed(world):  # noqa: F811
    """The broken card ISDOC (carried from 0.2.0) has its ticket; the ticket went into 0.3.0, which UAT runs now."""
    db, customer, v020, v030, run, fake = world
    identifier, issue = _filed(db, run, fake, origin=v020)
    _into(db, v030, issue, identifier)
    project_row = db.get(Project, customer.project_id)
    version_labels.put_on(gateway_for(fake), issue["id"], version_labels.label_of(project_row.name, "0.3.0"))
    return db, customer, v020, v030, run, fake, identifier, issue, project_row


# --- the ticket leaves the finished version ---------------------------------------------------------------------------


def test_a_card_broken_again_takes_its_ticket_out_of_the_finished_version_that_did_not_fix_it(filed) -> None:
    db, customer, v020, v030, run, fake, identifier, issue, project_row = filed

    again = _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)

    assert again.ticket == identifier, "the result names the ticket it reports — no new one"
    assert len(fake.issues) == 1
    assert version_tickets.of_issue(db, issue["id"]) is None, "the ticket left the version"
    record = db.execute(select(UnfixedTicket)).scalar_one()
    assert (record.version_id, record.plane_identifier, record.customer_id, record.tried_version_id) == (
        v030.id,
        identifier,
        customer.id,
        v030.id,
    )
    assert (record.item, record.kind, record.found_by, record.told_at) == (ISDOC, TICKET_BROKEN, "Tester UAT", None)
    # Offered for a new version again; no PROD deploy closes it.
    assert issue["id"] not in version_tickets.versions_of_project(db, customer.project_id)
    assert version_tickets.deployed_tickets(db, v030.id) == []
    assert version_tickets.older_open(db, v020, lambda _db, _id: ("c0ffee", "commit")) == []


def test_plane_hears_which_version_did_not_fix_it_the_ticket_goes_back_to_todo_without_the_versions_label(
    filed,
) -> None:
    db, customer, v020, v030, run, fake, _identifier, issue, project_row = filed
    _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)
    record = db.execute(select(UnfixedTicket)).scalar_one()
    when = local_time(record.created_at).strftime("%d.%m.%Y o %H:%M")

    assert _follow(db, fake) == []

    assert _comments(fake, issue)[-1] == f"<p>{FOUND_BROKEN.format(project=project_row.name, when=when)}</p>"
    assert issue["state"] == "s-todo"
    label = version_labels.label_of(project_row.name, "0.3.0")
    assert all(lab["name"] != label for lab in fake.labels), "no ticket of 0.3.0 is left — its label goes away"
    assert record.told_at is not None
    assert unfixed_tickets.due(db) == [], "told once"


def test_the_versions_label_comes_off_the_ticket_and_stays_for_its_other_tickets(filed) -> None:
    db, customer, v020, v030, run, fake, identifier, issue, project_row = filed
    other = {"id": "i-other", "sequence_id": 90, "name": "Iná zmena verzie 0.3.0", "state": "s-review", "labels": []}
    fake.issues["i-other"] = other
    _into(db, v030, other, "DEV-90")
    _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)

    _follow(db, fake)

    label = version_labels.label_of(project_row.name, "0.3.0")
    label_id = next(lab["id"] for lab in fake.labels if lab["name"] == label)
    assert label_id not in issue["labels"], "the ticket that left does not carry the version's label"
    assert other["state"] == "s-review", "the version's other ticket is not touched"


def test_the_ticket_that_left_goes_into_a_new_version(filed) -> None:
    db, customer, v020, v030, run, fake, identifier, issue, project_row = filed
    _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)
    _follow(db, fake)
    v031 = _unfinished(db, customer.project_id, "0.3.1")
    fake.module_issues.setdefault("m1", [])
    if issue["id"] not in fake.module_issues["m1"]:
        fake.module_issues["m1"].append(issue["id"])

    link, _warning = version_tickets.assign(
        db, gateway_for(fake), project_row, v031, issue["id"], db.get(User, run.started_by)
    )

    assert (link.version_id, link.plane_identifier) == (v031.id, identifier)
    assert issue["state"] == "s-ip"


def test_a_ticket_put_into_a_new_version_before_plane_heard_keeps_its_column(filed) -> None:
    db, customer, v020, v030, run, fake, identifier, issue, _project_row = filed
    _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)
    v031 = _unfinished(db, customer.project_id, "0.3.1")
    _into(db, v031, issue, identifier)
    issue["state"] = "s-ip"

    _follow(db, fake)

    assert issue["state"] == "s-ip", "the Manažér's move stands"
    assert "ho nevyriešila" in _comments(fake, issue)[-1], "the history is in the ticket"


def test_a_preparation_ticket_whose_card_still_lacks_it_leaves_the_finished_version(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    first = _lacking(db, run, EXPORT, v030)
    issue = next(iter(fake.issues.values()))
    _into(db, v030, issue, first.ticket)

    again = _lacking(db, _run(db, customer, v030, run.started_by), EXPORT, v030)

    assert again.ticket == first.ticket and len(fake.issues) == 1
    assert version_tickets.of_issue(db, issue["id"]) is None
    record = db.execute(select(UnfixedTicket)).scalar_one()
    assert (record.kind, record.item) == (TICKET_PREPARATION, EXPORT)
    _follow(db, fake)
    assert "u zákazníka MÁGERSTAV vo verzii 0.3.0" in _comments(fake, issue)[-1]
    assert "znova bez prípravy." in _comments(fake, issue)[-1]


def test_the_entry_ticket_leaves_the_finished_version_when_tester_cannot_get_in(world, monkeypatch) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    db.add(
        UatTicket(
            customer_id=customer.id,
            version_id=v030.id,
            item=runner.ENTRY_ITEM,
            plane_issue_id="i-entry",
            plane_identifier="DEV-77",
        )
    )
    fake.issues["i-entry"] = {"id": "i-entry", "sequence_id": 77, "name": "Tester sa nedostane", "state": "s-todo"}
    _into(db, v030, fake.issues["i-entry"], "DEV-77")
    monkeypatch.setattr(runner, "SessionLocal", lambda: _Same(db))

    said = runner._entry_ticket(run.id, "Prihlásenie odmietlo heslo.")

    assert said == runner.ENTRY_TICKET_SEEN.format(identifier="DEV-77")
    assert version_tickets.of_issue(db, "i-entry") is None
    assert db.execute(select(UnfixedTicket.item)).scalar_one() == runner.ENTRY_ITEM


class _Same:
    """The test's session where the runner opens its own — ``with SessionLocal() as db``."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *_exc):
        return False


# --- the ticket stays ------------------------------------------------------------------------------------------------


def test_a_ticket_of_a_version_not_finished_yet_waits_for_it(world) -> None:  # noqa: F811
    db, customer, v020, v030, run, fake = world
    identifier, issue = _filed(db, run, fake, origin=v020)
    v031 = _unfinished(db, customer.project_id, "0.3.1")
    _into(db, v031, issue, identifier)

    again = _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)

    assert again.ticket == identifier
    assert version_tickets.of_issue(db, issue["id"]).version_id == v031.id, "0.3.1 is still to fix it"
    assert db.scalar(select(func.count()).select_from(UnfixedTicket)) == 0


def test_a_ticket_a_prod_deploy_closed_is_done_and_the_card_broken_again_files_a_new_one(filed) -> None:
    db, customer, v020, v030, run, fake, identifier, issue, _project_row = filed
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number="0.3.0",
            environment="prod",
            event_type="deploy",
            status="ok",
            finished_at=datetime.now(timezone.utc),
        )
    )
    db.flush()

    again = _broken(db, _run(db, customer, v030, run.started_by), ISDOC, v020)

    assert again.ticket != identifier and len(fake.issues) == 2, "a new ticket reports the card"
    assert version_tickets.of_issue(db, issue["id"]).version_id == v030.id, "the done ticket keeps its version"
    old = db.execute(select(UatTicket).where(UatTicket.plane_issue_id == issue["id"])).scalar_one()
    assert old.followed_at is not None, "the done ticket follows the card no more"
    assert db.scalar(select(func.count()).select_from(UnfixedTicket)) == 0


# --- a person marks the card ------------------------------------------------------------------------------------------


def test_a_person_marking_the_card_not_working_takes_its_ticket_out_too(client, filed) -> None:
    db, customer, v020, _v030, _run_row, _fake, _identifier, issue, _project_row = filed

    answer = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": ISDOC, "status": "broken", "note": "Stále nejde."},
    )

    assert answer.status_code == 200, answer.text
    assert version_tickets.of_issue(db, issue["id"]) is None
    record = db.execute(select(UnfixedTicket)).scalar_one()
    assert record.found_by == "Zoltán Rausch"
    assert record.tried_version_id == _v030.id


def test_a_ticket_a_prod_deploy_closed_stays_when_a_person_marks_the_card(client, filed) -> None:
    """0.3.0 runs on PROD at another customer — that deploy solved the ticket; MÁGERSTAV's UAT still carries 0.2.0."""
    db, customer, _v020, _v030, _run_row, _fake, _identifier, issue, _project_row = filed
    other = Customer(project_id=customer.project_id, name="TIBOR", slug="tibor")
    db.add(other)
    db.flush()
    db.add(
        DeployEvent(
            customer_id=other.id,
            project_id=customer.project_id,
            version_number="0.3.0",
            environment="prod",
            event_type="deploy",
            status="ok",
            finished_at=datetime.now(timezone.utc),
        )
    )
    db.flush()

    answer = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": ISDOC, "status": "broken", "note": "Stále nejde."},
    )

    assert answer.status_code == 200, answer.text
    assert version_tickets.of_issue(db, issue["id"]) is not None, "the PROD deploy solved it — it keeps its version"
    assert db.scalar(select(func.count()).select_from(UnfixedTicket)) == 0
