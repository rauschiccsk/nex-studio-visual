"""DEV-1344 — what a PROD deploy did not get into Plane, NEX Studio Visual finishes later by itself.

01.01.2027 NEX Legal Watch 1.0.0 went to PROD at ICC s.r.o. and its page said nine times „Plane je práve preťažený
(príliš veľa požiadaviek) — skús to o chvíľu znova“: four tickets stayed In Review, five version labels stayed, and
nothing would ever try again but another PROD deploy. NEX DualBook 1.0.0 had left 52 tickets so. Director: „Súhlasím,
založ tikety a oprav“.

The deploy stops asking at Plane's first 429, keeps what is left on its record and says so as information; the
Plane-follow loop finishes it with its requests spaced and says what it finished in place of it. The repository is
real, as in DEV-621's test of the tickets of the versions a PROD deploy contains.
"""

from __future__ import annotations

import importlib
import re
from datetime import datetime, timedelta, timezone

import pytest

from backend.config.settings import settings
from backend.services import ci_status, plane_tickets, prod_plane
from backend.services import deploy as deploy_service
from backend.tests.fake_plane import FakePlane, gateway_for
from backend.tests.test_a_prod_deploy_closes_the_tickets_of_the_versions_it_contains import (  # noqa: F401 — fixtures
    _closed,
    _comments,
    _the_3_december_project,
    nex_inbox,
    plane,
)
from backend.tests.test_a_version_is_deployed_only_on_its_own_code import _customer, _running

OPEN_LEFT = ["DEV-108", "DEV-358", "DEV-403", "DEV-500", "DEV-583"]


@pytest.fixture
def spaced(monkeypatch, plane):  # noqa: F811 — the fixture imported above
    """The follow's spaced door leads to the same fake Plane — without the spacing, the test does not wait."""
    monkeypatch.setattr(plane_tickets, "background_gateway", lambda: gateway_for(plane))
    return plane


def _labels(fake: FakePlane, project_name: str) -> None:
    fake.labels.append({"id": "l-verzia", "name": "Verzia"})
    for number in ("1.9.0", "1.10.9", "1.11.0", "1.12.0", "2.0.0"):
        fake.labels.append({"id": f"l-{number}", "name": f"Verzia: {project_name} {number}", "parent": "l-verzia"})


def _version_labels(fake: FakePlane) -> list[str]:
    return sorted(lab["name"] for lab in fake.labels if lab.get("parent") == "l-verzia")


async def _deploy_to_prod(db, p, monkeypatch):
    """The PROD deploy of NEX Inbox 2.0.0 at MÁGERSTAV through the deploy itself."""

    async def _up(**_kwargs):
        return True, "OK", "https://mager-inbox.icc.sk"

    async def _green(root, sha=None, *, cerstvy=False):
        return ci_status.StavZostavenia("green", "CI zelené", sha, 0.0)

    monkeypatch.setattr(ci_status, "stav_commitu", _green)
    customer = _customer(db, p, "mager")
    _running(db, customer, "1.10.4", "prod")
    _running(db, customer, "2.0.0", "uat")
    deploy_service.accept(db, customer.id, "2.0.0", p.owner.id)
    event, _url, _bumped = await deploy_service.deploy(
        db, customer.id, version_number="2.0.0", environment="prod", actor_id=p.owner.id, deploy_runner=_up
    )
    return event


def _left_said(event) -> str:
    [said] = [s for s in event.information if s.startswith("V Plane sa pri nasadení nedokončilo:")]
    return said


def _tickets_in(sentence: str) -> list[str]:
    listed = re.split(r";|\. |\)", sentence.split("tikety ", 1)[1], maxsplit=1)[0]
    return sorted(listed.split(", "))


