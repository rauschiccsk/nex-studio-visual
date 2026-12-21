"""DEV-540 — the Staviteľ and Poradca settle the Staviteľ's questions, the Špecifikácia and the plan between themselves
in rounds; the Manažér decides only what is his and what they do not agree on.

Director 28.11.2026: „Ak vzniknú otázky Staviteľa zadá ich priamo Poradcovi. Poradca odpovie avšak Staviteľ neprijíma
ich slepo ale vyhodnotí. … Takto to môže pokračovať 5 krát - toto je default počet by som chcel mať v Nastaveniach. Ak
po 5 pokusov Staviteľ a Poradca nevedeli odstrániť problém až potom kokpit sa obráti na mňa na definitívne
rozhodnutie. Taký istý postup bude aj pri: Schválení špecifikácie, Schválení plánu, Pri otázkach programátora.“ —
„v riadiacom centre by som chcel vidieť obsah ich rozhovoru“.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.db.models.poradca import DONE, FAILED, RUNNING, PoradcaMessage
from backend.db.models.projects import Project
from backend.services import agreement, orchestrator, pipeline_runner, system_setting
from backend.services.orchestrator import OrchestratorError
from backend.services.pipeline_status import PipelineStatusBlock
from tests.test_orchestrator_v2_consultation import _seed_consultation

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"

CARDS_ANSWER = """Posúdil som obe karty.

<posudok karta="1">
voľba: Voľba B1
prečo: A1 by rozbila export.
pokyn: Pri exporte over aj dobropis so zápornou sumou.
Pridaj naň skúšku.
</posudok>

<posudok karta="2">
voľba: Voľba A2
prečo: Zodpovedá Špecifikácii §3.
pokyn: —
</posudok>
"""
INSTRUCTION_1 = "Pri exporte over aj dobropis so zápornou sumou.\nPridaj naň skúšku."


def _owner(db, version) -> User:
    return db.get(User, db.get(Project, version.project_id).created_by)


def _state(db, version) -> PipelineState:
    return db.execute(select(PipelineState).where(PipelineState.version_id == version.id)).scalar_one()


def _with_agreement(db, version) -> None:
    _owner(db, version).agreement = True
    db.flush()


@pytest.fixture
def poradca(monkeypatch):
    """Poradca stands ready; a question is recorded and its answer starts empty, as the runner leaves it."""
    from backend.services.poradca import readiness, runner

    asked: list[tuple] = []

    def ask(db, conversation, question, user, files=(), *, on_done=None):
        answer = PoradcaMessage(conversation_id=conversation.id, author="poradca", content="", status=RUNNING)
        db.add(answer)
        db.flush()
        asked.append((conversation, question, user, on_done))
        return None, answer

    monkeypatch.setattr(runner, "ask", ask)
    monkeypatch.setattr(readiness, "problems", lambda: [])
    return asked


@pytest.fixture
def dispatched(monkeypatch):
    """The Staviteľ's next turns the actions scheduled — never run here."""
    turns: list[tuple] = []
    monkeypatch.setattr(pipeline_runner, "schedule_dispatch", lambda version_id, directive: turns.append(directive))
    return turns


def _answered(db, record: Agreement, content: str, status: str = DONE) -> uuid.UUID:
    message = db.get(PoradcaMessage, record.answer_message_id)
    message.content, message.status = content, status
    db.flush()
    return message.id


def _messages(db, version, **where) -> list[PipelineMessage]:
    query = select(PipelineMessage).where(PipelineMessage.version_id == version.id)
    for name, value in where.items():
        query = query.where(getattr(PipelineMessage, name) == value)
    return list(db.execute(query.order_by(PipelineMessage.seq)).scalars())


# ── reading Poradca's answer ─────────────────────────────────────────────────────────────────────────────────────


def test_each_assessment_is_read_with_its_choice_why_instruction_and_a_word_for_the_manazer():
    answer = CARDS_ANSWER + '<posudok karta="3">\nmanažér: peniaze — týka sa peňazí zákazníka.\n</posudok>'

    found = agreement.parse_cards(answer)

    assert found[1] == agreement.Assessment("Voľba B1", "A1 by rozbila export.", INSTRUCTION_1, None)
    assert found[2] == agreement.Assessment("Voľba A2", "Zodpovedá Špecifikácii §3.", None, None)
    assert found[3] == agreement.Assessment("", "", None, "Peniaze — týka sa peňazí zákazníka.", "peniaze")


