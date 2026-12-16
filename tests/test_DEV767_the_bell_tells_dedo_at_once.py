"""DEV-767 — the bell: Dedo hears an agent's question the moment the agent asks it.

15.12.2026 Dedo proposed a watcher that would look for agents' questions every few minutes; the Director: „Toto sa mi
nepáči, budú dni, keď vôbec nebude žiadná taká otázka, a práca strážcu bude úplbe zbytočná.“ On the bell instead (one
waiting connection, the cockpit rings it when a question comes): „Súhlasím, založ tikety a urob zvonček“ (16.12.2026).

Pinned here: Dedo's door holds one waiting connection; the cockpit sends every question Dedo has not seen yet — at
once when he connects, and the moment an agent asks while he listens — never one he has already seen; the question
remembers when Dedo got it, and the Manažér's card knows that, and whether Dedo listens at all.
"""

from __future__ import annotations

import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.config.settings import settings
from backend.db.models.dedo_question import DedoQuestion
from backend.services import dedo_bell, dedo_questions
from backend.services.poradca import runner
from backend.services.poradca.tools import dedo_question_tool
from tests.test_poradca_api import _client, _fake_run, _project, _user  # noqa: F401
from tests.test_poradca_runner import world  # noqa: F401

_TOKEN = "d" * 64
BELL = "/api/v1/dedo/questions/bell"
QUESTION = "Na akej adrese beží Plane?"
LATER = "Má NEX Inbox vlastného bota Telegramu?"


@pytest.fixture()
def dedo_token(monkeypatch) -> str:
    monkeypatch.setattr(settings, "dedo_api_token", _TOKEN)
    return _TOKEN


@pytest.fixture()
def published(monkeypatch) -> list[tuple]:
    """What the Manažér's screens are told — the conversation and the event."""
    seen: list[tuple] = []
    monkeypatch.setattr(runner.hub, "publish", lambda conversation_id, event: seen.append((conversation_id, event)))
    return seen


def _conversation(db):
    owner = _user(db)
    project = _project(db, owner)
    manazer = _client(db, owner)
    cid = manazer.post(f"/api/v1/poradca/projects/{project.slug}/conversations", json={"question": "x"}).json()["id"]
    return manazer, uuid.UUID(cid), project


def _listen(client):
    return client.websocket_connect(BELL, headers={"X-Dedo-Token": _TOKEN})


def _frames_until_listening(ws) -> list[dict]:
    """The bell first brings what Dedo has not seen yet, then says it listens."""
    frames = []
    while True:
        frame = ws.receive_json()
        if frame == {"type": "listening"}:
            return frames
        frames.append(frame)


def _ids(frame: dict) -> list[str]:
    assert frame["type"] == "questions"
    return [q["id"] for q in frame["questions"]]


def _card(manazer, cid) -> dict:
    detail = manazer.get(f"/api/v1/poradca/conversations/{cid}").json()
    return next(m for m in detail["messages"] if m["author"] == "dedo")["dedo_question"]


# ── the bell rings ────────────────────────────────────────────────────────────────────────────────────────────────


def test_dedo_hears_a_question_the_moment_it_is_asked(client, db_session, dedo_token, published):
    _manazer, cid, project = _conversation(db_session)
    with _listen(client) as ws:
        assert _frames_until_listening(ws) == []

        question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
        db_session.flush()
        dedo_bell.bell.ring()

        frame = ws.receive_json()
        assert frame == {
            "type": "questions",
            "questions": [
                {
                    "id": str(question.id),
                    "asked_by": "projektant",
                    "where": f"{project.name} ({project.slug})",
                    "question": QUESTION,
                }
            ],
        }
        ws.send_json({"type": "seen", "ids": [str(question.id)]})
        assert ws.receive_json() == {"type": "noted", "ids": [str(question.id)]}

    db_session.refresh(question)
    assert question.seen_by_dedo_at is not None
    assert (cid, {"type": "dedo_seen", "message_id": str(question.message_id)}) in published


