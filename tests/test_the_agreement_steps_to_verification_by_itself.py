"""DEV-570 — with the agreement of the Staviteľ and Poradca the cockpit steps to Verifikácia by itself once
Programovanie ended and its CI is green; the cards of Verifikácia the agreement decided in a row are the rounds of the
fixes, and the card after the last fix the setting allows is the Manažér's.

30.11.2026 NEX DualBook 0.2.0: Poradca and the Staviteľ agreed on the fix after Verifikácia, the fix ran and its start
check passed — and the build stood on „Prejsť na overenie“ for the Manažér. The Director: „Chcel by som pridať
automatické spúšťanie overena, s tými istými podmienkami ako ostatné do 5 pokusov, mňa kontaktovať len vtedy, ak ani
piatý krát sa nepodarí opraviť nález auditora“. On the proposal: „Súhlasím“.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.api.routes.pipeline import _board
from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.services import agreement, orchestrator, pipeline_publish, pipeline_runner, system_setting
from backend.tests.integration.test_fix_round_is_remeasured import _tasks_of
from backend.tests.test_the_step_to_verification_waits_for_ci import _at_the_gate
from tests.test_a_version_waits_for_its_ci import GREEN, RED
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401 — the fixtures
    _messages,
    _owner,
    _with_agreement,
    dispatched,
    poradca,
)


def _gate_notes(db, version) -> list[PipelineMessage]:
    return [m for m in _messages(db, version) if (m.payload or {}).get("ci_gate")]


def _fix_card(db, version) -> int:
    """The Auditor found a blocker — the card of Verifikácia the build stops on; its ``seq``."""
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version.id)).scalar_one()
    state.current_stage, state.current_actor = "verifikacia", "auditor"
    state.status, state.block_reason = "blocked", "decision_needed"
    card = orchestrator._record_message(
        db,
        version_id=version.id,
        stage="verifikacia",
        author="system",
        recipient="manazer",
        kind="consultation",
        content="Verifikácia našla chybu — potrebné je tvoje rozhodnutie.",
        payload={
            "consultation": {
                "id": f"vf{card_count(db, version)}",
                "source": "verifikacia_fix",
                "decisions": [
                    {
                        "key": "verifikacia_fix_next",
                        "question": "Ako chceš pokračovať?",
                        "options": [{"id": "accept_fix", "label": "Spustiť pripravenú opravu", "recommended": True}],
                    }
                ],
            }
        },
    )
    db.flush()
    return int(card.seq)


def card_count(db, version) -> int:
    return len([m for m in _messages(db, version) if (m.payload or {}).get("consultation")])


def _fix_the_agreement_decided(db, version) -> Agreement:
    """A card of Verifikácia goes to Poradca and he decides it — the fix runs (DEV-552)."""
    _fix_card(db, version)
    record = agreement.start_if_wanted(db, version.id, poradca_problems=[])
    record.outcome = rows.AGREED
    db.flush()
    return record


# ── the rounds of the fixes ──────────────────────────────────────────────────────────────────────────────────────────


def test_the_card_after_the_fifth_fix_the_agreement_decided_is_the_managers(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)

    fixes = [_fix_the_agreement_decided(db_session, version) for _ in range(5)]
    _fix_card(db_session, version)
    sixth = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert [record.round for record in fixes] == [1, 2, 3, 4, 5]
    assert [question.split(")")[0] for _c, question, _u, _d in poradca] == [
        f"Dohoda so Staviteľom (kolo {n} z 5" for n in range(1, 6)
    ]
    assert (sixth.round, sixth.outcome) == (6, rows.ESCALATED)
    assert sixth.reason == (
        "Ani 5. oprava, na ktorej sa Staviteľ a Poradca dohodli, neodstránila nález Auditora — rozhodni ty, ako ďalej. "
        "Nálezy Auditora aj doterajšie opravy sú vyššie v rozhovore; keď kartu rozhodneš ty, opravy sa počítajú "
        "odznova."
    )
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == sixth.reason
    assert len(poradca) == 5, "the sixth card never went to Poradca"


def test_the_rounds_of_the_fixes_follow_the_setting(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    system_setting.upsert(db_session, "dohoda_kola", "2")
    try:
        first, second = _fix_the_agreement_decided(db_session, version), _fix_the_agreement_decided(db_session, version)
        _fix_card(db_session, version)
        third = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    finally:
        system_setting.invalidate_cache()

    assert [first.round, second.round, third.round] == [1, 2, 3]
    assert (third.outcome, third.reason) == (rows.ESCALATED, agreement.FIX_ESCALATED.format(rounds=2))


@pytest.mark.parametrize("outcome", [rows.ESCALATED, rows.MANAZER, rows.FAILED])
def test_a_card_the_manager_decided_starts_the_count_anew(db_session, poradca, outcome):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _fix_the_agreement_decided(db_session, version)
    _fix_card(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).outcome = outcome
    db_session.flush()

    _fix_card(db_session, version)

    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).round == 1
    assert agreement.fixes_in_a_row(db_session, version.id) == 0


def test_a_card_decided_without_the_agreement_starts_the_count_anew(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _fix_the_agreement_decided(db_session, version)
    _fix_card(db_session, version)  # the Manažér decided it himself — no round of the agreement on it

    _fix_card(db_session, version)

    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).round == 1


def test_other_cards_between_the_fixes_do_not_break_the_row(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _fix_the_agreement_decided(db_session, version)
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="programovanie",
        author="ai_agent",
        recipient="manazer",
        kind="consultation",
        content="otázka počas opravy",
        payload={"consultation": {"id": "q1", "source": "agent", "decisions": [{"key": "k", "options": []}]}},
    )

    _fix_card(db_session, version)

    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).round == 2


# ── the step to Verifikácia ──────────────────────────────────────────────────────────────────────────────────────────


async def _green(db_session, monkeypatch, *, with_agreement=True, rows_=GREEN):
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    if with_agreement:
        _with_agreement(db_session, version)
    github["rows"] = rows_
    await pipeline_runner.settle_ci_waits(db_session)
    db_session.refresh(state)
    return version, state


async def test_with_the_agreement_a_green_ci_steps_to_verification_said_as_the_cockpits(
    db_session,
    monkeypatch,
    dispatched,  # noqa: F811
):
    version, state = await _green(db_session, monkeypatch)

    assert (state.current_stage, state.status) == ("verifikacia", "agent_working")
    assert len(dispatched) == 1
    [note] = _gate_notes(db_session, version)
    assert note.content == "Kontroly na GitHube po Programovaní prešli: CI zelené (postup CI, beh 42)."
    [step] = _messages(db_session, version, kind="approval")
    assert (step.stage, step.author) == ("programovanie", "system")
    assert step.content == (
        "Kontroly na GitHube prešli a NEX Studio Visual spúšťa overenie samo — Staviteľ a Poradca pracujú v dohode. "
        "Keď Auditor nájde chybu, opravia ju v dohode; na teba sa NEX Studio Visual obráti, až keď nález neodstráni "
        "ani 5. oprava."
    )


async def test_after_a_fix_the_step_says_which_fix_it_is(db_session, monkeypatch, dispatched, poradca):  # noqa: F811
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    _with_agreement(db_session, version)
    for _ in range(2):
        _fix_the_agreement_decided(db_session, version)
    state.current_stage, state.current_actor, state.status, state.block_reason = (
        "programovanie",
        "ai_agent",
        "awaiting_manazer",
        None,
    )
    db_session.flush()
    github["rows"] = GREEN

    await pipeline_runner.settle_ci_waits(db_session)

    assert state.current_stage == "verifikacia"
    assert _messages(db_session, version, kind="approval")[-1].content == (
        "Kontroly na GitHube po 2. oprave z 5 prešli a NEX Studio Visual spúšťa overenie samo. Keď nález Auditora "
        "neodstráni ani 5. oprava, rozhodneš ty."
    )


async def test_without_the_agreement_the_step_stays_the_managers(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state = await _green(db_session, monkeypatch, with_agreement=False)

    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer")
    assert dispatched == [] and _messages(db_session, version, kind="approval") == []
    [note] = _gate_notes(db_session, version)
    assert (
        note.content
        == "Kontroly na GitHube po Programovaní prešli: CI zelené (postup CI, beh 42). Môžeš prejsť na overenie."
    )
    assert "schvalit" in _board(db_session, version.id).available_actions


async def test_a_red_ci_is_no_step(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state = await _green(db_session, monkeypatch, rows_=RED)

    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer")
    assert dispatched == [] and _messages(db_session, version, kind="approval") == []
    assert "opravit_podla_ci" in _board(db_session, version.id).available_actions
    [red] = _gate_notes(db_session, version)
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].id == red.id, "no step was tried"


async def test_while_the_ci_runs_the_screen_says_the_cockpit_takes_the_step(db_session, monkeypatch):
    version, state, _github = await _at_the_gate(db_session, monkeypatch)
    _with_agreement(db_session, version)
    board = _board(db_session, version.id)

    said = (  # DEV-663: what comes when the checks pass, and what when they fail
        "Programovanie je hotové. Keď kontroly na GitHube prejdú, NEX Studio Visual spustí overenie samo; keď zlyhajú, "
        "ponúkne sa „Vrátiť Staviteľovi na opravu“. Staviteľ a Poradca pracujú v dohode."
    )
    assert board.ci_gate is not None and board.ci_gate.message == said
    # The engine's sentence carries the button by its action; the board names it (DEV-376).
    assert orchestrator.programovanie_ci_pending_sentence(db_session, version.id) == (
        orchestrator.PROGRAMOVANIE_CI_PENDING_BY_AGREEMENT
    )


async def test_the_end_of_programovanie_says_it_for_an_account_with_the_agreement(db_session, monkeypatch):
    from backend.tests.integration.test_fix_round_is_remeasured import _collect, _finish_all_tasks, _plain_plan, _seed
    from tests.test_a_version_waits_for_its_ci import RUNNING, _github

    _github(monkeypatch, {"rows": RUNNING})
    version, state = _seed(db_session)
    _with_agreement(db_session, version)
    _plain_plan(db_session, version)
    _finish_all_tasks(db_session, version.id)

    await orchestrator._run_build_round(db_session, state, on_message=_collect([]))

    assert state.next_action == orchestrator.PROGRAMOVANIE_CI_PENDING_BY_AGREEMENT


async def test_with_tasks_left_there_is_no_step(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    github["rows"] = GREEN
    await orchestrator.settle_ci_waits(db_session)
    _with_agreement(db_session, version)
    _tasks_of(db_session, version.id)[0].status = "todo"
    db_session.flush()

    assert await agreement.step_to_verification(db_session, version.id) is False
    assert state.current_stage == "programovanie" and dispatched == []


async def test_a_green_of_an_older_commit_is_no_step(db_session, monkeypatch, dispatched):  # noqa: F811
    version, state = await _green(db_session, monkeypatch, with_agreement=False)
    _with_agreement(db_session, version)
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "0123456789ab")  # a commit after the green one

    assert await agreement.step_to_verification(db_session, version.id) is False
    assert state.current_stage == "programovanie" and dispatched == []


async def test_a_step_the_engine_refuses_stays_the_managers_said_why(db_session, monkeypatch, dispatched):  # noqa: F811
    async def busy(*_a, **_k):
        raise pipeline_publish.RunnerBusy(pipeline_publish.RUNNER_BUSY)

    monkeypatch.setattr(pipeline_publish, "apply_and_publish", busy)

    version, state = await _green(db_session, monkeypatch)

    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer")
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == (
        f"Overenie sa nedalo spustiť samo ({pipeline_publish.RUNNER_BUSY}) — stlač „Prejsť na overenie“."
    )


async def test_a_person_cannot_pass_his_step_off_as_the_cockpits(db_session, monkeypatch):
    version, state = await _green(db_session, monkeypatch, with_agreement=False)

    with pytest.raises(orchestrator.OrchestratorError) as refused:
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="schvalit",
            payload={"via": agreement.VIA, "by": agreement.BY_COCKPIT},
            acting_user=_owner(db_session, version),
        )
    assert str(refused.value) == agreement.NOT_A_PERSON