def test_the_verdict_and_the_word_for_the_manazer_are_read_and_the_blocks_go_from_what_people_read():
    assert agreement.verdict("1. Chýba X.\n<dohoda>nesúhlas</dohoda>") is False
    assert agreement.verdict("V poriadku.\n<dohoda>súhlas</dohoda>") is True
    assert agreement.verdict("Bez bloku.") is None
    assert (
        agreement.manazer_only("Neviem.\n<manazer>mazanie — staré faktúry.</manazer>")
        == "Mazanie údajov — staré faktúry."
    )
    assert agreement.plain("Text.\n<dohoda>súhlas</dohoda>") == "Text."


def test_a_card_tied_to_one_the_manazer_decides_waits_for_him_too_through_the_ties():
    decisions = [
        {"key": "a", "related": [{"key": "b"}]},
        {"key": "b"},
        {"key": "c", "related": [{"key": "b"}]},
        {"key": "d"},
    ]

    assert agreement.held_back(decisions, {"a"}) == {"a", "b", "c"}
    assert agreement.held_back(decisions, set()) == set()


# ── a round starts ───────────────────────────────────────────────────────────────────────────────────────────────


def test_the_cards_go_to_poradca_only_for_an_account_with_the_agreement_and_once(db_session, poradca):
    version = _seed_consultation(db_session)
    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]) is None and poradca == []

    _with_agreement(db_session, version)
    first = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    again = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert first is not None and again.id == first.id and len(poradca) == 1
    conversation, question, user, on_done = poradca[0]
    assert user.id == _owner(db_session, version).id and conversation.review_stage == "navrh"
    assert question.startswith("Dohoda so Staviteľom (kolo 1 z 5)")
    assert "Karta 2: Otázka 2?" in question and "manažér:" in question
    assert on_done is agreement.settle
    assert (first.kind, first.round, first.outcome) == (rows.KIND_CARDS, 1, rows.ASKING)


def test_when_poradca_cannot_run_the_manazer_decides_and_hears_why(db_session, poradca):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)

    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=["chýba kód Claude"])

    assert (record.outcome, record.reason) == (rows.FAILED, agreement.NOT_READY.format(why="chýba kód Claude"))
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == record.reason
    assert poradca == []


def _objection(db, version, *, objection: str) -> None:
    """The Staviteľ puts the cards again — with his objection to Poradca's proposal, or as a new topic."""
    decisions = [
        {**d, "objection": objection}
        for d in _messages(db, version, kind="consultation")[-1].payload["consultation"]["decisions"]
    ]
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="navrh",
        author="ai_agent",
        recipient="manazer",
        kind="consultation",
        content="konzultácia znova",
        payload={
            "consultation": {"id": f"c{uuid.uuid4().hex[:4]}", "source": "auditor_upfront", "decisions": decisions}
        },
    )


def test_an_objection_is_the_next_round_and_past_the_setting_the_manazer_decides(db_session, poradca):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    system_setting.upsert(db_session, "dohoda_kola", "2")
    try:
        first = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
        first.outcome = rows.AGREED
        _objection(db_session, version, objection="B1 nerieši dobropisy.")
        second = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
        second.outcome = rows.AGREED
        _objection(db_session, version, objection="Stále nie.")
        third = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    finally:
        system_setting.invalidate_cache()

    assert [first.round, second.round, third.round] == [1, 2, 3]
    assert len(poradca) == 2 and "Staviteľ nesúhlasí s tvojím návrhom z predošlého kola: B1 nerieši" in poradca[1][1]
    assert (third.outcome, third.reason) == (rows.ESCALATED, agreement.ESCALATED.format(rounds=2))
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == third.reason


def test_cards_without_an_objection_are_a_new_topic_round_one(db_session, poradca):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).outcome = rows.AGREED
    _objection(db_session, version, objection="")

    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).round == 1


