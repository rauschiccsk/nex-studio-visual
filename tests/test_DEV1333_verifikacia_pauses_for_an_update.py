"""DEV-1333 — an update of NEX Studio Visual pauses a Verifikácia between its steps; the round the restart sends on
(DEV-577) does not repeat a step the paused round finished over the same commit.

Director 01.01.2027: „…ak potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu
pustiť.“ Until then a restart cut a Verifikácia off wherever it was and the build ran it again from the start
(DEV-578) — the release smoke (``docker compose up --build`` of the whole app) included. Now a round waits at its
boundaries: before it begins, and after its smoke, before the Auditor's turn. What the smoke found is kept for that
commit; the next round goes straight to the Auditor. A round whose Auditor already works runs to its end — the update
waits for it (``verifikacia_running``). After the restart the Manažér hears the truth: the round paused for the update
and goes on from where it stopped — it was not cut off.
"""

from __future__ import annotations

import asyncio
import threading

import pytest

from backend.config.settings import settings
from backend.db.models.update_pause import VerificationCheckpoint
from backend.services import cockpit_update, orchestrator, turn_survival
from tests.test_a_turn_outlives_an_update import (  # noqa: F401 — the fixtures are used by name
    _working,
    dispatched,
    git_quiet,
    same_session,
)
from tests.test_orchestrator_v2_verifikacia import (
    _ban_deploy_calls,
    _make_version,
    _msgs,
    _seed_verifikacia,
    _stub_auditor,
    _verdict_pass,
)

HEAD = "a" * 40


