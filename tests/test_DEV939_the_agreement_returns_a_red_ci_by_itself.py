"""DEV-939 — with the agreement of the Staviteľ and Poradca a red CI after Programovanie goes back to the Staviteľ by
itself, at most the agreement's rounds in a row; then the Manažér decides.

26.12.2026 Shopping Assistant 0.1.0: the green CI went to Verifikácia by itself (DEV-570), the red one waited for the
Manažér's „Vrátiť Staviteľovi na opravu“ — a press that carries no decision (the Staviteľ always gets the same brief).
The Director: „Pozri kokpit Shopping Asistant už niekoľko krát som vrátil ale nepomohlo.“ On the plan: „Súhlasím“.
"""

from __future__ import annotations

import pytest

from backend.api.routes.pipeline import _board
from backend.services import agreement, orchestrator, pipeline_publish, pipeline_runner, system_setting
from backend.tests.test_the_step_to_verification_waits_for_ci import _at_the_gate
from tests.test_a_version_waits_for_its_ci import GREEN, RED
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401 — the fixtures
    _messages,
    _owner,
    _with_agreement,
    dispatched,
)

BRIEF = "Kontroly na GitHube (CI) na hlavnej vetve po Programovaní zlyhali: CI zlyhalo (postup CI, beh 42, failure)."


def _earlier_return(db, version, author: str) -> None:
    """A return after a red CI made before — by the agreement (``system``) or pressed by the Manažér."""
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="programovanie",
        author=author,
        recipient="ai_agent",
        kind="return",
        content=BRIEF,
        payload={"phase": "programovanie", "ci_red_fix": True},
    )
    db.flush()


def _to_manazer(db, version) -> list[str]:
    return [m.content for m in _messages(db, version, author="system", recipient="manazer")]


async def _red(db_session, monkeypatch, *, with_agreement=True, before=()):
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    if with_agreement:
        _with_agreement(db_session, version)
    for author in before:
        _earlier_return(db_session, version, author)
    github["rows"] = RED
    await pipeline_runner.settle_ci_waits(db_session)
    db_session.refresh(state)
    return version, state, github


async def test_with_the_agreement_a_red_ci_goes_back_to_the_staviteľ_said_as_the_cockpits(
    db_session,
    monkeypatch,
    dispatched,  # noqa: F811
):
    version, state, _github = await _red(db_session, monkeypatch)

    assert (state.current_stage, state.status) == ("programovanie", "agent_working")
    assert len(dispatched) == 1
    [back] = _messages(db_session, version, kind="return")
    assert (back.author, back.recipient) == ("system", "ai_agent")
    assert back.content.startswith(BRIEF)
    assert (back.payload or {}).get("ci_red_fix") is True
    assert _to_manazer(db_session, version)[-1] == (
        "Kontroly na GitHube po Programovaní zlyhali — NEX Studio Visual vrátilo prácu Staviteľovi na opravu samo "
        "(1. oprava z 5). Na teba sa obráti, až keď kontroly neprejdú ani po 5. oprave."
    )


async def test_the_return_counts_the_fixes_the_agreement_made_in_a_row(db_session, monkeypatch, dispatched):  # noqa: F811
    version, _state, _github = await _red(db_session, monkeypatch, before=["system"] * 2)

    assert len(dispatched) == 1
    assert "(3. oprava z 5)" in _to_manazer(db_session, version)[-1]


async def test_after_the_fifth_return_in_a_row_the_manazer_decides(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state, _github = await _red(db_session, monkeypatch, before=["system"] * 5)

    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer")
    assert dispatched == []
    assert len(_messages(db_session, version, kind="return")) == 5, "no sixth return"
    assert _to_manazer(db_session, version)[-1] == (
        "Kontroly na GitHube neprešli ani po 5. oprave v dohode — rozhodni ty: „Vrátiť Staviteľovi na opravu“."
    )
    assert "opravit_podla_ci" in _board(db_session, version.id).available_actions


async def test_the_rounds_follow_the_setting_of_the_agreement(db_session, monkeypatch, dispatched):  # noqa: F811
    system_setting.upsert(db_session, "dohoda_kola", "2")
    try:
        version, _state, _github = await _red(db_session, monkeypatch, before=["system"] * 2)
    finally:
        system_setting.invalidate_cache()

    assert dispatched == []
    assert "ani po 2. oprave" in _to_manazer(db_session, version)[-1]


async def test_a_return_the_manazer_pressed_starts_the_count_anew(db_session, monkeypatch, dispatched):  # noqa: F811
    version, _state, _github = await _red(db_session, monkeypatch, before=["system"] * 4 + ["manazer"])

    assert len(dispatched) == 1
    assert "(1. oprava z 5)" in _to_manazer(db_session, version)[-1]


async def test_a_green_ci_starts_the_count_anew(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    _with_agreement(db_session, version)
    for _ in range(5):
        _earlier_return(db_session, version, "system")
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="programovanie",
        author="system",
        recipient="manazer",
        kind="notification",
        content="Kontroly na GitHube po Programovaní prešli: CI zelené (postup CI, beh 41).",
        payload={"phase": "programovanie", "ci_gate": "green", "ci": "CI zelené", "sha": "x"},
    )
    db_session.flush()

    assert agreement.ci_fixes_in_a_row(db_session, version.id) == 0


async def test_without_the_agreement_the_return_stays_the_managers(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state, _github = await _red(db_session, monkeypatch, with_agreement=False)

    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer")
    assert dispatched == [] and _messages(db_session, version, kind="return") == []
    assert "opravit_podla_ci" in _board(db_session, version.id).available_actions


async def test_a_green_ci_is_no_return(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    _with_agreement(db_session, version)
    github["rows"] = GREEN
    await orchestrator.settle_ci_waits(db_session)

    assert await agreement.fix_red_ci(db_session, version.id) is False
    assert _messages(db_session, version, kind="return") == []


async def test_a_return_the_engine_refuses_stays_the_managers_said_why(db_session, monkeypatch, dispatched):  # noqa: F811
    async def busy(*_a, **_k):
        raise pipeline_publish.RunnerBusy(pipeline_publish.RUNNER_BUSY)

    monkeypatch.setattr(pipeline_publish, "apply_and_publish", busy)

    version, state, _github = await _red(db_session, monkeypatch)

    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer")
    assert _to_manazer(db_session, version)[-1] == (
        f"Prácu sa nepodarilo vrátiť Staviteľovi samo ({pipeline_publish.RUNNER_BUSY}) — stlač „Vrátiť Staviteľovi "
        "na opravu“."
    )


async def test_a_person_cannot_pass_his_return_off_as_the_cockpits(db_session, monkeypatch):
    version, _state, _github = await _red(db_session, monkeypatch, with_agreement=False)

    with pytest.raises(orchestrator.OrchestratorError) as refused:
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="opravit_podla_ci",
            payload={"via": agreement.VIA, "by": agreement.BY_COCKPIT},
            acting_user=_owner(db_session, version),
        )
    assert str(refused.value) == agreement.NOT_A_PERSON


async def test_the_manazers_own_return_is_his_and_marked(db_session, monkeypatch, dispatched):  # noqa: F811
    version, _state, _github = await _red(db_session, monkeypatch, with_agreement=False)

    await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="opravit_podla_ci",
        payload={},
        acting_user=_owner(db_session, version),
    )

    [back] = _messages(db_session, version, kind="return")
    assert back.author == "manazer"
    assert (back.payload or {}).get("ci_red_fix") is True
    assert agreement.ci_fixes_in_a_row(db_session, version.id) == 0
