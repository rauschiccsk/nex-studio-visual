"""DEV-1112 — the runs of Tester UAT wait in one queue whose order only the admin changes; a run asked for at a customer
where one goes waits for it.

30.12.2026, while Tester UAT was started at 13 installations, the Director: „Na hornej lište kokpitu, kde máme indikátor
tokenov, chcem pridať ďalší indikátor na testerov. … Pri tom indikátore malú ikonku, ktorý otvorí zoznam testov, tie
ktoré už bežia a tie ktoré čakajú. V tomto zozname, aby som mohol meniť poradie čakajúcich testov.“ — „Nie, poradie môže
meniť len admin“ — „Súhlasím, aby do tohto tiketu patrilo aj to, že beh u zákazníka…“.

The waiting runs raced every few seconds for a free place, a run at a busy customer was refused (DEV-1063), and a
restart of the backend failed the runs that only waited. Now the order lies in the database and the queue starts the
first waiting run in it whose customer is free; a run at a busy customer waits for it and starts by itself, with the
cards that can be tried when it really starts; waiting runs outlive a restart.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.config.settings import settings
from backend.core import authz
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import FAILED, QUEUED, RUNNING, SkusacResult, SkusacRun
from backend.db.models.uat_check import POSTPONED, UatCheck
from backend.db.models.versions import Version
from backend.services import system_setting
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import _as, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import FakeBrowser, _results, wired  # noqa: F401 — used by name
from tests.test_DEV1063_one_run_per_uat_installation import _second_project
from tests.test_uat_checks import DETAIL, ISDOC, on_uat

# --- the plan: who goes, who waits and why ---------------------------------------------------------------------------


def _seat(installation: str, slug: str = "nex-inbox", **needs: str) -> runner.Seat:
    """A run of *slug* at *installation*; DEV-1126 — *needs*: the projects it meets there and why (``nex_dualbook``
    stands for ``nex-dualbook``)."""
    return runner.Seat(uuid.uuid4(), installation, slug, {k.replace("_", "-"): why for k, why in needs.items()})


def _nothing_deployed(seat: runner.Seat) -> None:
    return None


def test_the_first_waiting_run_whose_customer_is_free_goes_and_one_at_a_busy_customer_holds_nobody_back():
    going = _seat("magerstav")
    at_busy, at_free, last = _seat("magerstav"), _seat("icc"), _seat("tibi")

    waits = runner.plan([going], [at_busy, at_free, last], 2, _nothing_deployed)

    assert waits == {
        at_busy.run_id: runner.Wait("customer", blocker=going.run_id, why=runner.SAME_APP),
        at_free.run_id: None,
        last.run_id: runner.Wait("place"),
    }


def test_the_waiting_runs_go_in_the_queues_order():
    first, second, third = _seat("magerstav"), _seat("icc"), _seat("tibi")

    in_order = runner.plan([], [first, second, third], 1, _nothing_deployed)
    reversed_ = runner.plan([], [third, second, first], 1, _nothing_deployed)

    assert [seat.run_id for seat in (first, second, third) if in_order[seat.run_id] is None] == [first.run_id]
    assert [seat.run_id for seat in (first, second, third) if reversed_[seat.run_id] is None] == [third.run_id]


def test_two_waiting_runs_at_one_customer_go_one_after_the_other():
    """DEV-1126 — two runs whose apps meet: NEX Inbox links to NEX DualBook (its contract, DEV-585)."""
    first, second = _seat("magerstav", nex_dualbook=runner.MEETS_LINK), _seat("magerstav", "nex-dualbook")

    waits = runner.plan([], [first, second], 8, _nothing_deployed)

    assert waits == {
        first.run_id: None,
        second.run_id: runner.Wait("customer", blocker=first.run_id, why=runner.MEETS_LINK, depends=False),
    }


def test_no_waiting_run_starts_while_an_update_is_announced():
    """A run started now would be cut off by the restart (DEV-998); a waiting one outlives it and waits on."""
    seat = _seat("magerstav")

    assert runner.plan([], [seat], 8, _nothing_deployed, updating=True) == {seat.run_id: runner.Wait("update")}


# --- the queue at work ---------------------------------------------------------------------------------------------


def _run(db, customer, version, status=QUEUED, place=None, **extra) -> SkusacRun:
    run = SkusacRun(
        customer_id=customer.id,
        version_id=version.id,
        status=status,
        cards=extra.pop("cards", ["x"]),
        steps=[],
        queue_position=place,
        **extra,
    )
    db.add(run)
    db.flush()
    return run


@pytest.fixture
def quick(monkeypatch):
    """One place unless a test says otherwise. The queue looks again only when a run ends or a test pokes it — a
    waiting run reads the test's one database session in a thread of its own, and must not read it while the test
    writes into it (each thread of the backend has a session of its own)."""
    box = {"n": 1}
    monkeypatch.setattr(runner, "max_runs", lambda: box["n"])
    monkeypatch.setattr(settings, "skusac_queue_recheck_seconds", 60)
    return box


async def _settle() -> None:
    for _ in range(30):
        await asyncio.sleep(0.01)


def test_the_queue_starts_the_waiting_runs_in_the_admins_order(wired, quick):  # noqa: F811
    on_uat(wired.db, wired.other, "0.2.0")
    _project, elsewhere, other_version = _second_project(wired.db, wired.owner, "NEX DualBook", "tibi")
    blocker = _run(wired.db, elsewhere, other_version, RUNNING)  # takes the one place
    first = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    second = runner.prepare(wired.db, wired.other, wired.version, wired.owner)
    assert (first.queue_position, second.queue_position) == (1, 2), "each run after the last"

    runner.reorder(wired.db, [second.id, first.id])
    entered: list[uuid.UUID] = []

    async def go():
        gate = runner._gate

        async def enter(run_id):
            await gate.enter(run_id)
            entered.append(run_id)

        tasks = [asyncio.create_task(enter(first.id)), asyncio.create_task(enter(second.id))]
        await _settle()
        assert entered == [], "no place while the other run goes"
        blocker.status = RUN_DONE
        wired.db.flush()
        await gate.poke()
        await _settle()
        assert entered == [second.id], "the admin put it first"
        tasks[0].cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(go())


def test_a_run_at_a_busy_customer_waits_and_starts_by_itself_with_the_cards_of_its_start(wired, quick):  # noqa: F811
    """DEV-1126 — it waits for the run of the customer's NEX Manager, which every run signs in through."""
    _project, at_same, other_version = _second_project(wired.db, wired.owner, "NEX Manager", wired.customer.slug)
    going = _run(wired.db, at_same, other_version, RUNNING)
    quick["n"] = 8  # places enough — it waits for its customer

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert (run.status, run.cards) == (QUEUED, [DETAIL, ISDOC]), "recorded in the queue, not refused"
    found = runner.queue(wired.db)
    place, wait = found.place_of(run.id)
    assert (place, runner.wait_said(wired.db, run, wait, wired.owner, found)) == (
        1,
        "čaká — beží NEX Manager 0.8.2, cez ktorú sa Faktúry prihlasuje",
    )
    with pytest.raises(runner.SkusacRefused) as caught:
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    assert str(caught.value) == runner.ALREADY_RUNNING, "the same run is never in the queue twice"
    # Meanwhile the Manažér put a card off — the run reads its cards when it really starts.
    wired.db.add(UatCheck(customer_id=wired.customer.id, version_id=wired.version.id, item=DETAIL, status=POSTPONED))
    wired.db.flush()

    async def go():
        runner._live[run.id] = runner._Live()
        task = asyncio.create_task(runner._run(run.id))
        await _settle()
        assert (run.status, FakeBrowser.made) == (QUEUED, []), "it waits while the other run goes"
        going.status = RUN_DONE
        wired.db.flush()
        await runner._gate.poke()  # as when the run there leaves
        await asyncio.wait_for(task, 30)

    asyncio.run(go())

    wired.db.refresh(run)
    assert (run.status, run.cards) == (RUN_DONE, [ISDOC])
    assert set(_results(wired.db, run.id)) == {ISDOC}


