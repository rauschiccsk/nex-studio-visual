"""DEV-622 — once a version's build reaches Hotovo, its tickets go to In Review: they wait for the UAT check and PROD.

03.12.2026, at the review of the DEV tickets: six tickets of versions built long before (NEX Inbox 1.12.0, NEX
Knowledge 1.2.0, NEX DualBook 0.2.1, Orthodox Register 0.1.0) stood in In Progress, as if someone still worked on them
— the cockpit moved a version's tickets only when they went in and when the version ran on PROD. Director, on moving
them to In Review at Hotovo: „Súhlasím“.

Hotovo writes it in the same step; Plane is told apart, by the background follow — a build never waits for Plane or
fails on it, and a ticket Plane did not take is tried again on the next pass.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from backend.db.models.version_tickets import VersionTicket
from backend.services import plane_tickets, version_tickets
from backend.services.plane_gateway import PlaneNotFound
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_conversation_hotovo import (  # noqa: F401 — the autouse fixture keeps the process state clean
    _clean_process_state,
    _make_version,
    _seed_ready_for_hotovo,
    _sign_hotovo,
    _stub_repo_head,
)

WAITS = "<p>Verzia v{n}, ktorá tiket rieši, je postavená a overená — čaká na skúšku v UAT a nasadenie do PROD.</p>"


@pytest.fixture
def plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


def _ticket(db, plane: FakePlane, version, issue_id: str, state: str = "s-ip") -> None:
    plane.issues[issue_id] = {"id": issue_id, "sequence_id": int(issue_id.removeprefix("x")), "state": state}
    db.add(
        VersionTicket(
            version_id=version.id,
            plane_issue_id=issue_id,
            plane_identifier=f"DEV-{issue_id.removeprefix('x')}",
            title=f"Tiket {issue_id}",
        )
    )
    db.flush()


def _comments(plane: FakePlane, issue_id: str) -> list[str]:
    return [c["comment_html"] for c in plane.comments.get(issue_id, [])]


def _link(db, issue_id: str) -> VersionTicket:
    return db.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == issue_id)).scalar_one()


async def _built(db, plane: FakePlane, monkeypatch, *tickets: tuple[str, str]):
    """A version with ``tickets`` whose Manažér signs Hotovo — the real ending, through ``apply_action``."""
    version, _project = _make_version(db)
    for issue_id, state in tickets:
        _ticket(db, plane, version, issue_id, state)
    _seed_ready_for_hotovo(db, version.id)
    _stub_repo_head(monkeypatch, "abc123")
    await _sign_hotovo(db, version.id)
    return version


async def test_hotovo_moves_the_versions_tickets_to_in_review_with_why(db_session, plane, monkeypatch):
    version = await _built(db_session, plane, monkeypatch, ("x500", "s-ip"), ("x501", "s-ip"))
    assert plane.requests == [], "Hotovo asked Plane — the build would wait for it"
    assert _link(db_session, "x500").built_at is not None

    assert await version_tickets.follow_reviews_once(db_session) == []

    assert {i: plane.issues[i]["state"] for i in ("x500", "x501")} == {"x500": "s-review", "x501": "s-review"}
    assert _comments(plane, "x500") == [WAITS.format(n=version.version_number)]
    assert _link(db_session, "x501").review_followed_at is not None


async def test_each_ticket_moves_once(db_session, plane, monkeypatch):
    await _built(db_session, plane, monkeypatch, ("x500", "s-ip"))
    await version_tickets.follow_reviews_once(db_session)
    asked = len(plane.requests)

    assert await version_tickets.follow_reviews_once(db_session) == []

    assert plane.requests[asked:] == [], "Plane was asked again about a ticket already moved"
    assert len(_comments(plane, "x500")) == 1


async def test_a_ticket_closed_meanwhile_is_not_moved(db_session, plane, monkeypatch):
    await _built(db_session, plane, monkeypatch, ("x500", "s-done"), ("x501", "s-cancelled"))

    await version_tickets.follow_reviews_once(db_session)

    assert {i: plane.issues[i]["state"] for i in ("x500", "x501")} == {"x500": "s-done", "x501": "s-cancelled"}
    assert _comments(plane, "x500") == [] and _comments(plane, "x501") == []
    assert _link(db_session, "x500").review_followed_at is not None


async def test_a_ticket_a_prod_deploy_closed_is_not_asked_about(db_session, plane, monkeypatch):
    await _built(db_session, plane, monkeypatch, ("x500", "s-done"))
    _link(db_session, "x500").closed_at = datetime.now(timezone.utc)
    db_session.flush()

    assert await version_tickets.follow_reviews_once(db_session) == []

    assert plane.requests == []


async def test_a_version_finished_before_moves_nothing(db_session, plane):
    version, _project = _make_version(db_session)
    _ticket(db_session, plane, version, "x403")
    version.status = "done"
    db_session.flush()

    assert await version_tickets.follow_reviews_once(db_session) == []

    assert plane.requests == [] and plane.issues["x403"]["state"] == "s-ip"


async def test_a_ticket_plane_did_not_take_is_tried_again(db_session, plane, monkeypatch):
    version = await _built(db_session, plane, monkeypatch, ("x500", "s-ip"))
    plane.status = 503

    warnings = await version_tickets.follow_reviews_once(db_session)

    assert len(warnings) == 1 and warnings[0].startswith(
        f"Tiket DEV-500 sa po stavbe verzie v{version.version_number} neposunul"
    )
    assert _link(db_session, "x500").review_followed_at is None
    plane.status = None

    assert await version_tickets.follow_reviews_once(db_session) == []

    assert plane.issues["x500"]["state"] == "s-review"
    assert _comments(plane, "x500") == [WAITS.format(n=version.version_number)]


async def test_a_ticket_gone_from_plane_is_not_asked_about_again(db_session, plane, monkeypatch):
    version = await _built(db_session, plane, monkeypatch, ("x500", "s-ip"))

    def _gone(issue_id):
        raise PlaneNotFound("Tiket v Plane nie je.")

    def _factory():
        gateway = gateway_for(plane)
        gateway.get_ticket = _gone
        return gateway

    monkeypatch.setattr(plane_tickets, "gateway", _factory)

    warnings = await version_tickets.follow_reviews_once(db_session)

    assert warnings == [f"Tiket DEV-500 verzie v{version.version_number} v Plane už nie je."]
    assert _link(db_session, "x500").review_followed_at is not None


def test_the_running_cockpit_follows_the_built_versions(monkeypatch):
    """The follow runs in the app's life cycle — switched on, the cockpit's start begins its passes."""
    import time

    from fastapi.testclient import TestClient

    from backend.config.settings import settings
    from backend.main import app

    passes: list[object] = []

    async def _pass(db):
        passes.append(db)
        return []

    monkeypatch.setattr(version_tickets, "follow_reviews_once", _pass)
    monkeypatch.setattr(settings, "version_ticket_review_enabled", True)
    with TestClient(app):
        deadline = time.monotonic() + 5
        while not passes and time.monotonic() < deadline:
            time.sleep(0.05)

    assert passes, "the cockpit started without the review follow"
