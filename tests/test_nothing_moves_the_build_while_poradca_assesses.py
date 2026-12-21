"""DEV-640 — while Poradca assesses where the build stopped, nothing moves it: the board offers no action, the state's
sentence says Poradca assesses, and the engine refuses a person's action with a sentence. Once the round ends, the stop
offers what it offered before.

Director 05.12.2026, NEX Manager 1.9.0: „Prosím poznačiť BUG - poradca ešte rozmýšľa ale systém už dáva možnosť
schváliť. Následne Poradca nesúhlasil a možnosť schválenia zmizol ale istý čas tam bol a bolo by možné kliknúť na to“.
For 72 seconds „Schváliť plán“ stood under a plan Poradca then returned with two faults; a click would have approved it
and the cockpit would have thrown his answer away (``agreement.MOVED_ON``). On the ticket: „Súhlasím“.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from backend.api.routes.pipeline import _board
from backend.db.models import agreement as rows
from backend.db.models.pipeline import PipelineState
from backend.services import agreement, orchestrator, pipeline_runner
from backend.services.orchestrator import OrchestratorConflict, OrchestratorError
from tests.test_a_plan_that_changes_the_database_is_approved_by_the_agreement import _plan_closed
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_orchestrator_v2_runner import _wire_runner
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    _owner,
    _question,
    _spec_closed,
    _state,
    _with_agreement,
    poradca,
)


def _cards(db, version) -> None:
    """The seed already stands on the cards of a consultation."""


def _asked(db, version) -> None:
    _question(db, version, "Má sa dobropis exportovať so zápornou sumou?")


#: Each stop the agreement takes: how the build gets there, the action the stop is about, how the screen names it.
STOPS = {
    "cards": (_cards, "decide", "karty rozhodnutí"),
    "question": (_asked, "answer", "otázku Staviteľa"),
    "spec": (_spec_closed, "approve_spec", "Špecifikáciu"),
    "plan": (_plan_closed, "schvalit", "Návrh"),
}

#: What a person sends with each action — enough for the action to go through when nothing holds it.
PAYLOADS = {
    "decide": {"decision_key": "d1", "option_id": "a"},
    "answer": {"text": "Áno."},
    "ask": {"text": "Prečo?"},
    "uprav": {"comment": "Doplň export dobropisov."},
}


def _where(db, version) -> tuple:
    state = _state(db, version)
    return state.current_stage, state.status, state.block_reason


@pytest.mark.parametrize("stop", list(STOPS))
async def test_while_poradca_assesses_nothing_is_offered_nothing_a_person_does_moves_the_build_and_after_him_it_is(
    db_session,
    poradca,  # noqa: F811
    stop,
):
    make, action, what = STOPS[stop]
    version = _seed_consultation(db_session)
    make(db_session, version)
    offered = _board(db_session, version.id, limit=0).available_actions
    assert action in offered  # the stop offers its action when Poradca is not at work
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    assert record is not None and record.outcome == rows.ASKING
    where = _where(db_session, version)

    board = _board(db_session, version.id, limit=0)
    assert board.available_actions == []
    assert board.state.next_action == agreement.ASSESSING.format(what=what)
    assert agreement.ASSESSING == "Poradca posudzuje {what} — kým neodpovie, nič sa neschvaľuje ani neposiela ďalej."
    for refused in offered:
        with pytest.raises(OrchestratorConflict, match=re.escape(f"Poradca ešte posudzuje {what} — počkaj na jeho")):
            await orchestrator.apply_action(
                db_session,
                version_id=version.id,
                action=refused,
                payload=dict(PAYLOADS.get(refused, {})),
                acting_user=_owner(db_session, version),
            )
        assert _where(db_session, version) == where, refused

    record.outcome, record.reason = rows.MANAZER, "Rozhoduje Manažér."
    db_session.flush()
    after = _board(db_session, version.id, limit=0)
    assert after.available_actions == offered
    assert after.state.next_action != board.state.next_action


def test_a_round_of_a_stop_the_build_left_holds_nothing(db_session, poradca):  # noqa: F811
    """Only the round of the stop where the build stands holds it — the Staviteľ closed the plan again meanwhile, and
    Poradca's answer to the earlier close will not be used (``agreement.MOVED_ON``)."""
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _with_agreement(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    _plan_closed(db_session, version)

    assert "schvalit" in _board(db_session, version.id, limit=0).available_actions


async def test_a_person_cannot_claim_the_agreement_to_get_past_poradca(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _with_agreement(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    with pytest.raises(OrchestratorError, match="Poradca ešte posudzuje Návrh"):
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="schvalit",
            payload={"via": agreement.VIA},
            acting_user=_owner(db_session, version),
        )

    assert _where(db_session, version) == ("navrh", "awaiting_manazer", None)


async def test_a_typed_message_meets_the_same_sentence(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _with_agreement(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    with pytest.raises(OrchestratorError, match=re.escape("Poradca ešte posudzuje Návrh — počkaj na jeho odpoveď.")):
        await orchestrator.relay_manazer_message(db_session, version_id=version.id, text="Schváľ to, prosím.")

    assert _where(db_session, version) == ("navrh", "awaiting_manazer", None)


async def test_the_round_stands_before_the_screens_hear_the_stop(db_session, monkeypatch, poradca):  # noqa: F811
    """The screen reads the board when it hears the stop; the round must already stand then, or „Schváliť plán“ shows
    up for the seconds before Poradca starts."""
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    state = _state(db_session, version)
    state.status, state.block_reason = "agent_working", None
    db_session.flush()
    registry = _wire_runner(db_session, monkeypatch)

    async def closes_the_plan(db, vid, on_event=None, directive=None, *, on_message=None):
        _plan_closed(db, version)
        return db.execute(select(PipelineState).where(PipelineState.version_id == vid)).scalar_one()

    monkeypatch.setattr(orchestrator, "run_dispatch", closes_the_plan)

    await pipeline_runner._run(version.id)

    heard = [payload["state"] for _, payload in registry.events if payload["type"] == "state_changed"]
    assert [s["status"] for s in heard] == ["awaiting_manazer"]
    assert heard[0]["next_action"] == agreement.ASSESSING.format(what="Návrh")


async def test_the_build_hands_down_why_poradca_cannot_run(db_session, monkeypatch, poradca):  # noqa: F811
    """DEV-834 — the runner asks whether Poradca can run (in a thread: the check waits for dockerd) and hands the answer
    to the round: a Poradca that cannot run leaves the stop to the Manažér, with the reason."""
    from backend.services.poradca import readiness

    monkeypatch.setattr(readiness, "problems", lambda: ["chýba kód Claude"])
    monkeypatch.setattr(agreement, "_announce_later", lambda _version_id: None)
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    state = _state(db_session, version)
    state.status, state.block_reason = "agent_working", None
    db_session.flush()
    _wire_runner(db_session, monkeypatch)

    async def closes_the_plan(db, vid, on_event=None, directive=None, *, on_message=None):
        _plan_closed(db, version)
        return db.execute(select(PipelineState).where(PipelineState.version_id == vid)).scalar_one()

    monkeypatch.setattr(orchestrator, "run_dispatch", closes_the_plan)

    await pipeline_runner._run(version.id)

    record = db_session.execute(select(rows.Agreement).where(rows.Agreement.version_id == version.id)).scalar_one()
    assert (record.outcome, record.reason) == (rows.FAILED, agreement.NOT_READY.format(why="chýba kód Claude"))
    assert poradca == []


def test_every_kind_of_round_has_its_name_on_the_screen():
    assert set(agreement.ASSESSED) == set(rows.KINDS)
