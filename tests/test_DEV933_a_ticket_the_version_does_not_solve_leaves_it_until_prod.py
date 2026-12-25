"""DEV-933 — a ticket the version does not solve can be taken out of it until the version's PROD deploy closes it.

Director 25.12.2026: „súhlasím“ — to „a ticket the version does not solve can be taken out of the version until its
deployment to PROD; it goes back to Todo with a comment“ (translated). NEX Inbox 2.5.0: the Príprava asked the Manažér
on its „Rozsah“ card whether DEV-747 belongs to this version or to a separate one right after it, and said only the
Manažér can move it on the Plane tikety tab. The Manažér chose the separate version — and the cockpit refused to take
the ticket out, because the Staviteľ already had it. Its PROD deploy would then have closed DEV-747 as solved.

The real line is the PROD deploy: it closes the version's tickets. Until then the Manažér may take out a ticket the
version does not solve — in Príprava, past it, in a built version. Putting a ticket INTO a version past Príprava stays
refused (DEV-361): nobody would build it.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.version_tickets import VersionTicket
from backend.services import version_tickets
from tests import test_a_ticket_goes_into_a_version_or_starts_a_fast_fix as tab
from tests.test_a_ticket_goes_into_a_version_or_starts_a_fast_fix import (
    _bearer,
    _comments,
    _into,
    _new_version,
    _tickets,
)
from tests.test_orchestrator_v2_priprava_dial import _seed_state

#: The fixtures of the tab's tests — the same Plane, project and Manažér.
plane = tab.plane
setup = tab.setup

NOW = datetime(2026, 12, 25, 8, 0, tzinfo=timezone.utc)


def _link(db_session) -> VersionTicket:
    return db_session.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == "x11")).scalar_one()


def _take_out(client, user, project, version):
    url = f"/api/v1/projects/{project.slug}/plane-tickets/x11/version/{version.id}"
    return client.delete(url, headers=_bearer(user))


def _version_with_the_ticket(client, user, project, db_session, *, stage=None, status=None, built=False):
    """A version holding DEV-11 that the Staviteľ already got — at ``stage``, or finished with ``status``."""
    version = _new_version(db_session, project)
    assert _into(client, user, project, version).status_code == 200
    link = _link(db_session)
    link.delivered_at = NOW
    if built:
        link.built_at = NOW
    if stage is not None:
        _seed_state(db_session, version.id, stage=stage, actor="ai_agent")
    if status is not None:
        version.status = status
    db_session.commit()
    return version


@pytest.mark.parametrize(
    ("stage", "status", "built"),
    [("priprava", None, False), ("navrh", None, False), ("programovanie", None, False), ("done", "done", True)],
    ids=["in-its-priprava", "in-navrh", "while-it-is-built", "built-and-waiting-for-prod"],
)
def test_a_ticket_the_staviteľ_already_has_goes_back_to_todo_with_a_comment(
    client, setup, plane, db_session, stage, status, built
):
    user, project = setup
    version = _version_with_the_ticket(client, user, project, db_session, stage=stage, status=status, built=built)

    r = _take_out(client, user, project, version)

    assert r.status_code == 200, r.text
    assert r.json() == {"issue_id": "x11", "identifier": "DEV-11", "version_number": "2.0.0", "plane_warning": None}
    assert db_session.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == "x11")).first() is None
    assert plane.issues["x11"]["state"] == "s-todo"
    assert _comments(plane, "x11")[-1] == (
        f"<p>Tiket je vyradený z verzie v2.0.0 projektu {project.name}. Vyradil: Zoltán Rausch.</p>"
    )
    assert _tickets(client, user, project)["DEV-11"]["in_version"] is None


def test_the_prod_deploy_of_the_version_no_longer_closes_a_ticket_taken_out(client, setup, plane, db_session):
    user, project = setup
    version = _version_with_the_ticket(client, user, project, db_session, stage="programovanie")

    assert _take_out(client, user, project, version).status_code == 200

    assert version_tickets.deployed_tickets(db_session, version.id) == []


def test_a_ticket_the_prod_deploy_already_closed_stays_with_the_sentence_why(client, setup, plane, db_session):
    user, project = setup
    version = _version_with_the_ticket(client, user, project, db_session, stage="done", status="done", built=True)
    _link(db_session).closed_at = NOW
    db_session.commit()
    comments = list(_comments(plane, "x11"))

    r = _take_out(client, user, project, version)

    assert (r.status_code, r.json()["detail"]) == (
        409,
        "Verzia 2.0.0 je už nasadená na PROD — tiket DEV-11 sa z nej vyradiť nedá.",
    )
    assert _link(db_session).version_id == version.id
    assert _comments(plane, "x11") == comments


def test_a_version_in_prod_keeps_a_ticket_plane_did_not_close_for_the_next_deploy(client, setup, plane, db_session):
    """The PROD deploy is the line, not the column in Plane: when Plane did not take Done, the ticket stays open for the
    next PROD deploy to close (DEV-455) — the version solved it all the same."""
    user, project = setup
    version = _version_with_the_ticket(client, user, project, db_session, stage="done", status="done", built=True)
    customer = Customer(project_id=project.id, name="ICC s.r.o.", slug="icc")
    db_session.add(customer)
    db_session.flush()
    db_session.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=project.id,
            version_number="2.0.0",
            environment="prod",
            event_type="deploy",
            status="ok",
        )
    )
    db_session.commit()
    comments = list(_comments(plane, "x11"))

    r = _take_out(client, user, project, version)

    assert (r.status_code, r.json()["detail"]) == (
        409,
        "Verzia 2.0.0 je už nasadená na PROD — tiket DEV-11 sa z nej vyradiť nedá.",
    )
    assert _link(db_session).closed_at is None and _comments(plane, "x11") == comments
    assert _tickets(client, user, project)["DEV-11"]["removable_from"] is None


def test_a_uat_deploy_or_a_failed_prod_deploy_is_not_the_line(client, setup, plane, db_session):
    user, project = setup
    version = _version_with_the_ticket(client, user, project, db_session, stage="done", status="done", built=True)
    customer = Customer(project_id=project.id, name="ICC s.r.o.", slug="icc")
    db_session.add(customer)
    db_session.flush()
    for environment, status in (("uat", "ok"), ("prod", "failed")):
        db_session.add(
            DeployEvent(
                customer_id=customer.id,
                project_id=project.id,
                version_number="2.0.0",
                environment=environment,
                event_type="deploy",
                status=status,
            )
        )
    db_session.commit()

    assert _tickets(client, user, project)["DEV-11"]["removable_from"] == str(version.id)
    assert _take_out(client, user, project, version).status_code == 200


def test_the_tab_offers_taking_out_exactly_where_the_cockpit_takes_it(client, setup, plane, db_session):
    """The button stands where the DELETE succeeds — past Príprava too — and nowhere it would be refused."""
    user, project = setup
    assert _tickets(client, user, project)["DEV-11"]["removable_from"] is None  # in no version

    version = _version_with_the_ticket(client, user, project, db_session, stage="navrh")
    assert _tickets(client, user, project)["DEV-11"]["removable_from"] == str(version.id)

    _link(db_session).closed_at = NOW
    db_session.commit()
    assert _tickets(client, user, project)["DEV-11"]["removable_from"] is None


def test_a_version_past_priprava_still_takes_no_new_ticket(client, setup, plane, db_session):
    """DEV-361 stays: taking out is free until PROD, putting in is not — nobody would build the ticket."""
    user, project = setup
    version = _new_version(db_session, project)
    _seed_state(db_session, version.id, stage="navrh", actor="ai_agent")
    db_session.commit()

    r = _into(client, user, project, version)

    assert r.status_code == 409
    assert r.json()["detail"] == (
        "Verzia 2.0.0 má schválenú Špecifikáciu — tiket by sa do nej už nedostal. Zaraď ho do ďalšej verzie."
    )
