"""DEV-1109 — „Nová verzia“ founds a version or a fast fix together with the open tickets the Manažér picked there.

Director 30.12.2026: „Pri zakladaní novej verzie, je nepohodlné skákať z Verzie do Plane tiketov zaradiť tam tikety a
potom naspäť do Verzie. Spravme to tak, že kokpit na obrazovke, kde zakladáme novú verziu ponúkne nezaradené tikety,
ktoré je možné zaradiť do danej verzie“. The founding takes the picked tickets by the path of „Zaradiť do verzie“
(DEV-455) in the same transaction: each moves to In Progress with its comment, a ticket Plane did not move is a
sentence, a refused ticket founds nothing — and Plane hears of no ticket of a founding that did not happen.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import orchestrator, plane_tickets
from backend.services.plane_gateway import PlaneError
from backend.tests.fake_plane import FakePlane, gateway_for
from tests import founding
from tests.test_a_ticket_goes_into_a_version_or_starts_a_fast_fix import _issue
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_project, _make_user


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


@pytest.fixture
def setup(db_session, plane):
    user = _make_user(db_session)
    user.first_name, user.last_name = "Zoltán", "Rausch"
    project = _make_project(db_session, user)
    project.plane_module_id = "m1"
    plane.modules += [{"id": "m1", "name": project.name}, {"id": "m2", "name": "Iný projekt"}]
    for issue_id in ("x11", "x12", "x13"):
        _issue(plane, issue_id)
    _issue(plane, "x21", module="m2")
    db_session.commit()
    return user, project


def _found(client, user, project, ticket_ids, number="2.0.0"):
    """DEV-1329: „Nová verzia“ founds through the proposal — the server recomputes it with the tickets picked."""
    return founding.found_directly(client, project.id, headers=_bearer(user), number=number, ticket_ids=ticket_ids)


def _found_fix(client, user, project, ticket_ids):
    return founding.found(
        client, project.id, headers=_bearer(user), kind=founding.FAST_FIX, work_kind="fix", ticket_ids=ticket_ids
    )


def _links(db_session, issue_id) -> list[VersionTicket]:
    return list(db_session.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == issue_id)).scalars())


def _comments(plane: FakePlane, issue_id: str) -> list[str]:
    return [c["comment_html"] for c in plane.comments.get(issue_id, [])]


def _numbers(db_session, project) -> set[str]:
    return set(db_session.execute(select(Version.version_number).where(Version.project_id == project.id)).scalars())


def _tab(client, user, project) -> dict:
    r = client.get(f"/api/v1/projects/{project.slug}/plane-tickets", headers=_bearer(user))
    assert r.status_code == 200, r.text
    return r.json()


# ── founded with its tickets ─────────────────────────────────────────────────────────────────────────────────────


def test_a_new_version_is_founded_with_the_picked_tickets_each_once(client, setup, plane, db_session):
    user, project = setup

    r = _found(client, user, project, ["x12", "x11", "x12"])

    assert r.status_code == 201, r.text
    founded = r.json()
    assert founded["version_number"] == "2.0.0"
    assert founded["tickets"] == [
        {"issue_id": "x12", "identifier": "DEV-12", "version_number": "2.0.0", "plane_warning": None},
        {"issue_id": "x11", "identifier": "DEV-11", "version_number": "2.0.0", "plane_warning": None},
    ]
    for issue_id in ("x11", "x12"):
        (link,) = _links(db_session, issue_id)
        assert str(link.version_id) == founded["id"]
        assert plane.issues[issue_id]["state"] == "s-ip"
        assert _comments(plane, issue_id) == [
            f"<p>Tiket je zaradený do verzie v2.0.0 projektu {project.name}. Zaradil: Zoltán Rausch.</p>"
        ]
    tab = {t["identifier"]: t for t in _tab(client, user, project)["tickets"]}
    assert (tab["DEV-11"]["in_version"], tab["DEV-12"]["in_version"], tab["DEV-13"]["in_version"]) == (
        "v2.0.0",
        "v2.0.0",
        None,
    )


def test_the_opening_brief_of_priprava_carries_the_picked_tickets(client, setup, db_session, monkeypatch, tmp_path):
    """Item 4 of the ticket: the Staviteľ gets the picked tickets in the opening brief, under the heading of the
    tickets the version solves — the same block as for a ticket put in on the „Plane tikety“ tab."""
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    user, project = setup
    founded = _found(client, user, project, ["x11"])
    assert founded.status_code == 201, founded.text

    brief = orchestrator._priprava_directive(db_session, uuid.UUID(founded.json()["id"]))

    assert orchestrator.BACKLOG_HEADING in brief
    assert "- DEV-11: Tiket x11 — Faktúra FLORASERVIS sa z ISDOC nespracuje." in brief
    assert "DEV-12" not in brief


def test_a_fast_fix_is_founded_with_its_tickets_and_still_takes_more(client, setup, plane, db_session):
    user, project = setup

    r = _found_fix(client, user, project, ["x11"])

    assert r.status_code == 201, r.text
    fix = r.json()
    assert fix["fast_fix"] is True
    assert [t["identifier"] for t in fix["tickets"]] == ["DEV-11"]
    (link,) = _links(db_session, "x11")
    assert str(link.version_id) == fix["id"]
    assert plane.issues["x11"]["state"] == "s-ip"
    # Not started: the rest of the tickets may still go in on its page.
    assert fix["id"] in [v["id"] for v in _tab(client, user, project)["open_versions"]]


def test_a_version_founded_without_tickets_does_not_ask_plane(client, setup, monkeypatch, db_session):
    user, project = setup

    def unreachable():
        raise PlaneError("Plane neodpovedá.")

    monkeypatch.setattr(plane_tickets, "gateway", unreachable)

    assert _found(client, user, project, []).status_code == 201
    assert _found_fix(client, user, project, []).status_code == 201


# ── a sentence, not a lost founding ─────────────────────────────────────────────────────────────────────────────


def test_a_ticket_plane_does_not_move_is_a_sentence_and_the_version_stands(client, setup, plane, db_session):
    user, project = setup
    plane.fail_writes = 500

    r = _found(client, user, project, ["x11"])

    assert r.status_code == 201, r.text
    (ticket,) = r.json()["tickets"]
    assert ticket["plane_warning"].startswith("Zmena je uložená, ale tiket DEV-11 v Plane sa neposunul")
    assert len(_links(db_session, "x11")) == 1
    assert "2.0.0" in _numbers(db_session, project)


# ── a refused ticket founds nothing ──────────────────────────────────────────────────────────────────────────────


def test_a_ticket_another_version_solves_founds_nothing_and_plane_hears_of_no_other(client, setup, plane, db_session):
    """The picked ticket x12 comes first and would go in — but x11 is already solved by 2.0.0: no 2.1.0, no link of
    x12, and x12 in Plane neither moved nor commented (it would say it is in a version that does not exist)."""
    user, project = setup
    assert _found(client, user, project, ["x11"]).status_code == 201
    before = len(plane.requests)

    r = _found(client, user, project, ["x12", "x11"], number="2.1.0")

    assert (r.status_code, r.json()["detail"]) == (409, "Tiket DEV-11 už rieši verzia v2.0.0.")
    assert _numbers(db_session, project) == {"1.5.5", "2.0.0"}
    assert _links(db_session, "x12") == []
    assert _comments(plane, "x12") == [] and plane.issues["x12"]["state"] == "s-todo"
    assert [q.method for q in plane.requests[before:] if q.method != "GET"] == []


def test_a_fast_fix_with_a_refused_ticket_is_not_founded(client, setup, plane, db_session):
    user, project = setup
    assert _found(client, user, project, ["x11"]).status_code == 201

    r = _found_fix(client, user, project, ["x11"])

    assert (r.status_code, r.json()["detail"]) == (409, "Tiket DEV-11 už rieši verzia v2.0.0.")
    assert _numbers(db_session, project) == {"1.5.5", "2.0.0"}


def test_a_ticket_of_another_projects_module_founds_nothing(client, setup, plane, db_session):
    user, project = setup

    r = _found(client, user, project, ["x11", "x21"])

    assert r.status_code == 400
    assert "nie je" in r.json()["detail"]
    assert _numbers(db_session, project) == {"1.5.5"}
    assert _links(db_session, "x11") == [] and _comments(plane, "x11") == []


def test_plane_that_does_not_answer_founds_nothing(client, setup, plane, db_session):
    user, project = setup
    plane.status = 503

    r = _found(client, user, project, ["x11"])

    assert r.status_code == 502
    assert _numbers(db_session, project) == {"1.5.5"}
    assert _links(db_session, "x11") == []