@pytest.mark.asyncio
async def test_plane_loaded_at_the_deploy_stops_the_round_and_the_cockpit_finishes_it_by_itself(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    versions, _deployed = _the_3_december_project(db_session, nex_inbox, spaced)
    _labels(spaced, nex_inbox.project.name)
    spaced.status = 429
    asked = len(spaced.requests)

    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)

    assert event.status == "ok"
    assert len(spaced.requests) - asked == 1, "the deploy went on asking a Plane that refuses"
    said = _left_said(event)
    assert _tickets_in(said) == OPEN_LEFT
    assert said.endswith(f"{prod_plane.BUSY_WHY} NEX Studio Visual to dokončí sám — netreba nič robiť.")
    assert not [w for w in event.warnings if "Plane" in w], "the Manažér is told to do something he need not"
    assert event.plane_due_at is not None

    # Plane calm again: the next pass of the Plane-follow loop finishes it all.
    spaced.status = None
    assert await prod_plane.follow_once(db_session) == []

    assert {i: spaced.issues[i]["state"] for i in ("x108", "x358", "x403", "x500", "x583")} == {
        "x108": "s-done",  # closed by hand long ago — only recorded
        "x358": "s-done",
        "x403": "s-done",
        "x500": "s-done",
        "x583": "s-done",
    }
    assert _comments(spaced, "x583") == [
        "<p>Verzia v2.0.0, ktorá tiket rieši, je nasadená na PROD u zákazníka MAGER.</p>"
    ]
    assert [len(_comments(spaced, i)) for i in ("x108", "x358", "x403", "x500")] == [0, 1, 1, 1]
    assert _closed(db_session) == {
        "x108": True,
        "x109": False,
        "x358": True,
        "x403": True,
        "x500": True,
        "x583": True,
    }
    assert _version_labels(spaced) == [f"Verzia: {nex_inbox.project.name} 1.10.9"], "a finished version kept its label"
    assert event.plane_due_at is None and event.plane_left is None
    assert said not in event.information
    [done] = [s for s in event.information if s.startswith("NEX Studio Visual v Plane dokončil")]
    assert _tickets_in(done) == OPEN_LEFT
    deleted = done.split("zmazané štítky ", 1)[1].split(") — ", 1)[0]
    name = nex_inbox.project.name
    assert sorted(deleted.split(", ")) == [f"„Verzia: {name} {n}“" for n in ("1.11.0", "1.12.0", "1.9.0", "2.0.0")]

    # Nothing is left: the next pass asks Plane nothing.
    asked = len(spaced.requests)
    assert await prod_plane.follow_once(db_session) == []
    assert len(spaced.requests) == asked


