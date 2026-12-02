"""DEV-597 — the pause the Manažér asked for survives an update of NEX Studio Visual: the build stops, it never goes on.

02.12.2026 NEX Inbox 2.0.0, Programovanie: the build said „Pozastavujem — Staviteľ dokončí rozrobenú úlohu a potom
zastane.“ At 11:54 the cockpit updated to 5.10.2; the Staviteľ's turn outlived it (DEV-577), but the build said „…keď
ťah dokončí, stavba pokračuje sama“, and at 11:57:11, when the turn ended, settling it moved the status off
``agent_working`` — which erases ``pause_reason`` — so the build was sent on by itself into the next task. Director on
putting the fix into the package: „Áno“.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services import orchestrator, turn_survival
from tests.test_a_turn_outlives_an_update import _working, dispatched, git_quiet, same_session  # noqa: F401
from tests.test_orchestrator_v2_dispatch_lifecycle import _msgs

MANAZER = SimpleNamespace(id=uuid.uuid4())

pytestmark = pytest.mark.usefixtures("git_quiet", "same_session")


@pytest.fixture
def sent_on(dispatched):  # noqa: F811 — the builds NEX Studio Visual sent on by itself
    return dispatched


@pytest.fixture
def turn_ends(monkeypatch):
    """The turn that outlived the update ends — waited for, settled and the build handled, as at startup."""
    monkeypatch.setattr(turn_survival, "_wait", AsyncMock())
    monkeypatch.setattr(turn_survival, "_follow", AsyncMock())
    monkeypatch.setattr(turn_survival, "release", AsyncMock())

    async def end(version_id):
        turn = turn_survival.LiveTurn("nex-build-acme-ab12cd", "acme", "ab12cd", version_id)
        await asyncio.gather(*turn_survival.start([turn], []))

    return end


async def _pausing(db_session):
    """A build in Programovanie whose Manažér pressed „Pozastaviť“ while the Staviteľ works on a task."""
    version = _working(db_session)
    state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="pause", payload={}, acting_user=MANAZER
    )
    assert (state.status, state.pause_reason) == ("agent_working", "manazer")
    return version


async def test_while_the_surviving_turn_works_the_build_says_it_is_pausing(db_session):
    version = await _pausing(db_session)

    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})

    state = orchestrator._get_state(db_session, version.id)
    assert (state.status, state.pause_reason, state.next_action) == (
        "agent_working",
        "manazer",
        turn_survival.STILL_PAUSING,
    )
    assert turn_survival.STILL_PAUSING == (
        "NEX Studio Visual sa aktualizovalo počas práce Staviteľa. Pozastavujem — Staviteľ dokončí rozrobenú úlohu "
        "a potom zastane."
    )
    assert _msgs(db_session, version.id)[-1].content == turn_survival.STILL_PAUSING


async def test_when_the_surviving_turn_ends_the_build_is_paused_and_not_sent_on(db_session, sent_on, turn_ends):
    version = await _pausing(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})

    await turn_ends(version.id)

    state = orchestrator._get_state(db_session, version.id)
    assert (state.status, state.pause_reason, state.resume_after_restart) == ("paused", "manazer", False)
    assert state.next_action == orchestrator.PAUSED_BY_MANAZER_NEXT_ACTION
    assert sent_on == []
    said = [m.content for m in _msgs(db_session, version.id)]
    assert turn_survival.WENT_ON not in said
    assert said[-1] == (
        "Staviteľ dokončil ťah, ktorý bežal počas aktualizácie NEX Studio Visual — môžu byť zapísané zmeny "
        "(2 commitov), over 'git log'. Stavba je pozastavená na žiadosť Manažéra — pokračuj tlačidlom "
        "„Pokračovať v stavbe“."
    )


async def test_a_turn_the_update_cut_off_leaves_the_build_paused_too(db_session, sent_on):
    version = await _pausing(db_session)

    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))

    state = orchestrator._get_state(db_session, version.id)
    assert (state.status, state.pause_reason) == ("paused", "manazer")
    assert sent_on == []
    assert _msgs(db_session, version.id)[-1].content == (
        "Aktualizácia NEX Studio Visual prerušila rozrobenú úlohu — môžu byť zapísané zmeny (2 commitov), over "
        "'git log'. Stavba je pozastavená na žiadosť Manažéra — pokračuj tlačidlom „Pokračovať v stavbe“."
    )


async def test_the_manazer_sends_the_paused_build_on_with_one_press(db_session, sent_on, turn_ends):
    version = await _pausing(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})
    await turn_ends(version.id)

    state = orchestrator._get_state(db_session, version.id)
    assert "pokracovat" in orchestrator.determine_available_actions(state)
    state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="pokracovat", payload={}, acting_user=MANAZER
    )

    assert (state.status, state.pause_reason) == ("agent_working", None)


async def test_without_a_pause_the_build_still_goes_on_by_itself(db_session, sent_on, turn_ends):
    version = _working(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})
    assert orchestrator._get_state(db_session, version.id).next_action == turn_survival.STILL_WORKING

    await turn_ends(version.id)

    assert sent_on == [version.id]
    assert _msgs(db_session, version.id)[-1].content == turn_survival.WENT_ON
