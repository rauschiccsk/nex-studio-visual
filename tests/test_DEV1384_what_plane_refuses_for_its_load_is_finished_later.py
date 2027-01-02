"""DEV-1384 — what Plane refuses for its load when a version's ticket moves is finished by NEX Studio Visual itself,
and the requests of the key share one window.

02.01.2027 the founding of NEX Team Calendar 0.5.1 with 7 tickets came right after the 7 marks on „Nová verzia“: the
version had its tickets, but Plane answered 429 to 13 writes and the page said 13 times „Plane je práve preťažený …
skús to o chvíľu znova“ with nothing to try it with. Measured on a fake Plane the same day: the 7 marks sent 63
requests, the founding 82 — Plane keeps 100 a minute for a key. Director: „Súhlasím, založ tiket a oprav.“
"""

from __future__ import annotations

import asyncio
import importlib
import re
from collections import Counter
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select, text

from backend.db.models.version_tickets import PlaneFollowup, VersionTicket
from backend.services import plane_followups, plane_gateway, plane_tickets, version_tickets
from backend.services.plane_gateway import BUSY, PlaneGateway, PlaneThrottled
from backend.tests.fake_plane import KEY, FakePlane, gateway_for
from tests import founding
from tests.test_a_ticket_goes_into_a_version_or_starts_a_fast_fix import _issue, _new_version
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_project, _make_user

SEVEN = [f"x{n}" for n in range(31, 38)]


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    monkeypatch.setattr(plane_tickets, "background_gateway", lambda: gateway_for(fake))
    return fake


@pytest.fixture
def setup(db_session, plane):
    user = _make_user(db_session)
    user.first_name, user.last_name = "Zoltán", "Rausch"
    project = _make_project(db_session, user)
    project.plane_module_id = "m1"
    plane.modules += [{"id": "m1", "name": project.name}]
    for issue_id in SEVEN:
        _issue(plane, issue_id)
    db_session.commit()
    return user, project


def _label(plane: FakePlane, project, number: str) -> str:
    return next(lab["id"] for lab in plane.labels if lab["name"] == f"Verzia: {project.name} {number}")


def _comments(plane: FakePlane, issue_id: str) -> list[str]:
    return [c["comment_html"] for c in plane.comments.get(issue_id, [])]


def _assigned(project, number: str) -> str:
    return f"<p>Tiket je zaradený do verzie v{number} projektu {project.name}. Zaradil: Zoltán Rausch.</p>"


def _kept(db_session) -> list[PlaneFollowup]:
    return list(db_session.execute(select(PlaneFollowup).order_by(PlaneFollowup.seq)).scalars())


def _follow(db_session) -> list[str]:
    return asyncio.run(plane_followups.follow_once(db_session))


def _found(client, user, project, ticket_ids, number="2.0.0"):
    return founding.found_directly(client, project.id, headers=_bearer(user), number=number, ticket_ids=ticket_ids)


# ── fewer requests ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_marks_and_the_founding_of_seven_tickets_send_what_they_need(client, setup, plane, db_session):
    """Measured 02.01.2027: 63 requests for the 7 marks, 82 for the founding. What a register is made of is read once
    for every gateway, the relations of a ticket once for all the marks, the module's tickets once for the founding,
    and a ticket's column and label go in one write."""
    user, project = setup
    for k in range(1, 8):
        assert founding.ask(client, project.id, headers=_bearer(user), ticket_ids=SEVEN[:k]).status_code == 200
    marks = len(plane.requests)
    plane.requests.clear()

    assert _found(client, user, project, SEVEN).status_code == 201
    shapes = Counter(
        f"{r.method} {re.sub(r'/(x[0-9]+|m[0-9]|l-[a-z0-9-]+)/', '/<id>/', r.url.path.split('/projects/p1')[-1])}"
        for r in plane.requests
    )

    assert marks <= 20, f"the 7 marks sent {marks} requests"
    assert shapes["GET /modules/<id>/module-issues/"] <= 2, shapes
    assert shapes["PATCH /issues/<id>/"] == 7, "one write for the column and the label of each ticket"
    assert shapes["GET /work-items/<id>/relations/"] == 0, "the relations the marks read are kept"
    assert sum(shapes.values()) <= 45, shapes
    for issue_id in SEVEN:
        assert plane.issues[issue_id]["state"] == "s-ip"
        assert _label(plane, project, "2.0.0") in plane.issues[issue_id]["labels"]
        assert _comments(plane, issue_id) == [_assigned(project, "2.0.0")]


