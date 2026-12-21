"""DEV-549 — a fault of the cockpit Poradca finds in the agreement: the ticket is filed, the build waits for the fix,
and „Prečítaj odpoveď v tikete“ goes on with the technical team's answer.

29.11.2026 Orthodox Hermenia 2.0.0: twice Poradca found the Staviteľ stood on a fault of the cockpit (DEV-545,
DEV-546); the Director filed both tickets by hand and the build waited on a card that advised fixing the application.
The Director: „…keď Poradca zistí, problém kokpitu tak nech to vysvetlí aj Staviteľovi … Poradca spraví pre teba
tiket … za ten čas kokpit čaká … Na obrazovke v kokpite bude tlačidlo "Prečítaj odpoveď v tikete". … pri chybe
kokpitu sa pozastaví vývoj, ide najprv oprava a potom pokračujeme.“
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.services import action_labels, agreement, cockpit_fault, orchestrator, plane_tickets
from backend.services.orchestrator import OrchestratorError
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    _answered,
    _client,
    _messages,
    _owner,
    _question,
    _spec_closed,
    _state,
    _with_agreement,
    dispatched,
    poradca,
)

FAULT = (
    "Karta radí opravovať aplikáciu, no aplikácia je v poriadku — kontrola katalógu Sprievodcu v kokpite nečíta adresu "
    "s otáznikom.\n"
    "<tiket-nsv>Kontrola katalógu Sprievodcu nečíta adresu s otáznikom\n"
    "Krok `/manual?tab=convention` kontrola nepriradí obrazovke /manual (orchestrator._screen_of).</tiket-nsv>"
)
ANSWER = "Andros Dedo — opravené v kokpite 5.0.3: kontrola číta adresu bez otáznika. Spustite Verifikáciu znova."


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


@pytest.fixture
def quiet(monkeypatch):
    """The escalation to the technical team (its channel file and Telegram) stays out of the run."""
    sent: list[dict] = []

    async def escalate(**kw):
        sent.append(kw)

    monkeypatch.setattr(orchestrator.dedo_escalation, "escalate_to_dedo", escalate)
    return sent


async def _stopped(db, version, content: str = FAULT) -> Agreement:
    _with_agreement(db, version)
    record = agreement.start_if_wanted(db, version.id, poradca_problems=[])
    await agreement.settle_in(db, _answered(db, record, content))
    return db.get(Agreement, record.id)


def _close_ticket(plane: FakePlane, *comments: str, state: str = "s-done") -> dict:
    issue = next(iter(plane.issues.values()))
    issue["state"] = state
    plane.comments[issue["id"]] = [{"comment_html": f"<p>{c}</p>"} for c in comments]
    return issue


# ── the stop ──────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_poradca_finding_a_fault_of_the_cockpit_files_the_ticket_and_the_build_waits(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
    quiet,
):
    version = _seed_consultation(db_session)

    record = await _stopped(db_session, version)

    issue = next(iter(plane.issues.values()))
    assert issue["name"] == "Kontrola katalógu Sprievodcu nečíta adresu s otáznikom"
    assert (
        "Robí: Andros Dedo" in issue["description_html"] and "Kontext z NEX Studio Visual" in issue["description_html"]
    )
    assert sorted(issue["labels"]) == ["l-andros", "l-bug"]
    identifier = f"DEV-{issue['sequence_id']}"
    state = _state(db_session, version)
    assert (state.status, state.block_reason) == ("blocked", "framework_issue")
    assert (record.outcome, record.reason) == (rows.COCKPIT, cockpit_fault.REASON.format(identifier=identifier))
    told = _messages(db_session, version, author="poradca", recipient="ai_agent")
    assert told[-1].content == cockpit_fault.TO_BUILDER.format(ticket=f" (tiket {identifier})")
    notice = _messages(db_session, version, author="system", recipient="manazer")[-1]
    assert notice.content == action_labels.name_buttons(cockpit_fault.TO_MANAZER.format(identifier=identifier), {})
    assert notice.content.endswith("stlač „Prečítaj odpoveď v tikete“.")
    assert action_labels.state_sentence(db_session, state) == (
        f"Vývoj čaká na opravu NEX Studio Visual (tiket {identifier}). Keď technický tím v tikete odpovie, stlač "
        "„Prečítaj odpoveď v tikete“."
    )
    assert notice.payload["ticket"]["identifier"] == identifier
    assert cockpit_fault.ticket_of(db_session, version.id)["identifier"] == identifier
    assert "Tiket: " + identifier in quiet[0]["dedo_message"]
    # nothing of the cards was decided — the fix goes first
    assert _messages(db_session, version, author="poradca", kind="answer") == [] and dispatched == []


async def test_the_staviteľ_reads_poradcas_explanation_without_the_block(db_session, poradca, plane, quiet):  # noqa: F811
    version = _seed_consultation(db_session)

    await _stopped(db_session, version)

    said = _messages(db_session, version, author="poradca", recipient="ai_agent")[0].content
    assert "kontrola katalógu Sprievodcu v kokpite nečíta adresu" in said and "tiket-nsv" not in said


async def test_a_ticket_plane_refuses_still_stops_the_build_and_says_why(db_session, poradca, monkeypatch, quiet):  # noqa: F811
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(FakePlane(status=500)))
    version = _seed_consultation(db_session)

    record = await _stopped(db_session, version)

    state = _state(db_session, version)
    assert (state.status, state.block_reason, record.outcome) == ("blocked", "framework_issue", rows.COCKPIT)
    assert record.reason.startswith("Chyba NEX Studio Visual — tiket sa založiť nepodarilo (")
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content.startswith(
        "Poradca našiel chybu NEX Studio Visual, nie aplikácie; tiket sa založiť nepodarilo ("
    )
    assert cockpit_fault.ticket_of(db_session, version.id) is None and len(quiet) == 1


@pytest.mark.parametrize("kind", ["cards", "question", "spec"])
async def test_every_kind_of_round_stops_so(db_session, poradca, plane, quiet, kind):  # noqa: F811
    version = _seed_consultation(db_session)
    if kind == "question":
        _question(db_session, version, "Prečo kontrola hlási chybu, ktorú nevidím?")
    elif kind == "spec":
        _spec_closed(db_session, version)

    record = await _stopped(db_session, version)

    assert (record.kind, record.outcome) == (kind, rows.COCKPIT)
    assert _state(db_session, version).block_reason == "framework_issue"


def test_poradca_is_told_how_to_say_a_fault_of_the_cockpit_in_every_round():
    for subject in (
        agreement.Subject(rows.KIND_QUESTION, 1, text="Smiem?", stage="programovanie"),
        agreement.Subject(rows.KIND_SPEC, 1, text="", stage="priprava"),
        agreement.Subject(rows.KIND_CARDS, 1, consultation={"decisions": []}, stage="navrh"),
    ):
        assert agreement.COCKPIT_FAULT_HINT in agreement.question_for(subject, 1, 5), subject.kind
    assert "<tiket-nsv>" in agreement.COCKPIT_FAULT_HINT and "najprv oprava, potom pokračujeme" in (
        agreement.COCKPIT_FAULT_HINT
    )


async def test_the_dialog_shows_the_round_as_a_fault_of_the_cockpit(db_session, poradca, plane, quiet):  # noqa: F811
    version = _seed_consultation(db_session)

    await _stopped(db_session, version)

    topic = agreement.dialog(db_session, version.id)[-1]
    assert topic["status"] == "cockpit" and topic["rounds"][-1]["reason"].startswith(
        "Chyba NEX Studio Visual — tiket DEV-"
    )


# ── the board ─────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_the_board_offers_only_reading_the_answer(db_session, poradca, plane, quiet):  # noqa: F811
    from backend.api.routes.pipeline import router

    version = _seed_consultation(db_session)
    await _stopped(db_session, version)
    client = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline")

    board = client.get(f"/api/v1/pipeline/{version.id}").json()
    waiting = client.get(f"/api/v1/pipeline/{version.id}/cockpit-ticket").json()

    assert board["available_actions"] == ["precitat_odpoved"]
    assert board["action_labels"]["precitat_odpoved"] == "Prečítaj odpoveď v tikete"
    assert (waiting["state"], waiting["answered"]) == ("Todo", False)
    _close_ticket(plane, ANSWER)
    assert client.get(f"/api/v1/pipeline/{version.id}/cockpit-ticket").json()["answered"] is True


def test_a_build_not_stopped_on_a_ticket_has_none(db_session):
    from backend.api.routes.pipeline import router

    version = _seed_consultation(db_session)
    client = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline")

    assert client.get(f"/api/v1/pipeline/{version.id}/cockpit-ticket").json() is None
    assert "precitat_odpoved" not in client.get(f"/api/v1/pipeline/{version.id}").json()["available_actions"]


# ── „Prečítaj odpoveď v tikete“ ───────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "state,comments",
    [
        ("s-ip", (ANSWER,)),  # signed, but the ticket is still open — a cockpit ticket is Done only in PROD
        ("s-done", ("Opravené.",)),  # closed, but nobody of the team signed an answer
        ("s-done", ()),
    ],
)
async def test_without_the_teams_answer_in_a_closed_ticket_nothing_moves(
    db_session,
    poradca,  # noqa: F811
    plane,
    quiet,
    state,
    comments,
):
    version = _seed_consultation(db_session)
    await _stopped(db_session, version)
    issue = _close_ticket(plane, *comments, state=state)
    written = len(_messages(db_session, version))

    with pytest.raises(OrchestratorError) as refused:
        await orchestrator.apply_action(db_session, version_id=version.id, action="precitat_odpoved", payload={})

    column = {"s-ip": "In Progress", "s-done": "Done"}[state]
    assert str(refused.value) == cockpit_fault.NO_ANSWER.format(identifier=f"DEV-{issue['sequence_id']}", state=column)
    assert (_state(db_session, version).status, _state(db_session, version).block_reason) == (
        "blocked",
        "framework_issue",
    )
    assert len(_messages(db_session, version)) == written


async def test_the_answer_read_releases_the_build_and_it_goes_on_with_it(
    db_session,
    poradca,  # noqa: F811
    plane,
    quiet,
):
    version = _seed_consultation(db_session)
    await _stopped(db_session, version)
    issue = _close_ticket(plane, "Andros Dedo — pozerám sa na to.", "Bez podpisu.", ANSWER)
    identifier = f"DEV-{issue['sequence_id']}"

    state = await orchestrator.apply_action(db_session, version_id=version.id, action="precitat_odpoved", payload={})

    assert (state.status, state.current_actor) == ("agent_working", orchestrator.AI_AGENT_ROLE)
    read = _messages(db_session, version, author="poradca", recipient="ai_agent")[-1]
    assert read.content == cockpit_fault.READ.format(identifier=identifier)
    team = _messages(db_session, version, author="dedo")[-1]
    assert team.content == ANSWER and team.payload["ticket"] == identifier and team.payload["dedo_unblock"] is True
    assert (
        orchestrator.dispatch_directive(db_session, version.id, "precitat_odpoved", {}, state.current_stage)
        == orchestrator.FRAMEWORK_RESUME_DIRECTIVE
    )
    assert cockpit_fault.ticket_of(db_session, version.id) is None


async def test_a_build_that_waits_on_no_ticket_has_nothing_to_read(db_session):
    version = _seed_consultation(db_session)

    with pytest.raises(OrchestratorError, match="nečaká na tiket NEX Studio Visual"):
        await orchestrator.apply_action(db_session, version_id=version.id, action="precitat_odpoved", payload={})


async def test_a_stop_without_a_ticket_keeps_only_the_teams_own_release(db_session, poradca, monkeypatch, quiet):  # noqa: F811
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(FakePlane(status=500)))
    version = _seed_consultation(db_session)
    await _stopped(db_session, version)

    assert orchestrator.determine_available_actions(_state(db_session, version)) == {"nahlasit_znova"}
    with pytest.raises(OrchestratorError, match="nečaká na tiket NEX Studio Visual"):
        await orchestrator.apply_action(db_session, version_id=version.id, action="precitat_odpoved", payload={})


# ── the charters ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_both_charters_carry_the_rule_fix_first_then_go_on():
    templates = Path(__file__).resolve().parents[1] / "templates"
    builder = (templates / "ai-agent-charter.md").read_text(encoding="utf-8")
    advisor = (templates / "poradca-charter.md").read_text(encoding="utf-8")

    for charter in (builder, advisor):
        assert "najprv oprava, potom pokračujeme" in charter
    assert "<tiket-nsv>" in advisor and "Prečítaj odpoveď v tikete" in builder
