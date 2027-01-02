"""DEV-1346 — a graduated version's tickets carry the label of its new number in Plane; a finished one leaves none.

01.01.2027, after NEX Studio Visual 6.16.2 finished in Plane what PROD deploys had left: „Verzia: NEX DualBook 0.9.3“,
„Verzia: NEX Legal Watch 0.3.1“ and „Verzia: NEX Finance 0.7.2“ stayed — labels of versions graduated to 1.0.0 at
their first PROD, which the cleanup looked for under 1.0.0 and took as gone — and the two open tickets of Chat Desk
1.0.0 still said 0.2.1. Director: „Súhlasím, oprav DEV-1346 a DEV-1347“.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from backend.db.models.version_tickets import VersionTicket
from backend.services import deploy, graduation_labels, plane_tickets, version_labels
from backend.tests.fake_plane import FakePlane, P, gateway_for
from backend.tests.test_a_version_is_deployed_only_on_its_own_code import _Project

OLD, NEW = "Verzia: NEX Manager 0.9.3", "Verzia: NEX Manager 1.0.0"


@pytest.fixture
def plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    fake.labels.append({"id": "l-verzia", "name": "Verzia"})
    monkeypatch.setattr(plane_tickets, "background_gateway", lambda: gateway_for(fake))
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


@pytest.fixture
def project(db_session, tmp_path) -> _Project:
    return _Project(db_session, tmp_path)


def _label(plane: FakePlane, label_id: str, name: str) -> None:
    plane.labels.append({"id": label_id, "name": name, "parent": "l-verzia"})


def _ticket(db, plane: FakePlane, version, issue_id: str, *, labels: list[str], closed: bool = False) -> None:
    plane.issues[issue_id] = {"id": issue_id, "sequence_id": int(issue_id[1:]), "state": "s-review", "labels": labels}
    db.add(
        VersionTicket(
            version_id=version.id,
            plane_issue_id=issue_id,
            plane_identifier=f"DEV-{issue_id[1:]}",
            title=f"Tiket {issue_id}",
            closed_at=datetime.now(timezone.utc) if closed else None,
        )
    )
    db.flush()


def _graduated(db, project: _Project, plane: FakePlane, *, closed: bool = False, label: bool = True):
    """Version 0.9.3 whose two tickets carry its label, graduated to 1.0.0 at its first PROD (DEV-449)."""
    version = project.version("0.9.3", status="done")
    if label:
        _label(plane, "l-old", OLD)
    for issue_id in ("x801", "x802"):
        _ticket(db, plane, version, issue_id, labels=["l-task", "l-old"] if label else ["l-task"], closed=closed)
    deploy._graduate_version_record(db, version, "1.0.0")
    return version


def _version_labels(plane: FakePlane) -> dict[str, str]:
    return {lab["id"]: lab["name"] for lab in plane.labels if lab.get("parent") == "l-verzia"}


def _writes(plane: FakePlane) -> list[tuple[str, str]]:
    return [(r.method, r.url.path.removeprefix(P)) for r in plane.requests if r.method != "GET"]


@pytest.mark.asyncio
async def test_the_label_of_a_graduated_version_a_ticket_waits_in_is_renamed_to_its_new_number(
    db_session, project, plane
):
    version = _graduated(db_session, project, plane)

    assert await graduation_labels.follow_once(db_session) == []

    assert _version_labels(plane) == {"l-old": NEW}, "the tickets do not show the number the version carries"
    assert [plane.issues[i]["labels"] for i in ("x801", "x802")] == [["l-task", "l-old"]] * 2
    assert _writes(plane) == [("PATCH", "/labels/l-old/")]
    assert version.graduation_label_at is not None
    assert NEW == version_labels.label_of(project.project.name, version.version_number)

    # Settled once: the next pass asks Plane nothing.
    asked = len(plane.requests)
    assert await graduation_labels.follow_once(db_session) == []
    assert len(plane.requests) == asked

    # The PROD deploy's cleanup finds the label under the number it looks for.
    assert version_labels.tidy(plane_tickets.gateway, [NEW]).deleted == [NEW]
    assert _version_labels(plane) == {}


@pytest.mark.asyncio
async def test_the_label_of_a_finished_graduated_version_is_deleted(db_session, project, plane):
    version = _graduated(db_session, project, plane, closed=True)

    assert await graduation_labels.follow_once(db_session) == []

    assert _version_labels(plane) == {}, "the label of a version in PROD stayed in Plane for good"
    assert [plane.issues[i]["labels"] for i in ("x801", "x802")] == [["l-task"]] * 2
    assert _writes(plane) == [("DELETE", "/labels/l-old/")]
    assert version.graduation_label_at is not None


@pytest.mark.asyncio
async def test_when_the_new_number_has_its_label_already_the_open_tickets_move_to_it(db_session, project, plane):
    version = _graduated(db_session, project, plane)
    _label(plane, "l-new", NEW)
    _ticket(db_session, plane, version, "x803", labels=["l-new"])

    assert await graduation_labels.follow_once(db_session) == []

    assert _version_labels(plane) == {"l-new": NEW}
    assert [sorted(plane.issues[i]["labels"]) for i in ("x801", "x802", "x803")] == [["l-new", "l-task"]] * 2 + [
        ["l-new"]
    ]
    assert ("PATCH", "/labels/l-old/") not in _writes(plane), "Plane refuses a second label of one name"
    assert version.graduation_label_at is not None


@pytest.mark.asyncio
async def test_a_label_plane_does_not_have_leaves_nothing_to_do(db_session, project, plane):
    version = _graduated(db_session, project, plane, label=False)

    assert await graduation_labels.follow_once(db_session) == []

    assert _writes(plane) == []
    assert version.graduation_label_at is not None
    asked = len(plane.requests)
    assert await graduation_labels.follow_once(db_session) == []
    assert len(plane.requests) == asked


@pytest.mark.asyncio
async def test_plane_s_load_leaves_the_version_for_the_next_pass_without_a_word(db_session, project, plane):
    version = _graduated(db_session, project, plane)
    plane.throttle_after = 0

    assert await graduation_labels.follow_once(db_session) == [], "Plane's load is not a failure to tell"

    assert _version_labels(plane) == {"l-old": OLD}
    assert version.graduation_label_at is None

    plane.throttle_after = None
    assert await graduation_labels.follow_once(db_session) == []
    assert _version_labels(plane) == {"l-old": NEW}
    assert version.graduation_label_at is not None


@pytest.mark.asyncio
async def test_another_refusal_is_said_and_tried_again_on_the_next_pass(db_session, project, plane):
    version = _graduated(db_session, project, plane)
    plane.fail_writes = 500

    said = await graduation_labels.follow_once(db_session)

    assert said == [
        f"{project.project.slug} 1.0.0: štítok „{OLD}“ sa v Plane neupravil — Plane požiadavku odmietol: 500 nope"
    ]
    assert version.graduation_label_at is None

    plane.fail_writes = None
    assert await graduation_labels.follow_once(db_session) == []
    assert _version_labels(plane) == {"l-old": NEW}


@pytest.mark.asyncio
async def test_a_rename_plane_did_not_take_is_not_taken_as_done(db_session, project, plane):
    version = _graduated(db_session, project, plane)
    plane.ignore_patch = True

    [said] = await graduation_labels.follow_once(db_session)

    assert said.startswith(f"{project.project.slug} 1.0.0: štítok „{OLD}“ sa v Plane neupravil — ")
    assert version.graduation_label_at is None


@pytest.mark.asyncio
async def test_a_version_never_graduated_asks_plane_nothing(db_session, project, plane):
    version = project.version("0.9.3", status="done")
    _label(plane, "l-old", OLD)
    _ticket(db_session, plane, version, "x801", labels=["l-old"])

    assert await graduation_labels.follow_once(db_session) == []

    assert plane.requests == []
    assert _version_labels(plane) == {"l-old": OLD}


@pytest.mark.asyncio
async def test_an_archived_project_is_left_as_it_is(db_session, project, plane):
    _graduated(db_session, project, plane)
    project.project.status = "archived"
    db_session.flush()

    assert await graduation_labels.follow_once(db_session) == []

    assert plane.requests == []
    assert _version_labels(plane) == {"l-old": OLD}


def test_the_plane_follow_loop_puts_the_labels_of_graduated_versions_right(monkeypatch):
    """The follow runs in the loop that follows Plane every minute — without it, no label would ever change."""
    from backend import main
    from backend.services import prod_plane, uat_tickets, unfixed_tickets, vendor_report, version_tickets

    asked: list[str] = []

    async def _nothing(_db):
        return []

    async def _settle(_db):
        asked.append("graduated")
        return []

    async def _stop(_seconds):
        raise asyncio.CancelledError

    for module, name in (
        (version_tickets, "follow_reviews_once"),
        (uat_tickets, "follow_once"),
        (unfixed_tickets, "follow_once"),
        (vendor_report, "follow_once"),
        (prod_plane, "follow_once"),
    ):
        monkeypatch.setattr(module, name, _nothing)
    monkeypatch.setattr(graduation_labels, "follow_once", _settle)
    monkeypatch.setattr(main, "SessionLocal", lambda: type("S", (), {"close": lambda self: None})())
    monkeypatch.setattr(asyncio, "sleep", _stop)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._plane_follow_loop())

    assert asked == ["graduated"]
