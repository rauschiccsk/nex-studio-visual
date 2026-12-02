"""DEV-615 — a version starts Príprava only with something to work from, and a version made of tickets has them as
its brief.

02.12.2026 Orthodox Typikon 1.2.0: the Manažér founded the version without a written Zadanie and started it 11 s
later; its two tickets went in a minute and a half after. The Príprava brief sent the Staviteľ to read
``docs/specs/versions/v1.2.0/customer-requirements.md`` — a file that never existed — and carried no ticket. He
invented nothing and reported a fault of NEX Studio Visual; the Manažér could only press „Nahlásiť znova“ (8×).
A version made only of tickets is what the Director asked for on 21.11.2026: „ponechať len jediný zdroj - PLANE
tikety.“ — on the fix: „Súhlasím“.
"""

from __future__ import annotations

import pytest

from backend.api.routes.pipeline import _board
from backend.db.models.pipeline import PipelineState
from backend.db.models.version_tickets import VersionTicket
from backend.services import orchestrator
from backend.services.pipeline_status import PipelineStatusBlock
from tests.test_orchestrator_v2_priprava_dial import _make_version

TICKET_LINE = "DEV-608: Otpust bez skratiek — Každá skratka v otpuste sa vytlačí v plnom znení."


@pytest.fixture
def world(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    version, project = _make_version(db_session)
    prompts: list[str] = []

    async def _fake(db, *, version_id, role, stage, prompt, **_kw):
        prompts.append(prompt)
        return PipelineStatusBlock(stage=stage, kind="question", summary="?", question="Bod 1?", awaiting="manazer")

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _fake)
    return {"db": db_session, "version": version, "project": project, "prompts": prompts, "root": tmp_path}


def _zadanie_rel(world) -> str:
    return f"docs/specs/versions/v{world['version'].version_number}/customer-requirements.md"


def _write_zadanie(world, text: str) -> None:
    path = world["root"] / world["project"].slug / _zadanie_rel(world)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _put_in_ticket(world) -> None:
    world["db"].add(
        VersionTicket(
            version_id=world["version"].id,
            plane_issue_id="issue-608",
            plane_identifier="DEV-608",
            title="Otpust bez skratiek",
            text="Každá skratka v otpuste sa vytlačí v plnom znení.",
        )
    )
    world["db"].flush()


def _no_brief(world) -> str:
    return (
        f"Verzia {world['version'].version_number} nemá zadanie — napíš ho na stránke verzie a ulož tlačidlom "
        "„Uložiť Zadanie“, alebo zaraď tiket na karte „Plane tikety“ tlačidlom „Zaradiť do verzie“. Potom spusti "
        "tvorbu špecifikácie."
    )


async def _opening_brief(world) -> str:
    await orchestrator.apply_action(world["db"], version_id=world["version"].id, action="start")
    await orchestrator.run_dispatch(world["db"], world["version"].id)
    return world["prompts"][-1]


# ── the start ────────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_a_version_without_a_zadanie_or_a_ticket_does_not_start(world):
    with pytest.raises(orchestrator.OrchestratorConflict) as refused:
        await orchestrator.apply_action(world["db"], version_id=world["version"].id, action="start")

    assert str(refused.value) == _no_brief(world)
    assert world["db"].query(PipelineState).filter_by(version_id=world["version"].id).first() is None
    assert world["prompts"] == []


async def test_a_blank_zadanie_is_no_zadanie(world):
    _write_zadanie(world, "  \n\n")

    with pytest.raises(orchestrator.OrchestratorConflict):
        await orchestrator.apply_action(world["db"], version_id=world["version"].id, action="start")


def test_the_board_says_why_the_start_is_held_and_lets_it_go_with_a_ticket(world):
    held = _board(world["db"], world["version"].id)
    assert held.available_actions == ["start"]
    assert held.start_held == _no_brief(world)

    _put_in_ticket(world)

    assert _board(world["db"], world["version"].id).start_held is None


# ── the brief ────────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_a_version_of_tickets_starts_and_its_tickets_are_its_zadanie(world):
    _put_in_ticket(world)

    brief = await _opening_brief(world)

    assert (
        f"1. ZADANIE tejto verzie sú tikety v časti „{orchestrator.BACKLOG_HEADING}“ na konci tohto pokynu — súbor "
        f"Zadania (`{_zadanie_rel(world)}`) verzia nemá." in brief
    )
    assert f"NAČÍTAJ Zadanie (`{_zadanie_rel(world)}`)" not in brief
    assert TICKET_LINE in brief


async def test_a_version_with_its_zadanie_reads_the_file_and_its_tickets_ride_with_it(world):
    _write_zadanie(world, "# Zadanie\nOtpust bez skratiek.\n")
    _put_in_ticket(world)

    brief = await _opening_brief(world)

    assert f"1. NAČÍTAJ Zadanie (`{_zadanie_rel(world)}`)" in brief
    assert "ZADANIE tejto verzie sú tikety" not in brief
    assert TICKET_LINE in brief


async def test_a_version_with_only_its_zadanie_starts(world):
    _write_zadanie(world, "# Zadanie\nOtpust bez skratiek.\n")

    brief = await _opening_brief(world)

    assert f"1. NAČÍTAJ Zadanie (`{_zadanie_rel(world)}`)" in brief
    assert orchestrator.BACKLOG_HEADING not in brief
