"""DEV-552, DEV-554 — a Verifikácia card the agreement of the Staviteľ and Poradca decided runs the fix at once, and
Poradca's instruction is recorded as his words, never as the Manažér's.

29.11.2026 Orthodox Hermenia 2.0.0: Poradca chose „Spustiť pripravenú opravu“ with an instruction at 20:48; the build
stood „paused“ — „Oprava podľa tvojho pokynu je pripravená — tlačidlo Pokračovať ju spustí“ — and the instruction
stood in the conversation as a bubble „MANAŽÉR“. The Director (DEV-540): „považujem moje klikanie za úplne
zbytočné.“ On the proposal: „Súhlasím“.
"""

from __future__ import annotations

import pytest

from backend.services import agreement, orchestrator
from tests.test_holding_a_card_keeps_the_build_waiting import CARDS, _decide
from tests.test_orchestrator_v2_verifikacia import _msgs

INSTRUCTION = "Zrýchli dotazy Sprievodcu bez nového indexu; keď to nestačí, zastav sa a navrhni index."


def _option(key: str) -> str:
    return "guide" if key == "verifikacia_fix_next" else "guide_fix"


def _returns(db, version):
    return [m for m in _msgs(db, version.id) if m.kind == "return" and m.stage == "verifikacia"]


@CARDS
async def test_a_card_the_agreement_decided_runs_the_fix_said_as_poradcas(db_session, monkeypatch, card):
    version, key = await card(db_session, monkeypatch)
    decision = next(
        d
        for m in reversed(_msgs(db_session, version.id))
        if (m.payload or {}).get("consultation")
        for d in m.payload["consultation"]["decisions"]
        if d["key"] == key
    )
    option = next(o for o in decision["options"] if o["id"] == _option(key))

    state = await _decide(db_session, version, key, option_id=option["id"], note=INSTRUCTION, via=agreement.VIA)

    assert (state.current_stage, state.status) == ("programovanie", "agent_working")
    said = _returns(db_session, version)[-1]
    assert (said.author, said.content) == ("poradca", INSTRUCTION)


@CARDS
async def test_the_managers_own_instruction_still_waits_for_his_continue(db_session, monkeypatch, card):
    version, key = await card(db_session, monkeypatch)

    state = await _decide(db_session, version, key, option_id=_option(key), note=INSTRUCTION)

    assert (state.current_stage, state.status, state.pause_reason) == ("programovanie", "paused", "fix_ready")
    assert _returns(db_session, version)[-1].author == "manazer"


async def test_a_person_cannot_pass_his_words_off_as_the_agreements(db_session, monkeypatch):
    from tests.test_holding_a_card_keeps_the_build_waiting import _fix_card
    from tests.test_the_builder_and_poradca_agree_by_themselves import _owner

    version, key = await _fix_card(db_session, monkeypatch)

    with pytest.raises(orchestrator.OrchestratorError):
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="decide",
            payload={"decision_key": key, "option_id": "guide", "note": INSTRUCTION, "via": agreement.VIA},
            acting_user=_owner(db_session, version),
        )
