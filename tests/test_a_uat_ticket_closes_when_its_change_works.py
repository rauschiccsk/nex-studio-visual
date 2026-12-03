"""DEV-624 — a ticket „Nefunguje v UAT“ remembers the change it reports and is closed once that change works.

02.12.2026, Orthodox Typikon: four tickets „Nefunguje v UAT“ were filed 08:11–08:18 UTC while UAT still ran 1.1.0; in
1.1.1 the same changes were marked „Vyskúšané“ at 08:34–08:35 UTC — and the tickets stayed open (DEV-591 to DEV-594,
closed by hand on 03.12.2026): a ticket knew only its name and text. Director, on closing such a ticket once its change
works: „Súhlasím“.

Plane is told apart from the click, by the background follow — Cancelled, nothing was to be fixed — with who found the
change working and when. A ticket put into a version meanwhile is that version's; one closed in Plane is not touched.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.core.local_time import local_time
from backend.db.models.uat_check import UatCheck, UatTicket
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.schemas.customer import CustomerCreate
from backend.services import customer as customer_service
from backend.services import plane_tickets, uat_checks, uat_tickets
from backend.services.plane_gateway import PlaneNotFound
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_project, _make_user

ITEM = "Nový tropár a kondak vzniknú na svojom mieste"


@pytest.fixture
def plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


@pytest.fixture
def setup(db_session, plane):
    user = _make_user(db_session)
    user.first_name, user.last_name = "Zoltán", "Rausch"  # the account's names find its responsible person in Plane
    project = _make_project(db_session, user)
    project.plane_module_id = "m1"
    plane.modules += [{"id": "m1", "name": project.name}]
    version = Version(project_id=project.id, version_number="1.1.1", name="1.1.1", status="done")
    db_session.add(version)
    db_session.flush()
    customer = customer_service.create(
        db_session, project.id, CustomerCreate(name="SKIT o.z.", slug="skit", subdomain="skit")
    )
    db_session.commit()
    return user, project, version, customer


def _file(client, user, project, customer, *, item: str = ITEM, source: str = "uat", uat: bool = True):
    body = {
        "title": f"Nefunguje v UAT: {item}",
        "description": f"V UAT u zákazníka SKIT o.z. vo verzii 1.1.1 nefunguje: {item}.",
        "work_kind": "fix",
        "source": source,
    }
    if uat:
        body["uat_check"] = {"customer_id": str(customer.id), "version_number": "1.1.1", "item": item}
    r = client.post(f"/api/v1/projects/{project.slug}/plane-tickets", headers=_bearer(user), json=body)
    assert r.status_code == 201, r.text
    return r.json()["identifier"]


def _check(db, user, version, customer, status, *, item: str = ITEM) -> None:
    uat_checks.record(db, customer.id, version, [item], item, status, None, user.id)
    db.commit()


def _issue(plane: FakePlane, identifier: str) -> dict:
    return next(i for i in plane.issues.values() if f"DEV-{i['sequence_id']}" == identifier)


def _comments(plane: FakePlane, issue: dict) -> list[str]:
    return [c["comment_html"] for c in plane.comments.get(issue["id"], [])]


def _links(db) -> list[UatTicket]:
    return list(db.execute(select(UatTicket)).scalars())


async def test_the_ticket_remembers_its_change_and_closes_once_it_works(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    (link,) = _links(db_session)
    assert (link.customer_id, link.version_id, link.item, link.plane_identifier) == (
        customer.id,
        version.id,
        ITEM,
        identifier,
    )
    _check(db_session, user, version, customer, "tested")
    check = db_session.execute(select(UatCheck)).scalar_one()

    assert await uat_tickets.follow_once(db_session) == []

    issue = _issue(plane, identifier)
    assert issue["state"] == "s-cancelled"
    assert _comments(plane, issue) == [
        f"<p>Pri opakovanej skúške v UAT u zákazníka SKIT o.z. vo verzii 1.1.1 bod „{ITEM}“ funguje — označil ho "
        f"Zoltán Rausch {local_time(check.updated_at).strftime('%d.%m.%Y o %H:%M')}. Nebolo čo opraviť, tiket je preto "
        "uzavretý.</p>"
    ]
    db_session.refresh(link)
    assert link.followed_at is not None


async def test_a_change_that_still_does_not_work_keeps_its_ticket(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    _check(db_session, user, version, customer, "broken")
    asked = len(plane.requests)

    assert await uat_tickets.follow_once(db_session) == []

    assert plane.requests[asked:] == []
    assert _issue(plane, identifier)["state"] != "s-cancelled"


async def test_each_ticket_is_closed_once(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    _check(db_session, user, version, customer, "tested")
    await uat_tickets.follow_once(db_session)
    asked = len(plane.requests)

    assert await uat_tickets.follow_once(db_session) == []

    assert plane.requests[asked:] == [], "Plane was asked again about a ticket already closed"
    assert len(_comments(plane, _issue(plane, identifier))) == 1


async def test_a_ticket_a_version_solves_meanwhile_is_that_versions(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    fix = Version(project_id=project.id, version_number="1.1.2", name="1.1.2")
    db_session.add(fix)
    db_session.flush()
    issue = _issue(plane, identifier)
    db_session.add(
        VersionTicket(version_id=fix.id, plane_issue_id=issue["id"], plane_identifier=identifier, title=issue["name"])
    )
    _check(db_session, user, version, customer, "tested")
    asked = len(plane.requests)

    assert await uat_tickets.follow_once(db_session) == []

    assert plane.requests[asked:] == []
    assert issue["state"] != "s-cancelled"
    assert _links(db_session)[0].followed_at is not None


async def test_a_ticket_closed_in_plane_already_is_not_touched(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    _issue(plane, identifier)["state"] = "s-done"
    _check(db_session, user, version, customer, "tested")

    await uat_tickets.follow_once(db_session)

    issue = _issue(plane, identifier)
    assert issue["state"] == "s-done" and _comments(plane, issue) == []
    assert _links(db_session)[0].followed_at is not None


async def test_a_ticket_plane_did_not_take_is_tried_again(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    _check(db_session, user, version, customer, "tested")
    plane.status = 503

    warnings = await uat_tickets.follow_once(db_session)

    assert len(warnings) == 1
    assert warnings[0].startswith(f"Tiket {identifier} z UAT sa neuzavrel, hoci bod „{ITEM}“ funguje:")
    assert _links(db_session)[0].followed_at is None
    plane.status = None

    assert await uat_tickets.follow_once(db_session) == []

    assert _issue(plane, identifier)["state"] == "s-cancelled"


async def test_a_ticket_gone_from_plane_is_not_asked_about_again(client, setup, plane, db_session, monkeypatch):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    _check(db_session, user, version, customer, "tested")

    def _gone(issue_id):
        raise PlaneNotFound("Tiket v Plane nie je.")

    def _factory():
        gateway = gateway_for(plane)
        gateway.get_ticket = _gone
        return gateway

    monkeypatch.setattr(plane_tickets, "gateway", _factory)

    assert await uat_tickets.follow_once(db_session) == [f"Tiket {identifier} z UAT v Plane už nie je."]

    assert _links(db_session)[0].followed_at is not None


async def test_the_link_outlives_a_record_taken_back(client, setup, plane, db_session):
    user, project, version, customer = setup
    identifier = _file(client, user, project, customer)
    _check(db_session, user, version, customer, None)  # „Zrušiť záznam“ deletes the check's row
    _check(db_session, user, version, customer, "tested")

    await uat_tickets.follow_once(db_session)

    assert _issue(plane, identifier)["state"] == "s-cancelled"


async def test_a_ticket_without_its_change_is_not_followed(client, setup, plane, db_session):
    user, project, version, customer = setup
    other = _make_project(db_session, user)
    stranger = customer_service.create(db_session, other.id, CustomerCreate(name="Iný", slug="iny", subdomain="iny"))
    db_session.commit()

    _file(client, user, project, customer, source="dead_code", item="Upratať nepoužívaný kód")
    _file(client, user, project, customer, uat=False)
    _file(client, user, project, stranger, item="Bod cudzieho zákazníka")

    assert _links(db_session) == []


def test_the_running_cockpit_follows_the_uat_tickets(monkeypatch):
    """The follow runs in the app's life cycle, next to the review of built versions (DEV-622)."""
    import time

    from fastapi.testclient import TestClient

    from backend.config.settings import settings
    from backend.main import app

    passes: list[object] = []

    async def _pass(db):
        passes.append(db)
        return []

    monkeypatch.setattr(uat_tickets, "follow_once", _pass)
    monkeypatch.setattr(settings, "plane_follow_enabled", True)
    with TestClient(app):
        deadline = time.monotonic() + 5
        while not passes and time.monotonic() < deadline:
            time.sleep(0.05)

    assert passes, "the cockpit started without the UAT ticket follow"
