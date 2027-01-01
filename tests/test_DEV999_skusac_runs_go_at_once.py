"""DEV-999 — runs of Tester UAT at different customers go at once, as many as the setting in Nastavenia says.

29.12.2026 the Director ran Tester at MÁGERSTAV (NEX Finance) while the Manažér of Chat Desk started one at his own
customer — and his waited: „Skúšač UAT Čaká v rade — naraz beží len toľko behov, koľko NEX Studio Visual dovolí.“
The Director: „Takto nebude to dobre, musí to vedieť robiť paralelne ako sa robia aj ostatné úkoly.“ The cap was one
run in the code (``settings.skusac_max_runs``), a cautious value from the build of Tester, not the Director's.

Now the setting „Tester UAT — behy naraz“ (8, measured on ANDROS: each run takes at most 3 GB and 2 CPUs of 113 GB and
80 CPUs free) is read whenever a waiting run looks again — a change applies without a restart. One customer's UAT is one
installation: it takes one run at a time.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from backend.api.routes import health
from backend.api.routes.skusac import run_read
from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.db.models.skusac import QUEUED, RUNNING, SkusacRun
from backend.db.models.versions import Version
from backend.services import cockpit_update, system_setting
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _Ctx, wired  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import on_uat

# --- the setting -----------------------------------------------------------------------------------------------------


def test_eight_runs_go_at_once_unless_nastavenia_say_otherwise(db_session, monkeypatch):
    monkeypatch.setattr(runner, "SessionLocal", lambda: _Ctx(db_session))
    assert runner.max_runs() == 8
    read = system_setting.get_by_key(db_session, runner.MAX_RUNS_KEY)
    assert (read.label, read.value_type, read.unit) == ("Tester UAT — behy naraz", "int", "behov")

    system_setting.upsert(db_session, runner.MAX_RUNS_KEY, "3")
    assert runner.max_runs() == 3, "a change in Nastavenia applies to the next look, without a restart"

    system_setting.upsert(db_session, runner.MAX_RUNS_KEY, "0")
    assert runner.max_runs() == 1, "nothing at all would never run — at least one"


def test_the_cap_no_longer_lives_in_the_code():
    assert not hasattr(settings, "skusac_max_runs")


# --- the gate --------------------------------------------------------------------------------------------------------


@pytest.fixture
def limit(monkeypatch):
    """The number of runs at once, changed by a test while runs wait; the queue looks again every 20 ms."""
    box = {"n": 2}
    monkeypatch.setattr(runner, "max_runs", lambda: box["n"])
    monkeypatch.setattr(settings, "skusac_queue_recheck_seconds", 0.02)
    return box


@pytest.fixture
def asked(monkeypatch):
    """DEV-1112 — the runs asked for, in the queue's order, each at a customer of its own: what the gate reads from the
    database (:func:`runner._read_seats`). ``asked(name)`` asks for one, ``asked.done(run_id)`` — it ended."""
    seats: list[runner.Seat] = []

    def read(admitted):
        return [s for s in seats if s.run_id in admitted], [s for s in seats if s.run_id not in admitted]

    monkeypatch.setattr(runner, "_read_seats", read)

    def ask(name: str) -> uuid.UUID:
        seat = runner.Seat(uuid.uuid4(), name.lower(), "nex-inbox")
        seats.append(seat)
        return seat.run_id

    ask.done = lambda run_id: seats.remove(next(s for s in seats if s.run_id == run_id))
    return ask


async def _settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0.01)


async def test_runs_up_to_the_limit_go_at_once_and_the_next_waits_for_a_free_place(limit, asked):
    gate = runner._Gate()
    entered: list[str] = []
    names = ("MÁGERSTAV", "Tibor", "ICC")
    ids = {name: asked(name) for name in names}

    async def run(name: str) -> None:
        await gate.enter(ids[name])
        entered.append(name)

    first, second, third = (asyncio.create_task(run(n)) for n in names)
    await _settle()
    assert entered == ["MÁGERSTAV", "Tibor"], "two places, two runs at once"
    assert (gate.active, third.done()) == (2, False)

    asked.done(ids["MÁGERSTAV"])
    await gate.leave(ids["MÁGERSTAV"])
    await asyncio.wait_for(third, 1)
    assert (entered, gate.active) == (["MÁGERSTAV", "Tibor", "ICC"], 2)
    await asyncio.gather(first, second)


async def test_a_higher_limit_lets_a_waiting_run_in_without_a_run_ending(limit, asked):
    limit["n"] = 1
    gate = runner._Gate()
    await gate.enter(asked("MÁGERSTAV"))
    waiting = asyncio.create_task(gate.enter(asked("Tibor")))
    await _settle()
    assert not waiting.done()

    limit["n"] = 2
    await asyncio.wait_for(waiting, 1)
    assert gate.active == 2


async def test_a_run_stopped_while_it_waits_takes_no_place(limit, asked):
    limit["n"] = 1
    gate = runner._Gate()
    first = asked("MÁGERSTAV")
    await gate.enter(first)
    waiting = asyncio.create_task(gate.enter(asked("Tibor")))
    await _settle()

    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert gate.active == 1
    await gate.leave(first)
    assert gate.active == 0


# --- one installation, one run ---------------------------------------------------------------------------------------


def _live_run(db, customer, version, status=RUNNING) -> SkusacRun:
    run = SkusacRun(customer_id=customer.id, version_id=version.id, started_by=None, status=status, cards=["x"])
    db.add(run)
    db.flush()
    return run


def test_another_customer_runs_beside_a_running_one(wired):  # noqa: F811
    on_uat(wired.db, wired.other, "0.2.0")
    _live_run(wired.db, wired.customer, wired.version)

    run = runner.prepare(wired.db, wired.other, wired.version, wired.owner)

    assert (run.customer_id, run.status) == (wired.other.id, QUEUED)


def test_one_customer_takes_one_run_even_of_another_version(wired):  # noqa: F811
    """DEV-1112 — the run asked for meanwhile is no longer refused: it waits in the queue for the one going there —
    DEV-1126: a run of the same app, with the same Tester accounts (:func:`accounts.for_project`)."""
    earlier = wired.db.scalar(
        select(Version).where(Version.project_id == wired.version.project_id, Version.version_number == "0.1.0")
    )
    _live_run(wired.db, wired.customer, earlier)

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert run.status == QUEUED
    assert run_read(wired.db, run, wired.owner).waits_for == (
        f"čaká — beží {wired.db.get(Project, wired.customer.project_id).name} 0.1.0, tá istá aplikácia"
    )


def test_a_queued_run_says_how_many_go_at_once(wired):  # noqa: F811
    system_setting.upsert(wired.db, runner.MAX_RUNS_KEY, "5")
    queued = _live_run(wired.db, wired.customer, wired.version, status=QUEUED)
    assert run_read(wired.db, queued).runs_at_once == 5

    queued.status = RUNNING
    wired.db.flush()
    assert run_read(wired.db, queued).runs_at_once is None


# --- DEV-998: a restart would cut runs off ---------------------------------------------------------------------------


def test_no_run_starts_once_an_update_is_announced(wired):  # noqa: F811
    cockpit_update.begin(wired.db, 1200)  # DEV-1333 — the pause is in the database

    with pytest.raises(runner.SkusacRefused) as caught:
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert (
        str(caught.value) == "NEX Studio Visual sa o chvíľu aktualizuje — Testera spusti, keď sa aktualizácia skončí."
    )


def test_the_busy_count_says_every_run_a_restart_would_cut_off(wired):  # noqa: F811
    on_uat(wired.db, wired.other, "0.2.0")
    _live_run(wired.db, wired.customer, wired.version, status=RUNNING)
    _live_run(wired.db, wired.other, wired.version, status=QUEUED)
    _live_run(wired.db, wired.other, wired.version, status="done")

    assert health.busy(wired.db)["skusac_running"] == 1, (
        "a running run dies with a restart; DEV-1112 — a waiting one waits on after it, and a done one is done"
    )
