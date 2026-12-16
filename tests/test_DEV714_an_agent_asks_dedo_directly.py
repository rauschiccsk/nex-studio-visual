"""DEV-714 — an agent of the cockpit asks Dedo directly; the answer comes back into the same conversation.

10.12.2026 the Director, after he had copied the Projektant's questions about Plane and Jitsi to Dedo and Dedo's answers
back: „…ako projektant by mohol opýtať niečo do teba priamo a nie takýmto spôsobom.“ — the batch: „Súhlasím“.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from backend.config.settings import settings
from backend.db.models.dedo_question import DedoQuestion
from backend.db.models.poradca import PoradcaMessage
from backend.db.models.projects import Project
from backend.services import dedo_questions
from backend.services.poradca import runner
from backend.services.poradca.idea_tools import build_idea_tools
from backend.services.poradca.mcp_server import ToolError
from backend.services.poradca.tools import build_tools, dedo_question_tool
from tests.test_poradca_runner import _capture_calls, _finish, world  # noqa: F401

_TOKEN = "d" * 64
QUESTION = "Na akej adrese beží Plane a ako sa k nemu dostane aplikácia z kontajnera?"
ANSWER = "Plane beží na https://plane.icc.sk (MAGER); aplikácia ho volá cez Tailscale."
MEASURED = "$ curl -s -o /dev/null -w '%{http_code}' https://plane.icc.sk/ → 200"


@pytest.fixture()
def dedo_token(monkeypatch) -> str:
    monkeypatch.setattr(settings, "dedo_api_token", _TOKEN)
    return _TOKEN


def _headers() -> dict:
    return {"X-Dedo-Token": _TOKEN}


def _dedo_messages(db, conversation_id) -> list[str]:
    rows = (
        db.query(PoradcaMessage).filter_by(conversation_id=conversation_id, author="dedo").order_by(PoradcaMessage.seq)
    )
    return [m.content for m in rows]


# ── the agent asks; the Manažér sees it ───────────────────────────────────────────────────────────────────────────


async def test_the_agents_question_stands_in_its_conversation_for_the_manazer(world):  # noqa: F811
    db, conversation = world["db"], world["conversation"]
    tool = dedo_question_tool(conversation.id, "projektant")

    said = await tool.handler({"otazka": f"  {QUESTION}  "})

    assert "Dedo odpovie s meraním" in said and "na začiatku ďalšieho ťahu" in said
    assert _dedo_messages(db, conversation.id) == [f"Otázka pre Deda:\n{QUESTION}\n\nČaká na odpoveď."]
    row = db.query(DedoQuestion).filter_by(conversation_id=conversation.id).one()
    assert (row.asked_by, row.question, row.answered_at) == ("projektant", QUESTION, None)


async def test_an_empty_question_is_refused_with_a_sentence(world):  # noqa: F811
    tool = dedo_question_tool(world["conversation"].id, "poradca")

    with pytest.raises(ToolError, match="Otázka pre Deda je prázdna."):
        await tool.handler({"otazka": "   "})

    assert _dedo_messages(world["db"], world["conversation"].id) == []


def test_poradca_and_the_projektant_have_the_tool_only_inside_a_conversation():
    user, conversation = uuid.uuid4(), uuid.uuid4()

    def names(tools):
        return {t.name for t in tools}

    assert "otazka_pre_deda" in names(
        build_tools(project_id=uuid.uuid4(), version_id=None, user_id=user, conversation_id=conversation)
    )
    assert "otazka_pre_deda" in names(build_idea_tools(user_id=user, conversation_id=conversation))
    assert "otazka_pre_deda" not in names(build_tools(project_id=uuid.uuid4(), version_id=None, user_id=user))


# ── Dedo reads and answers through his door ───────────────────────────────────────────────────────────────────────


def test_dedo_lists_the_waiting_questions_and_his_answer_shows_in_the_conversation(
    client,
    world,  # noqa: F811
    dedo_token,
):
    db, conversation = world["db"], world["conversation"]
    question = dedo_questions.ask(db, conversation.id, "poradca", QUESTION)
    db.flush()
    events = runner.hub.subscribe(conversation.id)

    waiting = client.get("/api/v1/dedo/questions", headers=_headers()).json()
    mine = [q for q in waiting if q["id"] == str(question.id)]
    project = db.get(Project, conversation.project_id)
    assert [(q["asked_by"], q["question"], q["where"]) for q in mine] == [
        ("poradca", QUESTION, f"{project.name} ({project.slug})")
    ]

    answered = client.post(
        f"/api/v1/dedo/questions/{question.id}/answer",
        json={"answer": ANSWER, "measured": MEASURED},
        headers=_headers(),
    )

    assert answered.status_code == 200, answered.text
    assert (answered.json()["answer"], answered.json()["measured"]) == (ANSWER, MEASURED)
    db.expire_all()
    assert _dedo_messages(db, conversation.id) == [
        f"Otázka pre Deda:\n{QUESTION}\n\nOdpoveď Deda:\n{ANSWER}\n\nOverené: {MEASURED}"
    ]
    # DEV-767: reading the queue is Dedo getting the question — the screen hears that first, then the answer.
    assert events.get_nowait() == {"type": "dedo_seen", "message_id": str(question.message_id)}
    assert events.get_nowait() == {"type": "dedo_answered", "message_id": str(question.message_id)}
    runner.hub.unsubscribe(conversation.id, events)
    still = client.get("/api/v1/dedo/questions", headers=_headers()).json()
    assert str(question.id) not in {q["id"] for q in still}


def test_a_question_is_answered_once(client, world, dedo_token):  # noqa: F811
    db = world["db"]
    question = dedo_questions.ask(db, world["conversation"].id, "poradca", QUESTION)
    dedo_questions.answer(db, question.id, ANSWER, MEASURED)
    db.flush()

    again = client.post(
        f"/api/v1/dedo/questions/{question.id}/answer",
        json={"answer": "Iná odpoveď.", "measured": MEASURED},
        headers=_headers(),
    )

    assert (again.status_code, again.json()["detail"]) == (409, dedo_questions.ALREADY)


def test_an_unknown_question_is_404_and_an_answer_without_its_measurement_is_refused(client, dedo_token):
    unknown = client.post(
        f"/api/v1/dedo/questions/{uuid.uuid4()}/answer",
        json={"answer": ANSWER, "measured": MEASURED},
        headers=_headers(),
    )
    bare = client.post(
        f"/api/v1/dedo/questions/{uuid.uuid4()}/answer", json={"answer": ANSWER, "measured": ""}, headers=_headers()
    )

    assert (unknown.status_code, bare.status_code) == (404, 422)


def test_an_answer_carrying_a_secret_never_reaches_the_agent(world):  # noqa: F811
    db = world["db"]
    question = dedo_questions.ask(db, world["conversation"].id, "projektant", QUESTION)

    with pytest.raises(ValueError, match="nesie tajomstvo"):
        dedo_questions.answer(db, question.id, "Kľúč: sk-ant-api03-" + "A" * 90, MEASURED)
    with pytest.raises(ValueError, match="nesie tajomstvo"):
        dedo_questions.answer(db, question.id, ANSWER, "$ cat .env\nPLANE_API_KEY=plane_api_" + "b" * 32)

    assert question.answer is None and question.answered_at is None
    assert _dedo_messages(db, world["conversation"].id) == [f"Otázka pre Deda:\n{QUESTION}\n\nČaká na odpoveď."]


def test_a_deleted_conversations_question_waits_on_nobody(client, world, dedo_token):  # noqa: F811
    db, conversation = world["db"], world["conversation"]
    question = dedo_questions.ask(db, conversation.id, "poradca", QUESTION)
    conversation.deleted_at = datetime.now(timezone.utc)
    db.flush()

    waiting = client.get("/api/v1/dedo/questions", headers=_headers()).json()
    late = client.post(
        f"/api/v1/dedo/questions/{question.id}/answer",
        json={"answer": ANSWER, "measured": MEASURED},
        headers=_headers(),
    )

    assert str(question.id) not in {q["id"] for q in waiting}
    assert (late.status_code, late.json()["detail"]) == (409, dedo_questions.GONE)


def test_without_dedos_identity_the_questions_are_closed(client, dedo_token):
    wrong = {"X-Dedo-Token": "x" * 64}

    assert client.get("/api/v1/dedo/questions").status_code == 401
    assert client.get("/api/v1/dedo/questions", headers=wrong).status_code == 401


# ── the answer reaches the agent at its next turn ─────────────────────────────────────────────────────────────────


async def _turn(scene, text: str) -> PoradcaMessage:
    _, answer = runner.ask(scene["db"], scene["conversation"], text, scene["user"])
    await _finish(answer.id)
    scene["db"].expire_all()
    return scene["db"].get(PoradcaMessage, answer.id)


async def test_the_answer_opens_the_agents_next_turn_once(world, monkeypatch):  # noqa: F811
    db = world["db"]
    calls = _capture_calls(monkeypatch)

    async def _stream(argv, entry, message_id, project_dir):
        return "Rozumiem.", None

    monkeypatch.setattr(runner, "_stream", _stream)
    question = dedo_questions.ask(db, world["conversation"].id, "poradca", QUESTION)
    dedo_questions.answer(db, question.id, ANSWER, MEASURED)
    db.flush()

    first = await _turn(world, "Pokračuj.")
    second = await _turn(world, "A ďalej?")

    assert (first.status, second.status) == ("done", "done")
    assert (
        f"[Dedo odpovedal na tvoje otázky]\n\nOtázka: {QUESTION}\nOdpoveď: {ANSWER}\nOverené: {MEASURED}\n\n"
        "[Kontext z NEX Studio Visual]"
    ) in calls[0].prompt
    assert "Dedo odpovedal" not in calls[1].prompt
    assert db.get(DedoQuestion, question.id).delivered_at is not None


async def test_a_failed_turn_leaves_the_answer_for_the_next_one(world, monkeypatch):  # noqa: F811
    db = world["db"]
    calls = _capture_calls(monkeypatch)
    outcomes = ["fail", "ok"]

    async def _stream(argv, entry, message_id, project_dir):
        if outcomes.pop(0) == "fail":
            raise RuntimeError("the sandbox fell over")
        return "Rozumiem.", None

    monkeypatch.setattr(runner, "_stream", _stream)
    question = dedo_questions.ask(db, world["conversation"].id, "projektant", QUESTION)
    dedo_questions.answer(db, question.id, ANSWER, MEASURED)
    db.flush()

    failed = await _turn(world, "Pokračuj.")
    assert failed.status == "failed"
    assert db.get(DedoQuestion, question.id).delivered_at is None

    await _turn(world, "Skús znovu.")

    assert ["[Dedo odpovedal na tvoje otázky]" in c.prompt for c in calls] == [True, True]
    assert db.get(DedoQuestion, question.id).delivered_at is not None
