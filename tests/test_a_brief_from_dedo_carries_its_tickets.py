"""DEV-623 — Dedo's brief carries the DEV tickets it was written from; the version founded from it solves them.

03.12.2026, at the review of the DEV tickets: a version the Manažér founded from Dedo's brief had no ticket put in —
the brief had no room for one — so the cockpit never moved its tickets: not to In Progress, not to In Review at
Hotovo, not to Done at PROD. The briefs of NEX DualBook, NEX Finance and NEX Legal Watch and the fixes DEV-586 and
DEV-587 stood in Todo long after they were built. Director: „Začni riešiť tretiu príčinu neporiadku.“

Dedo's door checks the tickets in Plane when the brief comes; the Manažér sees them; „Založiť novú verziu“ puts them
into the version — the database first, Plane after it, and the version is founded even when a ticket cannot go in.

DEV-736 — each ticket goes in with its whole text, read at the founding like a ticket the Manažér puts in. 11.12.2026
NEX Inbox 2.2.0 was founded from Dedo's brief with four tickets kept without text; the Staviteľ got only their names
and wrote „obsah tiketu DEV-612 nemám“ — the bounds of the work stood only in the ticket. Director: „Súhlasím“.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.config.settings import settings
from backend.db.models.dedo_proposal import DedoProjectProposal
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import orchestrator, pipeline_runner, plane_tickets
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_dedo_proposal_before_the_work_starts import (
    _TOKEN,
    _ZADANIE,
    _bearer,
    _dedo_auth,
    _make_project,
    _make_user,
)

TICKET_HTML = (
    "<p>Robí: Andros Dedo</p><p>NEX Manager otvorí spúšťanú aplikáciu na celú obrazovku.</p>"
    "<h2>Ako som to zmeral</h2><pre><code>$ grep -n 1400 launchWindow.ts</code></pre>"
)


@pytest.fixture
def dedo_token(monkeypatch) -> str:
    monkeypatch.setattr(settings, "dedo_api_token_sha256", "")
    monkeypatch.setattr(settings, "dedo_api_token", _TOKEN)
    return _TOKEN


@pytest.fixture
def no_dispatch(monkeypatch) -> list:
    """The build a founding would start — recorded, never run."""
    scheduled: list = []
    monkeypatch.setattr(pipeline_runner, "schedule_dispatch", lambda v, d=None: scheduled.append((v, d)))
    return scheduled


@pytest.fixture
def plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


def _issue(plane: FakePlane, issue_id: str, module: str, state: str = "s-todo") -> None:
    plane.issues[issue_id] = {
        "id": issue_id,
        "sequence_id": int(issue_id.removeprefix("x")),
        "name": f"Tiket {issue_id}",
        "description_html": TICKET_HTML,
        "state": state,
        "labels": [],
        "assignees": [],
        "deleted_at": None,
        "archived_at": None,
    }
    plane.module_issues.setdefault(module, []).append(issue_id)


@pytest.fixture
def setup(db_session, plane, dedo_token):
    user = _make_user(db_session)
    user.first_name, user.last_name = "Zoltán", "Rausch"
    project = _make_project(db_session, user)
    project.plane_module_id = "m1"
    plane.modules += [{"id": "m1", "name": project.name}, {"id": "m2", "name": "Iný projekt"}]
    _issue(plane, "x541", "m1")
    _issue(plane, "x542", "m1")
    _issue(plane, "x7", "m2")
    db_session.commit()
    return user, project


def _propose(client, project, tickets, *, number: str = "1.8.0"):
    return client.post(
        f"/api/v1/dedo/projects/{project.id}/proposals",
        headers=_dedo_auth(),
        json={
            "content": _ZADANIE,
            "proposed_action": "new_version",
            "proposed_version_number": number,
            "tickets": tickets,
        },
    )


def _found(client, user, project, proposal_id):
    return client.post(
        f"/api/v1/projects/{project.id}/dedo-proposal/send",
        headers=_bearer(user),
        json={"proposal_id": str(proposal_id), "text": _ZADANIE},
    )


def _comments(plane: FakePlane, issue_id: str) -> list[str]:
    return [c["comment_html"] for c in plane.comments.get(issue_id, [])]


def _links(db, version_id) -> list[VersionTicket]:
    return list(
        db.execute(
            select(VersionTicket).where(VersionTicket.version_id == version_id).order_by(VersionTicket.plane_identifier)
        ).scalars()
    )


# ── Dedo's door ─────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_brief_keeps_its_tickets_and_the_manazer_sees_them(client, setup, plane):
    user, project = setup

    r = _propose(client, project, ["dev-541", "DEV-542", "DEV-541"])

    assert r.status_code == 201, r.text
    assert [(t["identifier"], t["title"]) for t in r.json()["tickets"]] == [
        ("DEV-541", "Tiket x541"),
        ("DEV-542", "Tiket x542"),
    ]
    seen = client.get(f"/api/v1/projects/{project.id}/dedo-proposal", headers=_bearer(user))
    assert [t["identifier"] for t in seen.json()["tickets"]] == ["DEV-541", "DEV-542"]
    assert all(t["url"] for t in seen.json()["tickets"])


@pytest.mark.parametrize(
    ("ticket", "sentence"),
    [
        ("DEV-7", "Tiket DEV-7: Tiket v module projektu {name} nie je (zmazaný, archivovaný alebo z iného projektu)."),
        ("DEV-999", "Tiket DEV-999: Tiket DEV-999 v Plane nie je."),
    ],
)
def test_a_ticket_of_another_project_or_none_refuses_the_brief(client, setup, plane, db_session, ticket, sentence):
    _user, project = setup

    r = _propose(client, project, ["DEV-541", ticket])

    assert r.status_code == 409, r.text
    assert r.json()["detail"] == sentence.format(name=project.name)
    assert db_session.execute(select(DedoProjectProposal)).scalars().all() == [], "a refused brief was written"


def test_a_ticket_a_version_already_solves_refuses_the_brief(client, setup, plane, db_session):
    _user, project = setup
    version = Version(project_id=project.id, version_number="1.7.0", name="1.7.0")
    db_session.add(version)
    db_session.flush()
    db_session.add(
        VersionTicket(version_id=version.id, plane_issue_id="x541", plane_identifier="DEV-541", title="Tiket x541")
    )
    db_session.commit()

    r = _propose(client, project, ["DEV-541"])

    assert r.status_code == 409
    assert r.json()["detail"] == "Tiket DEV-541 už rieši verzia v1.7.0 — zadanie s ním by ho riešilo druhý raz."


def test_a_brief_without_tickets_works_as_before(client, setup, plane):
    user, project = setup

    proposal = _propose(client, project, [])

    assert proposal.status_code == 201 and proposal.json()["tickets"] == []
    founded = _found(client, user, project, proposal.json()["id"])
    assert founded.status_code == 200, founded.text
    assert founded.json()["warnings"] == []
    assert plane.requests == [], "a brief without tickets asked Plane"


# ── „Založiť novú verziu" ───────────────────────────────────────────────────────────────────────────────────────


def test_founding_puts_the_tickets_into_the_version_and_moves_them(client, setup, plane, db_session, no_dispatch):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541", "DEV-542"]).json()

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 200, founded.text
    assert founded.json()["warnings"] == []
    version_id = founded.json()["version_id"]
    links = _links(db_session, version_id)
    assert [(link.plane_identifier, link.title) for link in links] == [
        ("DEV-541", "Tiket x541"),
        ("DEV-542", "Tiket x542"),
    ]
    for link in links:
        assert link.text.startswith("NEX Manager otvorí spúšťanú aplikáciu na celú obrazovku."), link.text
        assert "Robí:" not in link.text
    assert {plane.issues[i]["state"] for i in ("x541", "x542")} == {"s-ip"}
    assert _comments(plane, "x541") == [
        f"<p>Tiket je zaradený do verzie v1.8.0 projektu {project.name}. Zaradil: Zoltán Rausch.</p>"
    ]
    assert no_dispatch == [], "founding from the brief started the build"


def test_the_pripravas_brief_carries_each_tickets_whole_text(client, setup, plane, db_session):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541"]).json()
    version_id = _found(client, user, project, proposal["id"]).json()["version_id"]

    block = orchestrator._backlog_scope_block(db_session, version_id)

    assert "- DEV-541: Tiket x541 — NEX Manager otvorí spúšťanú aplikáciu na celú obrazovku." in block
    assert "launchWindow" in block, "the ticket's measurement did not reach the Staviteľ"
    assert "Robí:" not in block


def test_the_text_is_the_one_plane_has_at_the_founding(client, setup, plane, db_session):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541"]).json()
    plane.issues["x541"]["description_html"] = "<p>Robí: Andros Dedo</p><p>Doplnené po odoslaní zadania.</p>"

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 200, founded.text
    assert [link.text for link in _links(db_session, founded.json()["version_id"])] == ["Doplnené po odoslaní zadania."]


def test_plane_that_does_not_answer_at_the_founding_founds_nothing(client, setup, plane, db_session, no_dispatch):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541"]).json()
    plane.status = 503

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 409, founded.text
    detail = founded.json()["detail"]
    assert detail.startswith("Tiket DEV-541 sa z Plane nedá prečítať: "), detail
    assert detail.endswith(
        "Verzia sa nezaložila — Staviteľ by nedostal jeho obsah. Zadanie ostáva, založenie môžeš zopakovať."
    ), detail
    db_session.expire_all()
    assert db_session.execute(select(Version).where(Version.version_number == "1.8.0")).scalars().all() == []
    assert db_session.execute(select(VersionTicket)).scalars().all() == []
    assert (
        client.get(f"/api/v1/projects/{project.id}/dedo-proposal", headers=_bearer(user)).json()["id"] == proposal["id"]
    )


def test_a_ticket_gone_from_the_project_since_the_brief_founds_nothing(client, setup, plane, db_session):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541", "DEV-542"]).json()
    plane.issues["x542"]["archived_at"] = "2026-12-11T17:00:00Z"

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 409, founded.text
    assert founded.json()["detail"] == (
        f"Tiket DEV-542 sa z Plane nedá prečítať: Tiket v module projektu {project.name} nie je (zmazaný, archivovaný "
        "alebo z iného projektu). Verzia sa nezaložila — Staviteľ by nedostal jeho obsah. Zadanie ostáva, založenie "
        "môžeš zopakovať."
    )
    db_session.expire_all()
    assert db_session.execute(select(VersionTicket)).scalars().all() == []


def test_a_ticket_put_elsewhere_meanwhile_does_not_stop_the_version(client, setup, plane, db_session):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541", "DEV-542"]).json()
    other = Version(project_id=project.id, version_number="1.7.5", name="1.7.5")
    db_session.add(other)
    db_session.flush()
    db_session.add(
        VersionTicket(version_id=other.id, plane_issue_id="x542", plane_identifier="DEV-542", title="Tiket x542")
    )
    db_session.commit()

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 200, founded.text
    assert founded.json()["warnings"] == [
        "Tiket DEV-542 sa do verzie 1.8.0 nezaradil: medzitým ho rieši verzia v1.7.5."
    ]
    assert [link.plane_identifier for link in _links(db_session, founded.json()["version_id"])] == ["DEV-541"]


def test_a_ticket_plane_does_not_move_stays_in_the_version_with_a_sentence(client, setup, plane, db_session):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541"]).json()
    plane.fail_writes = 503

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 200, founded.text
    # DEV-1384: the brief's ticket carries the version's label too (DEV-935), so Plane refusing every write is said of
    # both — as on the Plane tikety tab.
    moved, labelled = founded.json()["warnings"]
    assert moved.startswith("Zmena je uložená, ale tiket DEV-541 v Plane sa neposunul")
    assert labelled.startswith("Štítok verzie na tikete DEV-541 sa v Plane nezmenil")
    assert [link.plane_identifier for link in _links(db_session, founded.json()["version_id"])] == ["DEV-541"]


# ── DEV-1384: what Plane refuses for its load is finished later ────────────────────────────────────────────────────


def _follow_plane(db_session, plane, monkeypatch) -> list[str]:
    import asyncio

    from backend.services import plane_followups

    monkeypatch.setattr(plane_tickets, "background_gateway", lambda: gateway_for(plane))
    return asyncio.run(plane_followups.follow_once(db_session))


def test_a_brief_ticket_plane_refuses_for_its_load_is_said_to_nobody_and_moved_later(
    client, setup, plane, db_session, monkeypatch
):
    user, project = setup
    proposal = _propose(client, project, ["DEV-541"]).json()
    plane.fail_writes = 429

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 200, founded.text
    assert founded.json()["warnings"] == []
    assert plane.issues["x541"]["state"] == "s-todo"
    plane.fail_writes = None
    assert _follow_plane(db_session, plane, monkeypatch) == []
    assert plane.issues["x541"]["state"] == "s-ip"
    label = next(lab["id"] for lab in plane.labels if lab["name"] == f"Verzia: {project.name} 1.8.0")
    assert label in plane.issues["x541"]["labels"], "the brief's ticket carries its version's label (DEV-935)"


def test_a_brief_ticket_with_steps_kept_takes_its_own_after_them(client, setup, plane, db_session, monkeypatch):
    from backend.services import plane_followups

    user, project = setup
    plane_followups.keep(db_session, "x541", "DEV-541", [plane_followups.comment("Skôr.")])
    db_session.commit()
    proposal = _propose(client, project, ["DEV-541"]).json()

    founded = _found(client, user, project, proposal["id"])

    assert founded.status_code == 200 and founded.json()["warnings"] == []
    assert plane.comments.get("x541", []) == [], "the kept steps go first"
    assert _follow_plane(db_session, plane, monkeypatch) == []
    assert [c["comment_html"].split(" ")[0:3] for c in plane.comments["x541"]] == [
        ["<p>Skôr.</p>"],
        ["<p>Tiket", "je", "zaradený"],
    ]
    assert plane.issues["x541"]["state"] == "s-ip"