def test_a_run_that_starts_now_has_no_place_in_the_queue(wired, quick):  # noqa: F811
    """Asked for at a free customer with a free place: the UAT page says it prepares, not that it waits."""
    from backend.api.routes.skusac import run_read

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    read = run_read(wired.db, run, wired.owner)
    assert (read.status, read.queue_place, read.waits_for) == (QUEUED, None, None)


def test_a_waiting_run_stopped_leaves_the_queue(wired, quick):  # noqa: F811
    _project, at_same, other_version = _second_project(wired.db, wired.owner, "NEX Manager", wired.customer.slug)
    _run(wired.db, at_same, other_version, RUNNING)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    async def go():
        runner.launch(run.id)
        await _settle()
        assert await runner.stop(run.id) is True
        for _ in range(100):
            if run.id not in runner._live:
                break
            await asyncio.sleep(0.02)

    asyncio.run(go())
    wired.db.refresh(run)
    assert run.status == "stopped" and runner.queue(wired.db).place_of(run.id) is None


# --- a restart -------------------------------------------------------------------------------------------------------


def test_runs_still_waiting_outlive_a_restart_in_their_order(wired):  # noqa: F811
    on_uat(wired.db, wired.other, "0.2.0")
    later = _run(wired.db, wired.customer, wired.version, place=2)
    sooner = _run(wired.db, wired.other, wired.version, place=1)
    cut_off = _run(wired.db, wired.customer, wired.version, RUNNING, place=None)

    assert runner.interrupted(wired.db) == 1
    assert (cut_off.status, later.status, sooner.status) == (FAILED, QUEUED, QUEUED)
    assert runner.waiting(wired.db) == [sooner.id, later.id]


