"""DEV-621 — a PROD deploy closes the tickets of the older versions of the project that the deployed version contains.

03.12.2026, at the review of the DEV tickets: NEX Inbox runs 1.10.4 in PROD; 1.11.0 (DEV-358, DEV-403) and 1.12.0
(DEV-500, DEV-501, DEV-502) wait in UAT and 2.0.0 is being built on top of them. A PROD deploy closed only the tickets
of the version deployed (DEV-455), so once 2.0.0 went to PROD those five would have stayed open for good — as DEV-572
of NEX DualBook 0.2.1, which 0.2.2 contains. Director: „Súhlasím“.

What a version contains, git says (the older version's commit is an ancestor of the deployed one), never the order of
the numbers. The repository is real.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.db.models.version_tickets import VersionTicket
from backend.services import deploy, plane_tickets
from backend.services import deploy as deploy_service
from backend.tests.fake_plane import FakePlane, gateway_for
from backend.tests.test_a_version_is_deployed_only_on_its_own_code import (
    _commit,
    _customer,
    _git,
    _Project,
    _running,
)

MAGERSTAV = type("C", (), {"name": "MÁGERSTAV"})()


@pytest.fixture
def plane(monkeypatch) -> FakePlane:
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


@pytest.fixture
def nex_inbox(db_session, tmp_path, monkeypatch) -> _Project:
    from backend.services import claude_agent

    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    return _Project(db_session, tmp_path)


def _issue(plane: FakePlane, issue_id: str, state: str = "s-ip") -> None:
    plane.issues[issue_id] = {"id": issue_id, "sequence_id": int(issue_id.removeprefix("x")), "state": state}


def _solves(db, version, issue_id: str) -> None:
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


def _closed(db) -> dict[str, bool]:
    return {t.plane_issue_id: t.closed_at is not None for t in db.execute(select(VersionTicket)).scalars()}


def _the_3_december_project(db, p: _Project, plane: FakePlane):
    """1.9.0 went to PROD before the cockpit closed tickets (its ticket is Done by hand); 1.11.0 and 1.12.0 wait in UAT;
    2.0.0 is built on top of them; 1.10.9 was built on a branch 2.0.0 does not contain."""
    first = _commit(p.repo, {"app.py": "v = '1.9.0'\n"}, "1.9.0")
    _git(p.repo, "checkout", "-q", "-b", "side")
    side = _commit(p.repo, {"side.py": "x = 1\n"}, "1.10.9 on a branch")
    _git(p.repo, "checkout", "-q", "main")
    a = _commit(p.repo, {"app.py": "v = '1.11.0'\n"}, "1.11.0")
    b = _commit(p.repo, {"app.py": "v = '1.12.0'\n"}, "1.12.0")
    c = _commit(p.repo, {"app.py": "v = '2.0.0'\n"}, "2.0.0")
    versions = {
        "1.9.0": p.version("1.9.0", status="done", anchor=first),
        "1.10.9": p.version("1.10.9", status="done", anchor=side),
        "1.11.0": p.version("1.11.0", status="done", anchor=a),
        "1.12.0": p.version("1.12.0", status="done", anchor=b),
        "2.0.0": p.version("2.0.0", status="done", anchor=c),
    }
    for number, issue_id, state in (
        ("1.9.0", "x108", "s-done"),
        ("1.10.9", "x109", "s-ip"),
        ("1.11.0", "x358", "s-ip"),
        ("1.11.0", "x403", "s-ip"),
        ("1.12.0", "x500", "s-ip"),
        ("2.0.0", "x583", "s-ip"),
    ):
        _issue(plane, issue_id, state)
        _solves(db, versions[number], issue_id)
    return versions, c


async def _close(db, p: _Project, version, commit: str) -> list[str]:
    return await deploy._close_version_tickets(db, version, "2.0.0", MAGERSTAV, repo=p.repo, commit=commit)


@pytest.mark.asyncio
async def test_the_tickets_of_the_versions_the_deployed_one_contains_close_with_it(db_session, nex_inbox, plane):
    versions, deployed = _the_3_december_project(db_session, nex_inbox, plane)

    assert await _close(db_session, nex_inbox, versions["2.0.0"], deployed) == []

    assert {i: plane.issues[i]["state"] for i in ("x358", "x403", "x500", "x583")} == dict.fromkeys(
        ("x358", "x403", "x500", "x583"), "s-done"
    )
    assert _comments(plane, "x358") == [
        "<p>Verzia v1.11.0, ktorá tiket rieši, je súčasťou verzie v2.0.0, ktorá je nasadená na PROD u zákazníka "
        "MÁGERSTAV.</p>"
    ]
    assert _comments(plane, "x500") == [
        "<p>Verzia v1.12.0, ktorá tiket rieši, je súčasťou verzie v2.0.0, ktorá je nasadená na PROD u zákazníka "
        "MÁGERSTAV.</p>"
    ]
    assert _comments(plane, "x583") == [
        "<p>Verzia v2.0.0, ktorá tiket rieši, je nasadená na PROD u zákazníka MÁGERSTAV.</p>"
    ]
    assert _closed(db_session) == {
        "x108": True,
        "x109": False,
        "x358": True,
        "x403": True,
        "x500": True,
        "x583": True,
    }


@pytest.mark.asyncio
async def test_a_version_on_another_branch_keeps_its_ticket_open(db_session, nex_inbox, plane):
    versions, deployed = _the_3_december_project(db_session, nex_inbox, plane)

    await _close(db_session, nex_inbox, versions["2.0.0"], deployed)

    assert plane.issues["x109"]["state"] == "s-ip"
    assert _comments(plane, "x109") == []


@pytest.mark.asyncio
async def test_a_ticket_already_closed_in_plane_is_only_recorded(db_session, nex_inbox, plane):
    versions, deployed = _the_3_december_project(db_session, nex_inbox, plane)
    plane.issues["x403"]["state"] = "s-cancelled"

    await _close(db_session, nex_inbox, versions["2.0.0"], deployed)

    assert _comments(plane, "x108") == [], "a ticket closed long ago got a comment"
    assert plane.issues["x108"]["state"] == "s-done"
    assert _comments(plane, "x403") == [] and plane.issues["x403"]["state"] == "s-cancelled"
    assert _closed(db_session)["x108"] is True and _closed(db_session)["x403"] is True


@pytest.mark.asyncio
async def test_a_second_prod_deploy_closes_nothing_again(db_session, nex_inbox, plane):
    versions, deployed = _the_3_december_project(db_session, nex_inbox, plane)
    await _close(db_session, nex_inbox, versions["2.0.0"], deployed)
    before = {i: len(_comments(plane, i)) for i in plane.issues}
    asked = len(plane.requests)

    assert await _close(db_session, nex_inbox, versions["2.0.0"], deployed) == []

    assert {i: len(_comments(plane, i)) for i in plane.issues} == before
    assert [r.url.path for r in plane.requests[asked:]] == [], "Plane was asked about tickets already closed"


@pytest.mark.asyncio
async def test_an_older_ticket_plane_did_not_close_stays_open_for_the_cockpit_to_finish(db_session, nex_inbox, plane):
    """DEV-1344: one sentence of information names every ticket left; each stays open for ``prod_plane``."""
    versions, deployed = _the_3_december_project(db_session, nex_inbox, plane)
    plane.status = 503

    notices = await _close(db_session, nex_inbox, versions["2.0.0"], deployed)

    assert [n.kind for n in notices] == ["information"]
    left = notices[0].split("neuzavreté tikety ", 1)[1].split(". ", 1)[0]
    assert sorted(left.split(", ")) == ["DEV-108", "DEV-358", "DEV-403", "DEV-500", "DEV-583"]
    assert not any(_closed(db_session).values())


@pytest.mark.asyncio
async def test_the_prod_deploy_closes_the_tickets_of_the_versions_it_contains(
    db_session, nex_inbox, plane, monkeypatch
):
    """Through the deploy itself: the commit it builds decides what it contains."""
    from backend.services import ci_status

    versions, _deployed = _the_3_december_project(db_session, nex_inbox, plane)
    customer = _customer(db_session, nex_inbox, "mager")
    _running(db_session, customer, "1.10.4", "prod")

    async def _up(**_kwargs):
        return True, "OK", "https://mager-inbox.icc.sk"

    async def _green(root, sha=None, *, cerstvy=False):
        return ci_status.StavZostavenia("green", "CI zelené", sha, 0.0)

    monkeypatch.setattr(ci_status, "stav_commitu", _green)
    _running(db_session, customer, "2.0.0", "uat")
    deploy_service.accept(db_session, customer.id, "2.0.0", nex_inbox.owner.id)

    event, _url, _bumped = await deploy_service.deploy(
        db_session,
        customer.id,
        version_number="2.0.0",
        environment="prod",
        actor_id=nex_inbox.owner.id,
        deploy_runner=_up,
    )

    assert event.status == "ok"
    assert _closed(db_session) == {
        "x108": True,
        "x109": False,
        "x358": True,
        "x403": True,
        "x500": True,
        "x583": True,
    }
    assert _comments(plane, "x403")[-1].startswith("<p>Verzia v1.11.0, ktorá tiket rieši, je súčasťou verzie v2.0.0")
