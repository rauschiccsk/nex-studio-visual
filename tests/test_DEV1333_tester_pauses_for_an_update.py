"""DEV-1333 — an update of NEX Studio Visual pauses a run of Tester UAT at a card's boundary; after the restart the run
goes on by itself from its next card.

Director 01.01.2027: „…toto by som chcel aby sme tiež zabudovali do kokpitu — ak potrebuješ nasadiť novú verziu
kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu pustiť.“ Until then a run refused the update (DEV-998) —
and a run lasts up to hours. Now the card the run tries ends, the run stands ``paused`` with the time it had spent, the
restart ends this process, and the next backend sends the run on: the cards it finished stay, the next card is tried,
none ends „Tester nedokončil“. A run whose card was put off (DEV-1088) holds the app's settings that card changed in
this process only — it never pauses; the update waits for it.
"""

from __future__ import annotations

import asyncio
import threading
import types

import pytest

from backend.config.settings import settings
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import PAUSED, TESTED, UNFINISHED, SkusacRun
from backend.services import cockpit_update
from backend.services.skusac import agent, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    FakeBrowser,
    _drive,
    _results,
    wired,
)
from tests.test_DEV1088_skusac_comes_back_to_a_card_put_off import (  # noqa: F401 — the fixture is used by name
    _start,
    later,
)
from tests.test_uat_checks import DETAIL, ISDOC, on_uat


class _Locked:
    """``with SessionLocal() as db`` over the test's session, one user at a time: the pause is read by the run's wait
    in a thread while the test writes it."""

    def __init__(self, session, lock):
        self._s, self._lock = session, lock

    def __enter__(self):
        self._lock.acquire()
        return self._s

    def __exit__(self, *exc):
        self._lock.release()
        return False


@pytest.fixture
def update(wired, monkeypatch):  # noqa: F811
    """The pause as the cockpit reads it, in the test's session; ``update.during(card)`` begins it while *card* is
    tried — the way ``scripts/deploy-prod.sh`` begins it in the middle of a run."""
    lock = threading.Lock()
    monkeypatch.setattr(cockpit_update, "SessionLocal", lambda: _Locked(wired.db, lock))
    monkeypatch.setattr(settings, "update_pause_poll_seconds", 0.02)
    marks: list[str] = []
    spent: list = []
    mark = runner._mark

    def marked(run_id, status, seconds, usage):
        mark(run_id, status, seconds, usage)
        spent.append(seconds)
        marks.append(status)  # last: the test goes on once the record is written

    monkeypatch.setattr(runner, "_mark", marked)
    argv = agent.run_argv
    during: dict[str, bool] = {}

    def run_argv(*, token, network, call):
        if any(f"## Karta: {card}" in call.prompt for card in during) and not during.get("begun"):
            with lock:
                cockpit_update.begin(wired.db, 1200)
            during["begun"] = True
        return argv(token=token, network=network, call=call)

    monkeypatch.setattr(agent, "run_argv", run_argv)

    def withdraw() -> None:
        with lock:
            cockpit_update.withdraw(wired.db)

    return types.SimpleNamespace(
        during=lambda card: during.setdefault(card, True), withdraw=withdraw, lock=lock, marks=marks, spent=spent
    )


async def _until_paused(update, run_id, then) -> runner._Live:
    """Drive the run until it stands paused at a card's boundary — its record written —, then *then(task)*; the run's
    end is awaited, and the wait's last look at the pause (in a thread, which a cancel does not stop)."""
    live = runner._live[run_id] = runner._Live()
    task = live.task = asyncio.create_task(runner._run(run_id))
    for _ in range(500):
        if PAUSED in update.marks or task.done():
            break
        await asyncio.sleep(0.02)
    assert live.paused and PAUSED in update.marks, "the run paused at the card's boundary"
    await then(task)
    await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=30)
    with update.lock:
        pass
    return live


async def _restart(task: asyncio.Task) -> None:
    """The restart of the update: the backend's process ends while the run waits it out."""
    task.cancel()


def _prompts_of(w) -> list[str]:
    return [call.prompt for call in w.seen.prompts]


# --- the pause and the restart ----------------------------------------------------------------------------------------


def test_a_run_paused_at_a_cards_boundary_goes_on_after_the_restart_from_its_next_card(
    wired,  # noqa: F811
    update,
    monkeypatch,
) -> None:
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    update.during(DETAIL)

    asyncio.run(_until_paused(update, run.id, _restart))

    wired.db.expire_all()
    paused = wired.db.get(SkusacRun, run.id)
    assert (paused.status, paused.current, paused.finished_at) == (PAUSED, None, None)
    assert paused.spent_seconds is not None and paused.spent_seconds > 0, "the time the run had spent is kept"
    assert paused.usage["output_tokens"] == 5, "…and what its first card spent"
    first = _results(wired.db, run.id)
    assert {item: r.outcome for item, r in first.items()} == {DETAIL: TESTED}, "the card it tried ended with a result"
    started_at = paused.started_at

    # The backend the update starts: the run is not taken for one a restart cut off, and goes on.
    assert runner.interrupted(wired.db) == 0
    assert wired.db.get(SkusacRun, run.id).status == PAUSED
    assert runner.paused(wired.db) == [run.id]
    with update.lock:
        assert cockpit_update.end_after_restart(wired.db) is True
    monkeypatch.setattr(runner, "_gate", runner._Gate())  # the next process, its own event loop
    _drive(run.id)

    wired.db.expire_all()
    went_on = wired.db.get(SkusacRun, run.id)
    assert (went_on.status, went_on.error, went_on.spent_seconds) == (RUN_DONE, None, None)
    assert went_on.started_at == started_at, "the same run, not a new one"
    found = _results(wired.db, run.id)
    assert {item: r.outcome for item, r in found.items()} == {DETAIL: TESTED, ISDOC: TESTED}
    assert found[DETAIL].id == first[DETAIL].id, "the finished card stays as it was"
    assert UNFINISHED not in {r.outcome for r in found.values()}, "no card „Tester nedokončil“"
    first_prompt, second_prompt = _prompts_of(wired)  # each card tried once — the resumed run from its next card
    assert f"## Karta: {DETAIL}" in first_prompt and "karta 1 z 2" in first_prompt
    assert f"## Karta: {ISDOC}" in second_prompt and "karta 2 z 2" in second_prompt
    assert went_on.usage["output_tokens"] == 10, "the run spends what both its cards spent"
    # Each process got in again before its card — its accounts prepared anew (DEV-1067): an entry and a card each.
    assert len(FakeBrowser.made) == 4
    assert update.marks == [PAUSED]


