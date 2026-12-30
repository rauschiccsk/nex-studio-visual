"""DEV-1119 — the ticket „Nefunguje v UAT“ Tester files names the version it tried in UAT, and of a carried card also
the version whose guide the card comes from; the ticket is still recorded at that version (DEV-995).

30.12.2026 Tester UAT tried NEX Manager 1.12.1 at TIBOR; a card carried from the guide of 1.10.0 did not work and its
ticket DEV-1117 began „V UAT u zákazníka TIBOR vo verzii 1.10.0 nefunguje: …“ while TIBOR's UAT ran 1.12.1 — the
version the card came from had gone into the sentence for a person.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.db.models.projects import Project
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import UatTicket
from backend.services import plane_tickets, uat_guide
from backend.services.skusac import runner
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import EXPORT, ISDOC, _world


@pytest.fixture
def world(project, monkeypatch):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    owner = project[2]
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    # The account's names find its responsible person in Plane; the project's module is where its tickets go.
    owner.first_name, owner.last_name = "Zoltán", "Rausch"
    project_row = db.get(Project, customer.project_id)
    project_row.plane_module_id = "m1"
    fake.modules += [{"id": "m1", "name": project_row.name}]
    run = SkusacRun(
        customer_id=customer.id,
        version_id=v030.id,
        status="running",
        cards=[EXPORT, ISDOC],
        steps=[],
        started_by=owner.id,
    )
    db.add(run)
    db.flush()
    return db, customer, v020, v030, run, fake


def _broken(db, run, item: str) -> SkusacResult:
    row = SkusacResult(run_id=run.id, item=item, outcome=SKUSAC_BROKEN, said="Tlačidlo nereaguje.", quote="Chyba")
    db.add(row)
    db.flush()
    return row


def _first_line(fake: FakePlane, name: str) -> str:
    issue = next(i for i in fake.issues.values() if i["name"] == name)
    return issue["description_html"]


def test_a_carried_cards_ticket_names_the_version_tried_and_the_guide_it_comes_from(world) -> None:
    db, _customer, v020, _v030, run, fake = world
    row = _broken(db, run, ISDOC)

    runner._into_uat(db, run.id, row, uat_guide.Section(title=ISDOC, steps=["Otvor položku."]), v020.id)

    text = _first_line(fake, f"Nefunguje v UAT: {ISDOC}")
    assert f"V UAT u zákazníka MÁGERSTAV vo verzii 0.3.0 (karta zo sprievodcu verzie 0.2.0) nefunguje: {ISDOC}." in text
    assert "vo verzii 0.2.0 nefunguje" not in text, "the version the card comes from is not the version tried"
    link = db.execute(select(UatTicket.version_id, UatTicket.plane_identifier)).one()
    assert tuple(link) == (v020.id, row.ticket), "the ticket stays recorded at the version the card comes from"


def test_the_versions_own_cards_ticket_names_only_the_version_tried(world) -> None:
    db, _customer, _v020, v030, run, fake = world
    row = _broken(db, run, EXPORT)

    runner._into_uat(db, run.id, row, uat_guide.Section(title=EXPORT, steps=["Klikni Export."]), v030.id)

    text = _first_line(fake, f"Nefunguje v UAT: {EXPORT}")
    assert f"V UAT u zákazníka MÁGERSTAV vo verzii 0.3.0 nefunguje: {EXPORT}." in text
    assert "karta zo sprievodcu" not in text