def test_a_question_asked_while_dedo_was_away_comes_when_he_connects(client, db_session, dedo_token, published):
    _manazer, cid, _project = _conversation(db_session)
    question = dedo_questions.ask(db_session, cid, "poradca", QUESTION)
    db_session.flush()

    with _listen(client) as ws:
        frames = _frames_until_listening(ws)

    assert [_ids(f) for f in frames] == [[str(question.id)]]


def test_a_question_dedo_has_seen_is_never_rung_again(client, db_session, dedo_token, published):
    _manazer, cid, _project = _conversation(db_session)
    first = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    db_session.flush()
    with _listen(client) as ws:
        assert [_ids(f) for f in _frames_until_listening(ws)] == [[str(first.id)]]
        ws.send_json({"type": "seen", "ids": [str(first.id)]})
        ws.receive_json()

    with _listen(client) as ws:
        assert _frames_until_listening(ws) == []
        later = dedo_questions.ask(db_session, cid, "projektant", LATER)
        db_session.flush()
        dedo_bell.bell.ring()
        assert _ids(ws.receive_json()) == [str(later.id)]


def test_a_question_the_bell_brought_but_dedo_did_not_confirm_comes_again(client, db_session, dedo_token, published):
    """The bell's program ended before it said „seen“ — the next connection brings the question again."""
    _manazer, cid, _project = _conversation(db_session)
    question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    db_session.flush()
    with _listen(client) as ws:
        _frames_until_listening(ws)

    with _listen(client) as ws:
        assert [_ids(f) for f in _frames_until_listening(ws)] == [[str(question.id)]]
    db_session.refresh(question)
    assert question.seen_by_dedo_at is None


def test_reading_the_queue_counts_as_seen(client, db_session, dedo_token, published):
    _manazer, cid, _project = _conversation(db_session)
    question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    db_session.flush()

    queue = client.get("/api/v1/dedo/questions", headers={"X-Dedo-Token": _TOKEN}).json()

    assert [q["id"] for q in queue] == [str(question.id)]
    db_session.refresh(question)
    assert question.seen_by_dedo_at is not None
    assert (cid, {"type": "dedo_seen", "message_id": str(question.message_id)}) in published
    with _listen(client) as ws:
        assert _frames_until_listening(ws) == []


@pytest.mark.parametrize("headers", [{}, {"X-Dedo-Token": "w" * 64}])
def test_without_dedos_identity_the_bell_does_not_open(client, db_session, dedo_token, headers):
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect(BELL, headers=headers) as ws:
            ws.receive_json()
    assert refused.value.code == 4401
    assert not dedo_bell.bell.listening


# ── the agent's question rings it ─────────────────────────────────────────────────────────────────────────────────


async def test_the_agents_question_rings_the_bell(world, monkeypatch):  # noqa: F811
    db, conversation = world["db"], world["conversation"]
    rung: list[int] = []
    monkeypatch.setattr(
        dedo_bell.bell,
        "ring",
        lambda: rung.append(db.query(DedoQuestion).filter_by(conversation_id=conversation.id).count()),
    )

    await dedo_question_tool(conversation.id, "poradca").handler({"otazka": QUESTION})

    assert rung == [1]  # once, and with the question already stored


# ── the Manažér's card ────────────────────────────────────────────────────────────────────────────────────────────


def test_the_card_knows_whether_dedo_has_the_question_and_whether_he_listens(client, db_session, dedo_token, published):
    manazer, cid, _project = _conversation(db_session)
    question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    db_session.flush()

    away = _card(manazer, cid)
    assert (away["seen_by_dedo_at"], away["dedo_listening"]) == (None, False)

    with _listen(client) as ws:
        _frames_until_listening(ws)
        listening = _card(manazer, cid)
        ws.send_json({"type": "seen", "ids": [str(question.id)]})
        ws.receive_json()
        seen = _card(manazer, cid)

    assert (listening["seen_by_dedo_at"], listening["dedo_listening"]) == (None, True)
    assert seen["seen_by_dedo_at"] is not None and seen["dedo_listening"] is True
    assert _card(manazer, cid)["dedo_listening"] is False