def test_an_update_that_gives_up_lets_the_paused_run_go_on_where_it_waits(wired, update) -> None:  # noqa: F811
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    update.during(DETAIL)

    async def give_up(task):
        update.withdraw()

    asyncio.run(_until_paused(update, run.id, give_up))

    wired.db.expire_all()
    done = wired.db.get(SkusacRun, run.id)
    assert (done.status, done.error, done.spent_seconds) == (RUN_DONE, None, None)
    assert {item: r.outcome for item, r in _results(wired.db, run.id).items()} == {DETAIL: TESTED, ISDOC: TESTED}
    assert len(wired.seen.prompts) == 2
    assert update.marks == [PAUSED, "running"]


def test_the_time_a_run_waited_out_the_update_is_not_taken_from_its_own(wired, update, monkeypatch) -> None:  # noqa: F811
    """A run has ``skusac_run_seconds``; an update that waits longer than the rest of it does not end it."""
    monkeypatch.setattr(settings, "skusac_run_seconds", 4)
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    update.during(DETAIL)

    async def longer_than_the_rest():
        """The update waits past the end of the run's own time, then gives up."""
        held = settings.skusac_run_seconds - update.spent[-1] + 0.3
        await asyncio.sleep(held)
        update.withdraw()
        return held

    monkeypatch.setattr(cockpit_update, "wait_out", longer_than_the_rest)

    async def meanwhile(task):
        return None

    asyncio.run(_until_paused(update, run.id, meanwhile))

    wired.db.expire_all()
    assert {item: r.outcome for item, r in _results(wired.db, run.id).items()} == {DETAIL: TESTED, ISDOC: TESTED}


def test_a_run_the_manazer_stops_while_it_is_paused_ends_stopped(wired, update, monkeypatch) -> None:  # noqa: F811
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    update.during(DETAIL)

    async def until_the_update_ends():
        """The update waited out without a look at the database in a thread: the stopped run writes its end at once,
        and in the test's one session nothing else may be writing then."""
        await asyncio.Event().wait()

    monkeypatch.setattr(cockpit_update, "wait_out", until_the_update_ends)

    async def stop(task):
        await runner.stop(run.id)

    asyncio.run(_until_paused(update, run.id, stop))

    wired.db.expire_all()
    assert wired.db.get(SkusacRun, run.id).status == "stopped"
    assert runner.paused(wired.db) == []


def test_while_an_update_is_under_way_a_queued_run_waits_and_a_paused_one_keeps_its_place(wired, update) -> None:  # noqa: F811
    on_uat(wired.db, wired.other, "0.2.0")
    paused = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    paused.status = PAUSED
    queued = runner.prepare(wired.db, wired.other, wired.version, wired.owner)
    with update.lock:
        cockpit_update.begin(wired.db, 1200)

    now = runner.queue(wired.db)

    assert [run.id for run in now.going] == [paused.id], "a paused run holds its place for after the update"
    assert now.place_of(queued.id) == (1, runner.Wait("update")), "no run starts while the update is under way"


# --- a card put off (DEV-1088) ----------------------------------------------------------------------------------------


def test_a_run_whose_card_is_put_off_does_not_pause_and_the_update_waits_for_it(later, monkeypatch) -> None:  # noqa: F811
    lock = threading.Lock()
    monkeypatch.setattr(cockpit_update, "SessionLocal", lambda: _Locked(later.db, lock))
    monkeypatch.setattr(settings, "update_pause_poll_seconds", 0.02)
    marks: list[str] = []
    monkeypatch.setattr(runner, "_mark", lambda run_id, status, *a: marks.append(status))
    argv = agent.run_argv

    def run_argv(*, token, network, call):
        if f"## Karta: {DETAIL}" in call.prompt and not marks:  # DETAIL puts itself off in this very turn
            marks.append("begun")
            with lock:
                cockpit_update.begin(later.db, 1200)
        return argv(token=token, network=network, call=call)

    monkeypatch.setattr(agent, "run_argv", run_argv)
    run = _start(later)

    async def go():
        runner._live[run.id] = runner._Live()
        await asyncio.wait_for(runner._run(run.id), timeout=30)

    asyncio.run(go())

    later.db.expire_all()
    done = later.db.get(SkusacRun, run.id)
    assert done.status == RUN_DONE, "the run went on with the card put off and finished it"
    assert marks == ["begun"], "never paused while the card held the app's settings it changed"
    found = _results(later.db, run.id)
    assert (found[DETAIL].outcome, found[ISDOC].outcome) == (TESTED, TESTED)
    assert cockpit_update.announced(later.db), "the update still stands — it waited for the run"