def test_the_rounds_are_a_setting_one_to_ten_five_by_default(db_session):
    assert agreement.max_rounds(db_session) == 5
    for wrong in ("0", "11", "x", "2.5"):
        with pytest.raises(ValueError):
            system_setting.upsert(db_session, "dohoda_kola", wrong)


# ── Poradca's answer goes on ─────────────────────────────────────────────────────────────────────────────────────


async def test_poradcas_proposal_decides_the_cards_as_his_and_the_staviter_weighs_it(db_session, poradca, dispatched):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(db_session, _answered(db_session, record, CARDS_ANSWER))

    said = _messages(db_session, version, author="poradca")
    assert said[0].kind == "notification" and said[0].content.startswith("Poradca v dohode so Staviteľom (kolo 1 z 5)")
    assert "A1 by rozbila export." in said[0].content
    decided = [m for m in said if m.kind == "answer"]
    assert [m.payload["consultation_decision"]["label"] for m in decided] == ["Voľba B1", "Voľba A2"]
    assert decided[0].payload["consultation_decision"]["note"] == INSTRUCTION_1
    assert {m.payload["consultation_decision"]["via"] for m in decided} == {agreement.VIA}
    assert decided[0].content.endswith(agreement.DECIDED_SUFFIX)
    assert _messages(db_session, version, author="manazer", kind="answer") == []
    assert db_session.get(Agreement, record.id).outcome == rows.AGREED
    assert _state(db_session, version).status == "agent_working"
    assert dispatched[0].startswith(agreement.CARDS_DIRECTIVE_HEAD)
    assert "Otázka 1? → Voľba B1 (poznámka: Pri exporte" in dispatched[0] and "[návrh Poradcu]" in dispatched[0]


async def test_a_card_only_the_manazer_decides_and_the_cards_tied_to_it_wait_for_him(db_session, poradca, dispatched):
    version = _seed_consultation(db_session)
    message = _messages(db_session, version, kind="consultation")[-1]
    decisions = message.payload["consultation"]["decisions"]
    decisions[1]["related"] = [{"key": "d1", "why": "spolu určujú export"}]
    third = {**decisions[0], "key": "d3", "question": "Otázka 3?", "related": []}
    message.payload = {"consultation": {**message.payload["consultation"], "decisions": [*decisions, third]}}
    db_session.flush()
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    answer = CARDS_ANSWER.replace(
        "pokyn: —\n</posudok>", "pokyn: —\nmanažér: peniaze — týka sa peňazí zákazníka.\n</posudok>"
    )
    answer += '\n<posudok karta="3">\nvoľba: Voľba A1\nprečo: Stačí.\npokyn: —\n</posudok>'

    await agreement.settle_in(db_session, _answered(db_session, record, answer))

    decided = _messages(db_session, version, author="poradca", kind="answer")
    assert [m.payload["consultation_decision"]["key"] for m in decided] == ["d3"]
    done = db_session.get(Agreement, record.id)
    assert done.outcome == rows.MANAZER
    assert done.reason == agreement.CARDS_FOR_MANAZER.format(
        list=f"karta 1 ({agreement.TIED.format(card=2)}), karta 2 (Peniaze — týka sa peňazí zákazníka.)"
    )
    assert (_state(db_session, version).status, dispatched) == ("blocked", [])
    shown = agreement.current(db_session, version.id)
    assert shown["outcome"] == rows.MANAZER and [p["number"] for p in shown["proposals"]] == [1, 2, 3]
    assert shown["proposals"][1]["manazer"] == "Peniaze — týka sa peňazí zákazníka."