# ── one window for the key ──────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def clock(monkeypatch, plane):
    """The gateway's time and the fake Plane's, shared: a wait moves it on."""
    now = [1000.0]
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    plane.clock = lambda: now[0]
    _issue(plane, "x31")
    monkeypatch.setattr(plane_gateway.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(plane_gateway.time, "sleep", sleep)
    return slept


def test_a_burst_over_the_keys_limit_waits_for_room_and_plane_never_refuses_it(plane, clock, monkeypatch):
    plane.limit = 5
    monkeypatch.setattr(plane_gateway.settings, "plane_budget_wait_seconds", 120)
    gateway = gateway_for(plane)

    for _ in range(12):
        gateway.get_ticket("x31")

    assert plane.answers == [200] * 13, "the register once, the ticket 12 times"
    # The first answer taught the window (5); the 6th request and the 11th waited for the oldest to leave it.
    assert clock == [pytest.approx(60.0), pytest.approx(60.0)]


def test_the_window_is_learned_from_plane_and_a_request_past_the_wait_is_not_sent(plane, clock):
    plane.limit = 3
    gateway = gateway_for(plane)
    gateway.get_ticket("x31")  # the register, then the ticket
    gateway.get_ticket("x31")

    with pytest.raises(PlaneThrottled) as refused:
        gateway.get_ticket("x31")

    assert str(refused.value) == BUSY
    assert len(plane.requests) == 3, "room comes in 60 s, later than a request may wait — it was not sent"
    assert clock == []


def test_plane_s_429_closes_the_window_for_its_retry_after(plane, clock):
    gateway = gateway_for(plane)
    gateway.project()
    plane.status, plane.retry_after = 429, 5
    with pytest.raises(PlaneThrottled):
        gateway.get_ticket("x31")
    plane.status = None

    gateway.get_ticket("x31")

    assert clock == [pytest.approx(5.0)]
    assert plane.answers == [200, 429, 200]


def test_a_run_in_the_background_leaves_room_for_a_persons_request(plane, clock):
    plane.limit = 4
    background = PlaneGateway(
        base_url="http://plane.test",
        token=KEY,
        workspace="icc",
        project_identifier="DEV",
        client=httpx.Client(transport=httpx.MockTransport(plane.handler)),
        share=0.5,
    )
    background.get_ticket("x31")  # the register, then the ticket: half of the window of 4
    with pytest.raises(PlaneThrottled):
        background.get_ticket("x31")

    gateway_for(plane).get_ticket("x31")  # the same key, a person's request

    assert plane.answers == [200, 200, 200]
    assert clock == []


# ── finished later, said to nobody ──────────────────────────────────────────────────────────────────────────────────


def test_the_founding_plane_refuses_for_its_load_says_nothing_and_the_loop_finishes_it(
    client, setup, plane, db_session
):
    user, project = setup
    tickets = SEVEN[:3]
    plane.fail_writes = 429

    r = _found(client, user, project, tickets)

    assert r.status_code == 201, r.text
    assert [t["plane_warning"] for t in r.json()["tickets"]] == [None, None, None]
    assert BUSY not in r.text
    assert [row.plane_identifier for row in _kept(db_session)] == ["DEV-31", "DEV-32", "DEV-33"]
    assert all(plane.issues[i]["state"] == "s-todo" for i in tickets)

    plane.fail_writes = None
    assert _follow(db_session) == []

    for issue_id in tickets:
        assert plane.issues[issue_id]["state"] == "s-ip"
        assert _label(plane, project, "2.0.0") in plane.issues[issue_id]["labels"]
        assert _comments(plane, issue_id) == [_assigned(project, "2.0.0")]
    assert all(row.finished_at is not None and row.steps == [] for row in _kept(db_session))
    asked = len(plane.requests)
    assert _follow(db_session) == []
    assert len(plane.requests) == asked, "nothing is left, nothing is asked"


def test_the_comment_plane_took_is_not_written_again(client, setup, plane, db_session):
    user, project = setup
    plane.throttle_after = None
    original = plane._answer

    def the_column_refused(request):
        if request.method == "PATCH" and plane.fail_writes is None and not getattr(plane, "patched", False):
            plane.patched = True
            return plane._throttled()
        return original(request)

    plane._answer = the_column_refused
    r = _found(client, user, project, ["x31"])
    assert r.status_code == 201 and r.json()["tickets"][0]["plane_warning"] is None

    (row,) = _kept(db_session)
    assert [step["do"] for step in row.steps] == ["update"]
    assert _follow(db_session) == []
    assert _comments(plane, "x31") == [_assigned(project, "2.0.0")]
    assert plane.issues["x31"]["state"] == "s-ip"


def test_a_ticket_taken_out_while_its_move_in_waits_ends_taken_out(client, setup, plane, db_session):
    user, project = setup
    version = _new_version(db_session, project)
    plane.fail_writes = 429
    into = client.post(
        f"/api/v1/projects/{project.slug}/plane-tickets/x31/version",
        headers=_bearer(user),
        json={"version_id": str(version.id)},
    )
    assert into.status_code == 200 and into.json()["plane_warning"] is None
    plane.fail_writes = None

    url = f"/api/v1/projects/{project.slug}/plane-tickets/x31/version/{version.id}"
    out = client.delete(url, headers=_bearer(user))

    assert out.status_code == 200 and out.json()["plane_warning"] is None
    assert [len(row.steps) for row in _kept(db_session)] == [2, 3], "the removal waits for the move in"
    assert plane.issues["x31"]["state"] == "s-todo" and _comments(plane, "x31") == []

    assert _follow(db_session) == []

    assert plane.issues["x31"]["state"] == "s-todo"
    assert not [lab for lab in plane.labels if lab["name"].startswith("Verzia: ")], "its last ticket took the label"
    assert [c.split(". ")[0] for c in _comments(plane, "x31")] == [
        f"<p>Tiket je zaradený do verzie v2.0.0 projektu {project.name}",
        f"<p>Tiket je vyradený z verzie v2.0.0 projektu {project.name}",
    ]


def test_a_cancelled_version_keeps_what_plane_refused_for_its_load(client, setup, plane, db_session):
    user, project = setup
    r = _found(client, user, project, ["x31"])
    assert r.status_code == 201
    plane.fail_writes = 429

    cancelled = client.delete(f"/api/v1/versions/{r.json()['id']}", headers=_bearer(user))

    assert cancelled.status_code == 200, cancelled.text
    assert BUSY not in cancelled.text
    (row,) = _kept(db_session)
    assert row.plane_identifier == "DEV-31"
    assert [step["do"] for step in row.steps] == ["comment", "update", "delete_label"]
    plane.fail_writes = None
    assert _follow(db_session) == []
    assert plane.issues["x31"]["state"] == "s-todo"
    assert not [lab for lab in plane.labels if lab["name"].startswith("Verzia: ")]


def test_a_cancelled_versions_ticket_whose_move_in_waits_ends_back_in_todo(client, setup, plane, db_session):
    user, project = setup
    plane.fail_writes = 429
    r = _found(client, user, project, ["x31"])
    assert r.status_code == 201
    plane.fail_writes = None

    cancelled = client.delete(f"/api/v1/versions/{r.json()['id']}", headers=_bearer(user))

    assert cancelled.status_code == 200 and cancelled.json()["plane_warning"] is None
    assert _comments(plane, "x31") == [], "the cancel waits for the move in"
    assert _follow(db_session) == []
    assert plane.issues["x31"]["state"] == "s-todo"
    assert [c.split(" ")[0] for c in _comments(plane, "x31")] == ["<p>Tiket", "<p>Verzia"]


def test_another_failure_in_the_loop_waits_longer_each_time_and_at_last_is_left(setup, plane, db_session, monkeypatch):
    monkeypatch.setattr(plane_followups.settings, "plane_followup_attempts", 2)
    plane_followups.keep(db_session, "x31", "DEV-31", [plane_followups.comment("Prvá.")])
    plane_followups.keep(db_session, "x31", "DEV-31", [plane_followups.comment("Druhá.")])
    db_session.commit()
    plane.fail_writes = 503

    assert _follow(db_session) == ["Tiket DEV-31 sa v Plane nedokončil: Plane požiadavku odmietol: 503 nope"]
    first, second = _kept(db_session)
    assert first.attempts == 1 and first.gave_up_at is None and first.steps == [plane_followups.comment("Prvá.")]
    assert second.attempts == 0, "the later steps of the ticket waited for the earlier"

    plane.fail_writes = None
    assert _follow(db_session) == []
    assert _comments(plane, "x31") == [], "the earlier steps are not due yet and hold the later ones"

    plane.fail_writes = 503
    first.due_at = first.created_at
    db_session.commit()
    assert len(_follow(db_session)) == 1
    assert first.attempts == 2 and first.gave_up_at is not None and first.last_error.endswith("503 nope")


# ── the moves the migration left to be finished (NEX Team Calendar 0.5.1) ────────────────────────────────────────────


def _linked(db_session, version, issue_id: str, user) -> VersionTicket:
    link = VersionTicket(
        version_id=version.id,
        plane_issue_id=issue_id,
        plane_identifier=f"DEV-{issue_id.removeprefix('x')}",
        title=f"Tiket {issue_id}",
        added_by=user.id,
    )
    db_session.add(link)
    db_session.flush()
    return link


def test_the_migration_finishes_the_moves_429_left_and_only_reads_the_others(setup, plane, db_session):
    user, project = setup
    version = _new_version(db_session, project, "0.5.1")
    left_in_todo = _linked(db_session, version, "x31", user)
    moved_no_label = _linked(db_session, version, "x32", user)
    moved = _linked(db_session, version, "x33", user)
    commented = _linked(db_session, version, "x34", user)
    built = _linked(db_session, _new_version(db_session, project, "0.5.0"), "x35", user)
    built.built_at = datetime.now(timezone.utc)
    plane.issues["x35"]["state"] = "s-review"
    closed = _linked(db_session, _new_version(db_session, project, "0.4.0"), "x36", user)
    closed.closed_at = datetime.now(timezone.utc)
    plane.comments["x34"] = [{"comment_html": _assigned(project, "0.5.1")}]
    plane.issues["x32"]["state"] = "s-ip"
    plane.issues["x33"]["state"] = "s-ip"
    label = {"id": "l-v051", "name": f"Verzia: {project.name} 0.5.1", "parent": "l-group"}
    plane.labels += [{"id": "l-group", "name": "Verzia"}, label]
    plane.issues["x33"]["labels"].append("l-v051")
    db_session.commit()
    migration = importlib.import_module("migrations.versions.205_what_plane_refused_for_its_load_is_finished_later")
    db_session.execute(text(migration.ENSURE_OPEN_LINKS))
    db_session.commit()
    plane.requests.clear()

    assert _follow(db_session) == []

    assert plane.issues["x31"]["state"] == "s-ip"
    assert "l-v051" in plane.issues["x31"]["labels"]
    assert _comments(plane, "x31") == [_assigned(project, "0.5.1")]
    assert plane.issues["x32"]["labels"].count("l-v051") == 1 and _comments(plane, "x32") == []
    assert plane.issues["x34"]["state"] == "s-ip"
    assert _comments(plane, "x34") == [_assigned(project, "0.5.1")], "the comment Plane took is not written again"
    label_050 = _label(plane, project, "0.5.0")
    assert plane.issues["x35"]["state"] == "s-review" and label_050 in plane.issues["x35"]["labels"]
    assert _comments(plane, "x35") == [], "a ticket built already only gets the label it is missing"
    assert plane.issues["x36"]["state"] == "s-todo" and _comments(plane, "x36") == []
    assert not [lab for lab in plane.labels if lab["name"].endswith(" 0.4.0")], "a ticket closed by PROD is left"
    assert _comments(plane, "x33") == []
    writes = [r for r in plane.requests if r.method != "GET" and r.url.path.rstrip("/").endswith("x33")]
    assert writes == [], "a ticket whose move happened is only read"
    assert {left_in_todo.id, moved_no_label.id, moved.id, commented.id}
    assert len(_kept(db_session)) == 5, "every link not closed by PROD, once"
    assert all(row.finished_at is not None for row in _kept(db_session))


# ── the rule: a move of a version's ticket never says Plane's load ─────────────────────────────────────────────────


@pytest.mark.parametrize("event", sorted(version_tickets.MOVES))
def test_no_move_of_a_versions_ticket_says_plane_s_load(plane, event):
    """Every move :data:`version_tickets.MOVES` knows, as the steps it is done by: Plane refusing everything for its
    load is said by none — all is left for the Plane-follow loop."""
    words = {"version": "v1.0.0", "project": "P", "who": "X", "customer": "C", "older": "v0.9.0"}
    moves = version_tickets.steps(event, carry="Verzia: P 1.0.0", **words)
    plane.status = 429

    out = plane_followups.run(gateway_for(plane), "x31", "DEV-31", moves, moved=version_tickets.moved_failed("DEV-31"))

    assert out.said == [] and out.busy and out.left == moves
