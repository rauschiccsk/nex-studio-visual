"""DEV-1294 — a ticket a PROD deploy closed and a person returned to work goes into a new version.

31.12.2026 NEX Inbox: the PROD deploy of 2.5.2 at MÁGERSTAV closed DEV-747 as solved by 2.5.0, which 2.5.2 contains —
but 2.5.0 had not touched it (the Claude Code pin stayed 2.1.197). Back in Todo, the cockpit did not offer it on „Nová
verzia“ nor on the Plane tikety tab and refused it: „Tiket DEV-747 už rieši verzia v2.5.0.“ Director: „súhlasím“.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from backend.db.models.version_tickets import VersionTicket
from tests import test_a_ticket_goes_into_a_version_or_starts_a_fast_fix as tab
from tests.test_a_ticket_goes_into_a_version_or_starts_a_fast_fix import _comments, _into, _new_version, _tickets

#: The fixtures of the tab's tests — the same Plane, project and Manažér.
plane = tab.plane
setup = tab.setup

DEPLOYED = datetime(2026, 12, 31, 8, 40, tzinfo=timezone.utc)


def _closed_by_prod(client, user, project, db_session, plane, *, state: str):
    """DEV-11 went into 2.5.0, whose PROD deploy closed it; Plane has it in ``state`` now."""
    old = _new_version(db_session, project, "2.5.0")
    assert _into(client, user, project, old).status_code == 200
    link = db_session.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == "x11")).scalar_one()
    link.closed_at = DEPLOYED
    old.status = "done"
    db_session.commit()
    plane.issues["x11"]["state"] = state
    return old


def test_a_ticket_returned_to_todo_after_prod_is_offered_again(client, setup, plane, db_session):
    user, project = setup
    _closed_by_prod(client, user, project, db_session, plane, state="s-todo")

    ticket = _tickets(client, user, project)["DEV-11"]

    assert ticket["closed"] is False
    assert ticket["in_version"] is None, "the version that did not solve it holds it no more"


def test_a_ticket_returned_to_todo_after_prod_goes_into_a_new_version(client, setup, plane, db_session):
    user, project = setup
    old = _closed_by_prod(client, user, project, db_session, plane, state="s-todo")
    new = _new_version(db_session, project, "2.6.0")

    r = _into(client, user, project, new)

    assert r.status_code == 200, r.text
    links = db_session.execute(select(VersionTicket.version_id, VersionTicket.closed_at)).all()
    assert [tuple(link) for link in links] == [(new.id, None)], "the old link went, the new version solves it"
    assert old.id not in {link[0] for link in links}
    assert plane.issues["x11"]["state"] == "s-ip"
    assert _comments(plane, "x11")[-1].startswith("<p>Tiket je zaradený do verzie v2.6.0 projektu")
    assert _tickets(client, user, project)["DEV-11"]["in_version"] == "v2.6.0"


def test_a_ticket_left_done_after_prod_stays_with_the_version_that_solved_it(client, setup, plane, db_session):
    user, project = setup
    old = _closed_by_prod(client, user, project, db_session, plane, state="s-done")
    new = _new_version(db_session, project, "2.6.0")

    r = _into(client, user, project, new)

    assert (r.status_code, r.json()["detail"]) == (409, "Tiket DEV-11 už rieši verzia v2.5.0.")
    link = db_session.execute(select(VersionTicket)).scalar_one()
    assert (link.version_id, link.closed_at is not None) == (old.id, True)
    closed = _tickets_closed(client, user, project)["DEV-11"]
    assert closed["in_version"] == "v2.5.0", "a done ticket still names the version that solved it"


def test_a_ticket_plane_did_not_close_at_the_deploy_is_not_reopened(client, setup, plane, db_session):
    """No ``closed_at``: the deploy could not move it — it waits for the next PROD deploy, in its version."""
    user, project = setup
    old = _new_version(db_session, project, "2.5.0")
    assert _into(client, user, project, old).status_code == 200
    new = _new_version(db_session, project, "2.6.0")

    r = _into(client, user, project, new)

    assert (r.status_code, r.json()["detail"]) == (409, "Tiket DEV-11 už rieši verzia v2.5.0.")
    assert _tickets(client, user, project)["DEV-11"]["in_version"] == "v2.5.0"


def _tickets_closed(client, user, project) -> dict[str, dict]:
    r = client.get(
        f"/api/v1/projects/{project.slug}/plane-tickets", params={"closed": "true"}, headers=tab._bearer(user)
    )
    assert r.status_code == 200, r.text
    return {t["identifier"]: t for t in r.json()["tickets"]}