@pytest.mark.asyncio
async def test_a_ticket_closed_in_plane_meanwhile_gets_no_second_comment(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    """A round cut off after Plane took a ticket — or a person closed it — is not commented on again."""
    _the_3_december_project(db_session, nex_inbox, spaced)
    spaced.status = 429
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    spaced.status = None
    spaced.issues["x583"]["state"] = "s-done"

    assert await prod_plane.follow_once(db_session) == []

    assert _comments(spaced, "x583") == []
    assert _closed(db_session)["x583"] is True
    assert event.plane_due_at is None


@pytest.mark.asyncio
async def test_plane_loaded_again_in_the_follow_leaves_the_rest_for_the_next_pass(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    _the_3_december_project(db_session, nex_inbox, spaced)
    spaced.status = 429
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    spaced.status = None
    asked = len(spaced.requests)
    spaced.throttle_after = asked + 8  # enough for a ticket or two, not for all

    assert await prod_plane.follow_once(db_session) == [], "Plane's load is no failure to report"

    assert len(spaced.requests) - asked == 9, "the pass went on asking a Plane that refuses"
    assert event.plane_attempts == 0
    assert event.plane_due_at is not None and event.plane_due_at <= datetime.now(timezone.utc)
    assert 0 < sum(_closed(db_session).values()) < 6

    spaced.throttle_after = None
    assert await prod_plane.follow_once(db_session) == []
    assert event.plane_due_at is None
    assert sum(_closed(db_session).values()) == 5


@pytest.mark.asyncio
async def test_another_failure_waits_longer_each_time_and_at_last_the_manazer_is_told(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    monkeypatch.setattr(settings, "prod_plane_attempts", 3)
    _the_3_december_project(db_session, nex_inbox, spaced)
    spaced.status = 429
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    said = _left_said(event)
    spaced.status = 503
    retry = settings.prod_plane_retry_seconds

    first = await prod_plane.follow_once(db_session)

    assert len(first) == 1 and first[0].startswith("v2.0.0: neuzavreté tikety ")
    assert event.plane_attempts == 1
    assert _waits(event) == retry
    assert prod_plane.due(db_session) == [], "tried again before its wait"
    assert said in event.information and not [w for w in event.warnings if "Plane" in w]

    event.plane_due_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await prod_plane.follow_once(db_session)

    assert event.plane_attempts == 2
    assert _waits(event) == 2 * retry, "the second wait is twice the first"

    event.plane_due_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await prod_plane.follow_once(db_session)

    assert event.plane_due_at is None
    assert said not in event.information
    [gave_up] = [w for w in event.warnings if w.startswith("V Plane ostalo po nasadení nedokončené")]
    assert _tickets_in(gave_up) == OPEN_LEFT
    assert "ani po 3 pokusoch" in gave_up and gave_up.endswith("Dokonči to v Plane ručne, alebo nasaď PROD znova.")


def _waits(event) -> int:
    """How long the record waits for its next try, in seconds rounded up to ten — the test runs fast."""
    seconds = (event.plane_due_at - datetime.now(timezone.utc)).total_seconds()
    return int(-(-seconds // 10) * 10)


@pytest.mark.asyncio
async def test_the_ticket_of_a_fast_fix_plane_did_not_move_is_moved_later(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    versions, _deployed = _the_3_december_project(db_session, nex_inbox, spaced)
    versions["2.0.0"].plane_issue_id, versions["2.0.0"].plane_identifier = "x700", "DEV-700"
    spaced.issues["x700"] = {"id": "x700", "sequence_id": 700, "state": "s-ip"}
    db_session.flush()
    spaced.status = 429

    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)

    assert [s for s in event.information if "neposunutý tiket rýchlej opravy DEV-700" in s]
    assert not [w for w in event.warnings if "DEV-700" in w]
    assert event.plane_left["fix"] == "DEV-700"

    spaced.status = None
    assert await prod_plane.follow_once(db_session) == []

    assert spaced.issues["x700"]["state"] == "s-done"
    assert [c.startswith("<p>Rýchla oprava v2.0.0 je nasadená na PROD") for c in _comments(spaced, "x700")] == [True]
    assert event.plane_due_at is None


def test_the_deploys_recorded_before_are_made_due_with_what_their_sentences_name():
    """Migration 203 reads what a PROD deploy before 6.16.2 said it left — the sentences of NEX Legal Watch 1.0.0."""
    migration = importlib.import_module("migrations.versions.203_a_prod_deploy_finishes_in_plane_later")
    busy = "Plane je práve preťažený (príliš veľa požiadaviek) — skús to o chvíľu znova."
    warnings = [
        f"Tiket DEV-1297 sa po nasadení na PROD neuzavrel: {busy}",
        f"Tiket DEV-1306 sa po nasadení na PROD neuzavrel: {busy}",
        f"Štítok „Verzia: NEX Legal Watch 0.2.0“ sa v Plane nezmazal: {busy}",
        f"Štítok „Verzia: NEX Legal Watch 1.0.0“ sa v Plane nezmazal: {busy}",
        "Štítky verzií Verzia: NEX Inbox 2.5.0, Verzia: NEX Inbox 2.5.1 sa v Plane do minúty nezmazali.",
        f"Tiket DEV-9 rýchlej opravy sa po nasadení na PROD neuzavrel: {busy}",
        "Projekt nemá v gite značku verzie 1.0.0, na ktorej inštalácia beží.",
    ]

    assert migration.left_of(warnings) == {
        "labels": [
            "Verzia: NEX Inbox 2.5.0",
            "Verzia: NEX Inbox 2.5.1",
            "Verzia: NEX Legal Watch 0.2.0",
            "Verzia: NEX Legal Watch 1.0.0",
        ],
        "fix": "DEV-9",
        "said": [],
        "closed": [],
        "deleted": [],
    }
    assert migration.left_of(["Projekt nemá v gite značku verzie 1.0.0, na ktorej inštalácia beží."]) is None
    assert migration.UNDONE.pattern == prod_plane.UNDONE.pattern, "the follow drops what the migration made due"


def test_the_plane_follow_loop_finishes_the_prod_deploys(monkeypatch):
    """The follow runs in the loop that follows Plane every minute — without it, nothing would ever finish."""
    import asyncio

    from backend import main
    from backend.services import graduation_labels, uat_tickets, unfixed_tickets, vendor_report, version_tickets

    asked: list[str] = []

    async def _nothing(_db):
        return []

    async def _finish(_db):
        asked.append("prod")
        return []

    async def _stop(_seconds):
        raise asyncio.CancelledError

    for module, name in (
        (version_tickets, "follow_reviews_once"),
        (uat_tickets, "follow_once"),
        (unfixed_tickets, "follow_once"),
        (vendor_report, "follow_once"),
        (graduation_labels, "follow_once"),
    ):
        monkeypatch.setattr(module, name, _nothing)
    monkeypatch.setattr(prod_plane, "follow_once", _finish)
    monkeypatch.setattr(main, "SessionLocal", lambda: type("S", (), {"close": lambda self: None})())
    monkeypatch.setattr(asyncio, "sleep", _stop)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._plane_follow_loop())

    assert asked == ["prod"]


@pytest.mark.asyncio
async def test_a_round_out_of_time_is_not_called_plane_s_load(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    _the_3_december_project(db_session, nex_inbox, spaced)
    monkeypatch.setattr(settings, "prod_plane_inline_seconds", 0)

    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)

    said = _left_said(event)
    assert _tickets_in(said) == OPEN_LEFT
    assert said.endswith("Plane nestihol všetko v jednom kole. NEX Studio Visual to dokončí sám — netreba nič robiť.")


@pytest.mark.asyncio
async def test_plane_not_answering_at_the_deploy_is_checked_and_finished_later(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    """What a round cut off by its cap took is not known at the deploy: it says so, and the follow asks Plane first."""
    from backend.core import offload
    from backend.services import version_tickets

    _the_3_december_project(db_session, nex_inbox, spaced)
    real = offload.run_blocking

    async def _cut_off(fn, *args, **kwargs):
        if fn is version_tickets.close_deployed:
            fn(*args, **{k: v for k, v in kwargs.items() if k != "cap"})  # Plane took it all, the answer came late
            raise offload.BlockingWorkTimedOut("close_deployed", kwargs.get("cap"))
        return await real(fn, *args, **kwargs)

    monkeypatch.setattr(offload, "run_blocking", _cut_off)
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    monkeypatch.setattr(offload, "run_blocking", real)

    assert prod_plane.NO_ANSWER_SAID.format(version="2.0.0") in event.information
    assert not [w for w in event.warnings if "Plane" in w]
    assert event.plane_due_at is not None
    comments = {i: len(_comments(spaced, i)) for i in spaced.issues}

    assert await prod_plane.follow_once(db_session) == []

    assert {i: len(_comments(spaced, i)) for i in spaced.issues} == comments, "a ticket Plane took got a second comment"
    assert sum(_closed(db_session).values()) == 5
    assert event.plane_due_at is None
    assert prod_plane.NO_ANSWER_SAID.format(version="2.0.0") not in event.information


@pytest.mark.asyncio
async def test_a_fault_of_the_cockpit_in_the_follow_is_tried_later_and_at_last_told(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,
    monkeypatch,
):
    from backend.services import version_tickets

    monkeypatch.setattr(settings, "prod_plane_attempts", 2)
    _the_3_december_project(db_session, nex_inbox, spaced)
    spaced.status = 429
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    db_session.commit()  # the deploy's record is stored before the loop sees it — a rollback there keeps it
    said = _left_said(event)
    spaced.status = None

    def _broken(*_args, **_kwargs):
        raise RuntimeError("a fault of the cockpit")

    monkeypatch.setattr(version_tickets, "close_deployed", _broken)

    assert await prod_plane.follow_once(db_session) == ["v2.0.0: chyba NEX Studio Visual (RuntimeError)"]

    assert event.plane_attempts == 1
    assert _waits(event) == settings.prod_plane_retry_seconds, "tried again every minute"
    assert said in event.information

    event.plane_due_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.flush()
    await prod_plane.follow_once(db_session)

    assert event.plane_due_at is None
    assert said not in event.information
    assert prod_plane.BROKEN.format(attempts=2, why="RuntimeError") in event.warnings