class _Locked:
    """``with SessionLocal() as db`` over the test's session, one user at a time: the pause is read by the round's wait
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
def lock(db_session, monkeypatch):
    held = threading.Lock()
    monkeypatch.setattr(cockpit_update, "SessionLocal", lambda: _Locked(db_session, held))
    monkeypatch.setattr(settings, "update_pause_poll_seconds", 0.02)
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: HEAD)
    monkeypatch.setattr(orchestrator, "_git_tag_version", lambda *a, **k: None)
    return held


@pytest.fixture
def smoke(db_session, monkeypatch, lock):
    """The release smoke, counted; ``smoke.begins_update`` — the update begins while the smoke runs."""

    class _Smoke:
        runs = 0
        begins_update = False
        #: The smoke runs until the test ends — a restart then cuts the round off in the middle of it.
        hangs = False
        short_meanwhile: list[int] = []

    async def run(project_slug, version_label, coverage_req=(0, 0), *_a, **_k):
        _Smoke.runs += 1
        _Smoke.short_meanwhile.append(cockpit_update.rounds.short())
        if _Smoke.hangs:
            await asyncio.Event().wait()
        if _Smoke.begins_update:
            with lock:
                cockpit_update.begin(db_session, 1200)
        return (True, "app booted + responds"), (True, "release acceptance PASS — 12 assertions", False)

    monkeypatch.setattr(orchestrator, "_run_release_smoke", run)
    return _Smoke


async def _until_held(version_id, task: asyncio.Task) -> None:
    for _ in range(500):
        if version_id in cockpit_update.rounds.held or task.done():
            break
        await asyncio.sleep(0.02)
    assert version_id in cockpit_update.rounds.held, "the round stands at its boundary"


def _said(db, version_id) -> list[str]:
    return [m.content for m in _msgs(db, version_id) if (m.payload or {}).get("paused_for_update")]


def _smoke_messages(db, version_id) -> int:
    return sum(1 for m in _msgs(db, version_id) if "smoke" in (m.payload or {}))


# --- the boundary after the smoke -------------------------------------------------------------------------------------


async def test_a_round_paused_after_its_smoke_goes_on_after_the_restart_with_the_auditor(
    db_session, monkeypatch, lock, smoke
):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    auditor = _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)
    smoke.begins_update = True

    task = asyncio.create_task(orchestrator.run_dispatch(db_session, version.id))
    await _until_held(version.id, task)
    assert (cockpit_update.rounds.short(), smoke.short_meanwhile) == (0, [1]), "short of its boundary only in the smoke"
    task.cancel()  # the restart of the update
    await asyncio.gather(task, return_exceptions=True)
    with lock:  # the wait's last look at the pause, in a thread a cancel does not stop
        pass

    assert auditor == {}, "the Auditor's turn did not start"
    assert _said(db_session, version.id) == [orchestrator.VERIFICATION_WAITS_FOR_AUDITOR]
    kept = db_session.get(VerificationCheckpoint, version.id)
    assert kept is not None and kept.head_sha == HEAD
    assert cockpit_update.rounds.working == set()

    # The backend the update starts: the pause ends, and the build goes on by itself (DEV-577) with a new round.
    with lock:
        cockpit_update.end_after_restart(db_session)
    smoke.begins_update = False
    # Bounded: a round that ran its smoke again would meet no update now, but one that paused again would wait forever.
    state = await asyncio.wait_for(orchestrator.run_dispatch(db_session, version.id), timeout=30)

    assert smoke.runs == 1, "the smoke over the same commit is not run again"
    assert _smoke_messages(db_session, version.id) == 1, "…nor said again"
    assert auditor["role"] == "auditor" and "app booted + responds" in auditor["prompt"]
    assert state.status == "awaiting_manazer"
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    assert db_session.get(VerificationCheckpoint, version.id) is None, "taken once"


async def test_a_smoke_kept_for_another_commit_is_run_again(db_session, monkeypatch, lock, smoke):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)
    cockpit_update.keep_verification(db_session, version.id, "b" * 40, (False, "up exit 1: boot failed"), None)

    await asyncio.wait_for(orchestrator.run_dispatch(db_session, version.id), timeout=30)

    assert smoke.runs == 1
    assert _smoke_messages(db_session, version.id) == 1
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    assert db_session.get(VerificationCheckpoint, version.id) is None


async def test_an_update_that_gives_up_lets_the_paused_round_go_on_to_its_auditor(db_session, monkeypatch, lock, smoke):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    auditor = _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)
    smoke.begins_update = True

    task = asyncio.create_task(orchestrator.run_dispatch(db_session, version.id))
    await _until_held(version.id, task)
    with lock:
        cockpit_update.withdraw(db_session)
    await asyncio.wait_for(task, timeout=30)

    assert smoke.runs == 1 and auditor["role"] == "auditor"
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    assert db_session.get(VerificationCheckpoint, version.id) is None, "nothing kept for a round that went on"


# --- the boundary before it begins ------------------------------------------------------------------------------------


async def test_no_round_begins_while_an_update_is_under_way(db_session, monkeypatch, lock, smoke):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    auditor = _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)
    with lock:
        cockpit_update.begin(db_session, 1200)

    task = asyncio.create_task(orchestrator.run_dispatch(db_session, version.id))
    await _until_held(version.id, task)

    assert (smoke.runs, auditor) == (0, {}), "nothing of the round started"
    with lock:
        assert _said(db_session, version.id) == [orchestrator.VERIFICATION_WAITS_TO_BEGIN]
        cockpit_update.withdraw(db_session)
    await asyncio.wait_for(task, timeout=30)
    assert smoke.runs == 1 and orchestrator._verifikacia_passed(db_session, version.id) is True


# --- the build the restart sends on -----------------------------------------------------------------------------------


async def test_a_build_whose_verifikacia_paused_for_the_next_update_goes_on_again(
    db_session,
    git_quiet,  # noqa: F811
    same_session,  # noqa: F811
    dispatched,  # noqa: F811
):
    """A round that said it paused for an update did not crash: the update after it sends the build on again."""
    version = _working(db_session, "verifikacia", "auditor")
    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="system",
        recipient="manazer",
        kind="notification",
        content=orchestrator.VERIFICATION_WAITS_FOR_AUDITOR,
        payload={"phase": "verifikacia", "paused_for_update": True},
    )

    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))

    assert dispatched == [version.id, version.id]


# --- what the Manažér hears after the restart -------------------------------------------------------------------------


def _said_after_the_restart(db, version_id) -> list[str]:
    """What the build's thread says from the cockpit after the round's last notice of the update."""
    messages = _msgs(db, version_id)
    last = max(i for i, m in enumerate(messages) if (m.payload or {}).get("paused_for_update"))
    return [m.content for m in messages[last + 1 :] if m.author == "system"]


async def _restart(db_session, task: asyncio.Task, lock) -> None:
    """The restart of the update: the round's process ends where it stands, the new backend ends the pause and sends
    the builds the restart cut off on (DEV-577)."""
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    with lock:  # the wait's last look at the pause, in a thread a cancel does not stop
        cockpit_update.end_after_restart(db_session)
    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))


@pytest.mark.parametrize("boundary", ["before it begins", "after its smoke"])
async def test_after_the_restart_the_manazer_hears_the_round_paused_and_goes_on_from_where_it_stopped(
    db_session,
    monkeypatch,
    lock,
    smoke,
    boundary,
    git_quiet,  # noqa: F811
    same_session,  # noqa: F811
    dispatched,  # noqa: F811
):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)
    if boundary == "before it begins":
        with lock:
            cockpit_update.begin(db_session, 1200)
    else:
        smoke.begins_update = True
    task = asyncio.create_task(orchestrator.run_dispatch(db_session, version.id))
    await _until_held(version.id, task)

    await _restart(db_session, task, lock)

    assert _said_after_the_restart(db_session, version.id) == [
        orchestrator.VERIFICATION_PAUSED_GOES_ON,
        turn_survival.WENT_ON,
    ]
    assert "prerušen" not in orchestrator.VERIFICATION_PAUSED_GOES_ON
    assert dispatched == [version.id], "the build goes on by itself"


async def test_a_round_the_restart_cut_off_after_its_pause_ended_is_said_to_be_cut_off(
    db_session,
    monkeypatch,
    lock,
    smoke,
    git_quiet,  # noqa: F811
    same_session,  # noqa: F811
    dispatched,  # noqa: F811
):
    """The update gave up, the round went on — and says so; a restart in the middle of its smoke then cut it off."""
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)
    smoke.hangs = True
    with lock:
        cockpit_update.begin(db_session, 1200)
    task = asyncio.create_task(orchestrator.run_dispatch(db_session, version.id))
    await _until_held(version.id, task)
    with lock:
        cockpit_update.withdraw(db_session)
    for _ in range(500):
        if smoke.runs:
            break
        await asyncio.sleep(0.02)
    assert smoke.runs == 1, "the round went on into its smoke"

    await _restart(db_session, task, lock)

    said = _said_after_the_restart(db_session, version.id)
    assert said[0] == orchestrator.VERIFICATION_GOES_ON
    assert said[1].startswith("Fáza 'verifikacia' bola prerušená reštartom backendu"), said
