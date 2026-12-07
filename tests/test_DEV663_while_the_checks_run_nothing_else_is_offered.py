"""DEV-663 — while a version waits for its checks on GitHub, the cockpit says that one thing and offers nothing else.

07.12.2026, the fast fix NEX Inbox 2.0.1: Verifikácia passed and the version waited for its checks. The strip above read
„čaká na teba“ and counted it, the bar below said „NEX Studio Visual pokračuje samo“, and beside it the fast fix offered
„Preniesť do riadnej verzie“ — with „Uprav“ and the message to the Staviteľ open, which would start a turn beside the
wait the cockpit settles by itself. Director: „Nepáčia sa mi takéto nejednoznačnosti a nejasnosti, ešte beží CI ale
paralelne systém ponúka niečo iné.“ — and the rule for every screen: „…tam má byť všetko čo je dôležité na pochopenie
aktuálneho stavu a nemá byť tam nič čo s tým nesúvisí…“ On the proposal: „Súhlasím, založ tiket a implementuj.“
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from backend.api.routes.pipeline import _board
from backend.db.models.pipeline import PipelineMessage, waits_on_checks
from backend.services import orchestrator, standing
from backend.services.orchestrator import OrchestratorError
from backend.tests.test_the_step_to_verification_waits_for_ci import _at_the_gate
from tests.test_a_version_waits_for_its_ci import GREEN, _passed_while_ci_runs

#: Every action a person can send to a settled build, with a payload its handler would take.
PERSON_ACTIONS = [
    ("uprav", {"comment": "Prerob formulár."}),
    ("ask", {"text": "Čo ešte robíš?"}),
    ("na_riadnu_verziu", {}),
    ("zopakovat_konzultaciu", {}),
    ("verdict", {"verdict": "PASS"}),
    ("pokracovat", {}),
]


async def _waiting_after_verification(db_session, monkeypatch):
    """The fast fix of 07.12.2026: Verifikácia passed, its checks still run."""
    version, state, github = await _passed_while_ci_runs(db_session, monkeypatch, flow_type="fast_fix", dial="plna")
    assert (state.current_stage, state.status) == ("verifikacia", "awaiting_manazer") and waits_on_checks(state)
    return version, state, github


async def _waiting_after_programovanie(db_session, monkeypatch):
    version, state, github = await _at_the_gate(db_session, monkeypatch)
    assert (state.current_stage, state.status) == ("programovanie", "awaiting_manazer") and waits_on_checks(state)
    return version, state, github


WAITS = [_waiting_after_verification, _waiting_after_programovanie]


def _messages(db_session, version_id) -> int:
    return db_session.execute(
        select(func.count()).select_from(PipelineMessage).where(PipelineMessage.version_id == version_id)
    ).scalar_one()


# --- nothing is offered ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("wait", WAITS, ids=["after_verifikacia", "after_programovanie"])
async def test_while_the_checks_run_the_board_offers_nothing(db_session, monkeypatch, wait):
    version, state, _github = await wait(db_session, monkeypatch)

    assert orchestrator.determine_available_actions(state) == set()
    assert _board(db_session, version.id).available_actions == []


async def test_the_fast_fix_does_not_offer_its_move_to_a_regular_version_while_the_checks_run(db_session, monkeypatch):
    version, _state, _github = await _waiting_after_verification(db_session, monkeypatch)

    assert "na_riadnu_verziu" not in _board(db_session, version.id).available_actions


async def _regular_version_waiting(db_session, monkeypatch):
    """A regular version — after green it stands for the person's sign-off (a fast fix would sign itself off)."""
    version, state, github = await _passed_while_ci_runs(db_session, monkeypatch)
    assert waits_on_checks(state)
    return version, state, github


async def test_once_the_checks_are_green_the_offer_comes_back(db_session, monkeypatch):
    version, state, github = await _regular_version_waiting(db_session, monkeypatch)
    github["rows"] = GREEN

    await orchestrator.settle_ci_waits(db_session)

    assert not waits_on_checks(state)
    assert "schvalit" in _board(db_session, version.id).available_actions, "after the wait the step is the person's"


# --- nothing is taken -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("wait", WAITS, ids=["after_verifikacia", "after_programovanie"])
@pytest.mark.parametrize(("action", "payload"), PERSON_ACTIONS, ids=[a for a, _ in PERSON_ACTIONS])
async def test_while_the_checks_run_every_action_is_refused_and_the_wait_stays(
    db_session, monkeypatch, wait, action, payload
):
    version, state, _github = await wait(db_session, monkeypatch)
    before = _messages(db_session, version.id)

    with pytest.raises(OrchestratorError) as refused:
        await orchestrator.apply_action(db_session, version_id=version.id, action=action, payload=dict(payload))

    assert str(refused.value) == orchestrator.CHECKS_WAIT_REFUSAL
    assert waits_on_checks(state) and state.status == "awaiting_manazer"
    assert _messages(db_session, version.id) == before


@pytest.mark.parametrize("wait", WAITS, ids=["after_verifikacia", "after_programovanie"])
async def test_while_the_checks_run_a_message_to_the_builder_is_refused_unrecorded(db_session, monkeypatch, wait):
    version, state, _github = await wait(db_session, monkeypatch)
    before = _messages(db_session, version.id)

    with pytest.raises(OrchestratorError) as refused:
        await orchestrator.relay_manazer_message(db_session, version_id=version.id, text="Ešte jedna vec.")

    assert str(refused.value) == orchestrator.CHECKS_WAIT_REFUSAL
    assert waits_on_checks(state) and state.status == "awaiting_manazer"
    assert _messages(db_session, version.id) == before


def test_the_refusal_says_what_the_build_waits_for_and_that_it_goes_on_by_itself():
    assert orchestrator.CHECKS_WAIT_REFUSAL == (
        "Kontroly na GitHube ešte bežia — kým dobehnú, stavba nič neprijíma. Potom NEX Studio Visual ponúkne ďalší "
        "krok samo."
    )


# --- the strip Rozpracované and Prehľad -----------------------------------------------------------------------------


@pytest.mark.parametrize("wait", WAITS, ids=["after_verifikacia", "after_programovanie"])
async def test_the_overview_says_the_build_waits_for_github_not_for_a_person(db_session, monkeypatch, wait):
    version, _state, _github = await wait(db_session, monkeypatch)

    [open_version] = [v for v in standing._open_versions(db_session, version.project_id) if v.version_id == version.id]

    assert open_version.waits_on_checks is True
    assert standing._order(open_version) == standing._ORDER["agent_working"]


async def test_a_build_waiting_for_the_person_is_not_marked(db_session, monkeypatch):
    version, state, github = await _regular_version_waiting(db_session, monkeypatch)
    github["rows"] = GREEN
    await orchestrator.settle_ci_waits(db_session)
    assert state.status == "awaiting_manazer"

    [open_version] = [v for v in standing._open_versions(db_session, version.project_id) if v.version_id == version.id]

    assert open_version.waits_on_checks is False
    assert standing._order(open_version) == standing._ORDER["awaiting_manazer"]
