"""DEV-603 — the sentence of a working build names the Staviteľ or the Audítor and the phase as the screen does.

02.12.2026 Riadiace centrum during Programovanie of NEX Inbox 2.0.0 read „Agent 'ai_agent' pracuje na fáze
'programovanie'.“ — the names of the code, in quotes. The Director on hiding what only repeats Sprievodca and on saying
it in human words: „Áno založ“; on the package: „Súhlasím…“.
"""

from __future__ import annotations

import pytest

from backend.db.models.pipeline import PipelineState
from backend.services import orchestrator
from tests.test_orchestrator_v2_dispatch_lifecycle import _make_version


def _dispatched(db_session, stage: str) -> PipelineState:
    version, _ = _make_version(db_session)
    state = PipelineState(
        version_id=version.id,
        flow_type="new_version",
        current_stage=stage,
        current_actor="ai_agent",
        status="awaiting_manazer",
        next_action="",
    )
    db_session.add(state)
    db_session.flush()
    orchestrator._begin_dispatch(db_session, state)
    return state


@pytest.mark.parametrize(
    ("stage", "said"),
    [
        ("priprava", "Staviteľ pracuje na fáze Príprava."),
        ("navrh", "Staviteľ pracuje na fáze Návrh."),
        ("programovanie", "Staviteľ pracuje na fáze Programovanie."),
        ("verifikacia", "Audítor overuje verziu."),
    ],
)
def test_the_working_sentence_names_who_and_the_phase(db_session, stage, said):
    state = _dispatched(db_session, stage)

    assert (state.status, state.next_action) == ("agent_working", said)


def test_no_sentence_of_the_build_names_its_code():
    """Every sentence the build writes about who works or asks — none carries an actor's code name in quotes."""
    for actor in (orchestrator.AI_AGENT_ROLE, orchestrator.AUDITOR_ROLE):
        for stage in ("priprava", "navrh", "vizual", "programovanie", "verifikacia"):
            for said in (orchestrator.working_sentence(actor, stage), orchestrator.asking_sentence(actor, "Ktorý?")):
                assert "'" not in said and actor not in said and stage not in said, said
    assert orchestrator.asking_sentence(orchestrator.AI_AGENT_ROLE, "Ktorý dodávateľ?") == (
        "Staviteľ sa pýta: Ktorý dodávateľ?"
    )