async def test_every_card_the_manazer_is_left_shows_him_the_agreed_proposal_a_tied_one_too(
    db_session, poradca, dispatched
):
    """DEV-775 — Orthodox Register 0.2.0, 17.12.2026: Poradca left the Manažér cards 1 and 3 with a reason and card 2
    for its tie to card 1. The notice named all three, but the screen read only Poradca's own reasons: card 2 came
    without „Schváliť“, before card 1 was answered and after."""
    version = _seed_consultation(db_session)
    message = _messages(db_session, version, kind="consultation")[-1]
    decisions = message.payload["consultation"]["decisions"]
    decisions[1]["related"] = [{"key": "d1", "why": "spolu určujú export"}]
    third = {**decisions[0], "key": "d3", "question": "Otázka 3?", "related": []}
    message.payload = {"consultation": {**message.payload["consultation"], "decisions": [*decisions, third]}}
    db_session.flush()
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    answer = CARDS_ANSWER.replace(
        "Pridaj naň skúšku.\n</posudok>", "Pridaj naň skúšku.\nmanažér: prístupy — kto smie meniť záznamy.\n</posudok>"
    )
    answer += (
        '\n<posudok karta="3">\nvoľba: Voľba A1\nprečo: Stačí.\npokyn: —\n'
        "manažér: prístupy — kto vidí matriku.\n</posudok>"
    )

    await agreement.settle_in(db_session, _answered(db_session, record, answer))

    tied = agreement.TIED.format(card=1)
    done = db_session.get(Agreement, record.id)
    assert done.reason == agreement.CARDS_FOR_MANAZER.format(
        list=f"karta 1 (Prístupy — kto smie meniť záznamy.), karta 2 ({tied}), karta 3 (Prístupy — kto vidí matriku.)"
    )
    shown = agreement.current(db_session, version.id)["proposals"]
    assert [p["manazer"] for p in shown] == ["Prístupy — kto smie meniť záznamy.", tied, "Prístupy — kto vidí matriku."]
    assert [p["tied_to"] for p in shown] == [None, 1, None]

    # The Manažér approves card 1 — card 2 still waits for him, with Poradca's proposal to approve.
    db_session.add(
        PipelineMessage(
            version_id=version.id,
            seq=message.seq + 50,
            stage=message.stage,
            author="manazer",
            recipient="ai_agent",
            kind="answer",
            content="Voľba B1",
            payload={"consultation_decision": {"key": "d1", "label": "Voľba B1"}},
        )
    )
    db_session.flush()
    said = [p["manazer"] for p in agreement.current(db_session, version.id)["proposals"]]
    assert said[1:] == [tied, "Prístupy — kto vidí matriku."]


async def test_an_answer_the_build_moved_past_is_not_used(db_session, poradca, dispatched):
    """Poradca answered cards that are no longer the ones on the screen — the Staviteľ put new ones meanwhile, or the
    build went on: the answer belongs to neither."""
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    _objection(db_session, version, objection="")  # new cards, a new subject of the same kind

    await agreement.settle_in(db_session, _answered(db_session, record, CARDS_ANSWER))

    done = db_session.get(Agreement, record.id)
    assert (done.outcome, done.reason) == (rows.MANAZER, agreement.MOVED_ON)
    assert _messages(db_session, version, author="poradca") == [] and dispatched == []

    later = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    _state(db_session, version).status = "agent_working"
    db_session.flush()
    await agreement.settle_in(db_session, _answered(db_session, later, CARDS_ANSWER))
    assert db_session.get(Agreement, later.id).reason == agreement.MOVED_ON


async def test_an_unfinished_answer_leaves_the_cards_to_the_manazer(db_session, poradca, dispatched):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(db_session, _answered(db_session, record, "", status=FAILED))

    assert db_session.get(Agreement, record.id).outcome == rows.FAILED
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == agreement.NO_ANSWER
    assert _state(db_session, version).block_reason == "decision_needed" and dispatched == []


async def test_a_decision_by_the_agreement_cannot_be_claimed_by_a_person(db_session):
    version = _seed_consultation(db_session)

    with pytest.raises(OrchestratorError, match="dohodou zapisuje len NEX Studio Visual"):
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="decide",
            payload={"decision_key": "d1", "option_id": "a", "via": agreement.VIA},
            acting_user=_owner(db_session, version),
        )


def _question(db, version, text: str) -> None:
    state = _state(db, version)
    state.current_stage, state.block_reason = "programovanie", "agent_question"
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="programovanie",
        author="ai_agent",
        recipient="manazer",
        kind="question",
        content=text,
    )
    db.flush()