def test_the_startup_sends_the_waiting_runs_on(monkeypatch):
    import backend.main as main

    waiting = [uuid.uuid4(), uuid.uuid4()]
    monkeypatch.setattr(runner, "interrupted", lambda db: 0)
    monkeypatch.setattr(runner, "waiting", lambda db: waiting)
    sent: list[list] = []
    monkeypatch.setattr(main, "_send_skusac_on", lambda runs: sent.append(list(runs)))

    with TestClient(main.app):
        pass

    assert sent == [waiting]


def test_each_run_sent_on_is_driven_again(monkeypatch):
    launched: list[uuid.UUID] = []
    monkeypatch.setattr(runner, "launch", launched.append)
    waiting = [uuid.uuid4(), uuid.uuid4()]

    runner.send_on(waiting)

    assert launched == waiting


# --- the list of runs and its order ---------------------------------------------------------------------------------


def _stranger(db, installation: str, name: str = "NEX Chat Desk", slug: str | None = None):
    """A project of another owner, with its customer at *installation* and a version."""
    owner = User(
        username=f"cudzi_{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@t.sk", password_hash="x", role="ri"
    )
    db.add(owner)
    db.flush()
    other_project = Project(
        name=name, slug=slug or f"chat-{uuid.uuid4().hex[:6]}", type="standard", auth_mode="password",
        description="d", created_by=owner.id,
    )  # fmt: skip
    db.add(other_project)
    db.flush()
    customer = Customer(project_id=other_project.id, name="Cudzí zákazník", slug=installation)
    version = Version(project_id=other_project.id, version_number="1.4.0")
    db.add_all([customer, version])
    db.flush()
    return customer, version


def _admin(db) -> User:
    admin = User(username=authz.ADMIN_USERNAME, email="admin-1112@t.sk", password_hash="x", role="ri")
    db.add(admin)
    db.flush()
    return admin


@pytest.fixture
def listed(wired):  # noqa: F811
    """Two places; a run going (its second card of two), a stranger's run waiting first, the owner's waiting second."""
    db = wired.db
    system_setting.upsert(db, runner.MAX_RUNS_KEY, "2")
    on_uat(db, wired.other, "0.2.0")
    going = _run(
        db, wired.customer, wired.version, RUNNING, cards=[DETAIL, ISDOC], current=ISDOC,
        started_by=wired.owner.id, started_at=datetime(2026, 12, 30, 9, 15, tzinfo=timezone.utc),
    )  # fmt: skip
    db.add(SkusacResult(run_id=going.id, item=DETAIL, outcome="tested", said="Ide."))
    stranger_customer, stranger_version = _stranger(db, "chatdesk")
    strangers = _run(db, stranger_customer, stranger_version, place=1)
    owners = _run(db, wired.other, wired.version, place=2)
    db.flush()
    return wired, going, strangers, owners


def test_the_list_says_the_runs_going_and_waiting_and_hides_a_project_the_person_has_no_access_to(client, listed):
    world, going, strangers, owners = listed

    answer = client.get("/api/v1/skusac/queue")

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["runs_at_once"], body["can_reorder"]) == (2, False)
    assert [
        (r["project_name"], r["customer_name"], r["version_number"], r["started_by"], r["card"], r["cards"])
        for r in body["going"]
    ] == [("Faktúry", "MÁGERSTAV", "0.2.0", world.owner.username, 2, 2)]
    assert body["going"][0]["since"].startswith("2026-12-30T09:15")
    hidden, own = body["waiting"]
    assert hidden == {
        "visible": False,
        "id": None,
        "project_name": None,
        "customer_name": None,
        "version_number": None,
        "started_by": None,
        "since": None,
        "card": None,
        "cards": None,
        "place": 1,
        "waits_for": None,
    }, "neither the project nor the customer of another owner is named"
    assert (own["visible"], own["id"], own["place"], own["customer_name"]) == (True, str(owners.id), 2, "ICC s.r.o.")
    assert own["waits_for"] == "čaká na voľné miesto (2 z 2)", "the stranger's run, first in the queue, starts now"


def test_the_admin_sees_every_run(client, listed):
    world, _going, strangers, _owners = listed
    _as(world.db, _admin(world.db))

    body = client.get("/api/v1/skusac/queue").json()

    assert body["can_reorder"] is True
    assert [(r["visible"], r["id"], r["project_name"]) for r in body["waiting"]][0] == (
        True,
        str(strangers.id),
        "NEX Chat Desk",
    )


def test_only_the_admin_changes_the_order_of_the_waiting_runs(client, listed):
    world, _going, strangers, owners = listed

    refused = client.put("/api/v1/skusac/queue", json={"order": [str(owners.id), str(strangers.id)]})

    assert (refused.status_code, refused.json()["detail"]) == (403, "Poradie čakajúcich behov Testera mení len admin.")
    world.db.refresh(owners)
    assert owners.queue_position == 2, "the backend refuses it, not only the screen"

    _as(world.db, _admin(world.db))
    moved = client.put("/api/v1/skusac/queue", json={"order": [str(owners.id), str(strangers.id)]})

    assert moved.status_code == 200, moved.text
    assert [r["id"] for r in moved.json()["waiting"]] == [str(owners.id), str(strangers.id)]
    assert runner.waiting(world.db) == [owners.id, strangers.id]

    stale = client.put("/api/v1/skusac/queue", json={"order": [str(strangers.id)]})

    assert (stale.status_code, stale.json()["detail"]) == (409, runner.QUEUE_CHANGED)
    assert runner.waiting(world.db) == [owners.id, strangers.id], "nothing is changed"


def test_the_uat_page_says_the_place_of_a_waiting_run_and_why_it_waits(client, listed):
    world, _going, _strangers, owners = listed

    answer = client.get(f"/api/v1/customers/{world.other.id}/skusac", params={"version": "0.2.0"})

    assert answer.status_code == 200, answer.text
    assert (answer.json()["queue_place"], answer.json()["waits_for"]) == (2, "čaká na voľné miesto (2 z 2)")


def test_a_run_waiting_for_another_owners_run_does_not_name_it(wired):  # noqa: F811
    """DEV-1126 — the run waited for is of the customer's NEX Manager, of another owner: neither it nor why is named."""
    on_uat(wired.db, wired.other, "0.2.0")
    # the same installation
    stranger_customer, stranger_version = _stranger(wired.db, wired.other.slug, "NEX Manager", "nex-manager")
    _run(wired.db, stranger_customer, stranger_version, RUNNING)
    mine = _run(wired.db, wired.other, wired.version, place=1)

    found = runner.queue(wired.db)
    _place, wait = found.place_of(mine.id)

    assert runner.wait_said(wired.db, mine, wait, wired.owner, found) == "čaká na ICC s.r.o. — beží beh iného projektu"
    admin = _admin(wired.db)
    assert runner.wait_said(wired.db, mine, wait, admin, found) == (
        "čaká — beží NEX Manager 1.4.0, cez ktorú sa Faktúry prihlasuje"
    )