async def test_poradca_answers_the_programmers_question_and_the_staviter_weighs_it(db_session, poradca, dispatched):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Má sa dobropis exportovať so zápornou sumou?")
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert record.kind == rows.KIND_QUESTION and "Otázka Staviteľa:\nMá sa dobropis" in poradca[0][1]
    await agreement.settle_in(db_session, _answered(db_session, record, "Áno — Špecifikácia §4.2."))

    answer = _messages(db_session, version, author="poradca", kind="answer")[-1]
    assert "Áno — Špecifikácia §4.2." in answer.content and answer.content.endswith(agreement.QUESTION_ANSWER_TAIL)
    assert db_session.get(Agreement, record.id).outcome == rows.AGREED
    assert "Áno — Špecifikácia §4.2." in dispatched[0]


async def test_a_question_only_the_manazer_decides_waits_for_him(db_session, poradca, dispatched):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Môžem zmazať staré faktúry zákazníka?")
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(
        db_session, _answered(db_session, record, "<manazer>mazanie — staré faktúry zákazníka.</manazer>")
    )

    assert db_session.get(Agreement, record.id).reason == agreement.MANAZER_ONLY.format(
        why="Mazanie údajov — staré faktúry zákazníka."
    )
    assert _messages(db_session, version, author="poradca", kind="answer") == [] and dispatched == []


def test_a_question_asked_again_with_namietka_is_the_next_round(db_session, poradca):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Má sa dobropis exportovať?")
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).outcome = rows.AGREED
    _question(db_session, version, "NÁMIETKA: Špecifikácia §4.2 hovorí o faktúrach, nie o dobropisoch.")

    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).round == 2


def _spec_closed(db, version) -> None:
    state = _state(db, version)
    state.current_stage, state.status, state.block_reason = "priprava", "awaiting_manazer", None
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="priprava",
        author="ai_agent",
        recipient="manazer",
        kind="gate_report",
        content="Špecifikácia je hotová.",
    )
    db.flush()


async def test_poradca_agrees_on_the_specification_it_is_approved_and_the_manazer_hears_it(
    db_session, poradca, dispatched
):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _spec_closed(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert record.kind == rows.KIND_SPEC and "Staviteľ uzavrel Prípravu a Špecifikácia čaká" in poradca[0][1]
    await agreement.settle_in(db_session, _answered(db_session, record, "Pokrýva zadanie.\n<dohoda>súhlas</dohoda>"))

    approval = _messages(db_session, version, kind="approval")[-1]
    assert approval.author == "poradca" and approval.payload.get("approve_spec") is True
    assert _state(db_session, version).current_stage == "navrh"
    notice = _messages(db_session, version, author="system", recipient="manazer")[-1].content
    assert notice == agreement.APPROVED_NOTICE.format(what="Špecifikácia", round=1, rounds=5)
    assert "Späť do Prípravy" in notice


async def test_poradca_returns_the_specification_with_what_to_fix_and_the_next_close_is_round_two(
    db_session, poradca, dispatched
):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _spec_closed(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(
        db_session, _answered(db_session, record, "1. Chýba export dobropisov.\n<dohoda>nesúhlas</dohoda>")
    )

    returned = _messages(db_session, version, author="poradca", kind="return")[-1]
    assert (
        "1. Chýba export dobropisov." in returned.content
        and "s čím nesúhlasíš, napíš v odpovedi prečo" in returned.content
    )
    assert db_session.get(Agreement, record.id).outcome == rows.RETURNED
    assert _state(db_session, version).current_stage == "priprava"

    _spec_closed(db_session, version)
    second = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    assert second.round == 2 and "Čo Staviteľ odpovedal na tvoje body z predošlého kola" in poradca[1][1]


# ── Príprava, the screen, the switch, the charters ───────────────────────────────────────────────────────────────


@pytest.fixture
def priprava(db_session, monkeypatch, tmp_path):
    from tests.test_orchestrator_v2_priprava_dial import _make_version, _seed_state

    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    version, project = _make_version(db_session)
    _seed_state(db_session, version.id, stage="priprava", actor="ai_agent")
    prompts: list[str] = []
    cards = {
        "id": "q1",
        "decisions": [
            {
                "key": "k1",
                "question": "Jazyk?",
                "origin": "objav",
                "options": [
                    {"id": "sk", "label": "Slovenčina", "recommended": True},
                    {"id": "hu", "label": "Maďarčina"},
                ],
            }
        ],
    }

    async def _fake(db, *, version_id, role, stage, prompt, **_kw):
        prompts.append(prompt)
        orchestrator._record_message(
            db,
            version_id=version_id,
            stage=stage,
            author="ai_agent",
            recipient="manazer",
            kind="consultation",
            content="otázky",
            payload={"consultation": cards},
        )
        return PipelineStatusBlock.model_validate(
            {"stage": stage, "kind": "consultation", "summary": "otázky", "awaiting": "manazer", "consultation": cards}
        )

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _fake)
    return db_session, version, project, prompts


async def _round(db, version):
    state = db.query(PipelineState).filter_by(version_id=version.id).one()
    state.status = "agent_working"
    db.flush()
    return await orchestrator.run_dispatch(db, version.id)


async def test_with_the_agreement_the_questions_of_priprava_come_at_once_as_cards(priprava):
    db, version, project, prompts = priprava
    db.get(User, project.created_by).agreement = True

    state = await _round(db, version)

    assert orchestrator.QUESTIONS_AT_ONCE in prompts[-1] and "rozhodne Poradca v dohode s tebou" in prompts[-1]
    assert (state.status, state.block_reason) == ("blocked", "decision_needed")


async def test_without_the_agreement_priprava_asks_as_before(priprava):
    db, version, _project, prompts = priprava

    await _round(db, version)

    assert "OTÁZKY NARAZ" not in prompts[-1]


def _client(db, user, router, prefix) -> TestClient:
    from backend.core.security import get_current_user
    from backend.db.session import get_db

    app = FastAPI()
    app.include_router(router, prefix=prefix)

    def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _user(db, role: str) -> User:
    user = User(username=f"u_{uuid.uuid4().hex[:8]}", email=f"{uuid.uuid4().hex[:8]}@e.x", password_hash="x", role=role)
    db.add(user)
    db.flush()
    return user


def test_the_admin_switches_the_agreement_per_account_and_it_starts_off(db_session):
    from backend.api.routes.users import router

    admin, learner = _user(db_session, "ri"), _user(db_session, "shu")
    client = _client(db_session, admin, router, "/api/v1/users")

    listed = {a["username"]: a["on"] for a in client.get("/api/v1/users/agreement").json()}
    switched = client.put(f"/api/v1/users/{learner.id}/agreement", json={"on": True})

    assert listed[learner.username] is False and switched.json()["on"] is True
    db_session.refresh(learner)
    assert learner.agreement is True


def test_a_learner_cannot_switch_it(db_session):
    from backend.api.routes.users import router

    learner = _user(db_session, "shu")

    answer = _client(db_session, learner, router, "/api/v1/users").put(
        f"/api/v1/users/{learner.id}/agreement", json={"on": True}
    )

    assert answer.status_code == 403


def test_riadiace_centrum_reads_where_the_round_stands(db_session, poradca):
    from backend.api.routes.pipeline import router

    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    client = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline")
    assert client.get(f"/api/v1/pipeline/{version.id}/agreement").json() is None

    agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    shown = client.get(f"/api/v1/pipeline/{version.id}/agreement").json()

    assert (shown["kind"], shown["round"], shown["rounds"], shown["outcome"]) == ("cards", 1, 5, "asking")


def test_both_charters_know_the_agreement_and_none_the_summary():
    builder = (TEMPLATES / "ai-agent-charter.md").read_text(encoding="utf-8")
    advisor = (TEMPLATES / "poradca-charter.md").read_text(encoding="utf-8")

    assert "Dohoda s Poradcom (DEV-540, DEV-548)" in builder and "`objection`" in builder and "„NÁMIETKA:“" in builder
    assert (
        "Dohoda so Staviteľom (DEV-540)" in advisor and "`manažér:`" in advisor and "<dohoda>súhlas</dohoda>" in advisor
    )
    assert "súhrn" not in advisor.split("Dohoda so Staviteľom (DEV-540)")[1].split("**Keď agent čaká")[0]
