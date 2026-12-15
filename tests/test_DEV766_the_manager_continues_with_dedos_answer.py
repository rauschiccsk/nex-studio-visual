"""DEV-766 — once Dedo has answered, the Manažér lets the agent go on with one click.

15.12.2026 the Projektant asked Dedo five facts about a new project; Dedo answered, the answer stood in the conversation
with „Projektant odpoveď dostane na začiatku svojho ďalšieho ťahu — nič nekopíruj.“ — and only the empty field below
it. The next turn starts only with a message of the Manažér, and nothing said so. The Director: „…tvoj odpoveď tam je
ale nemám žiadne tlačidlo ako pokračovať.“ — „Súhlasím, založ tiket a oprav kokpit“.

Pinned here: the conversation says whether the agent already has Dedo's answer, and the cockpit starts the agent's turn
on „Pokračovať s odpoveďou Deda“ — only while an answer waits for it, by the same rule the button is shown.
"""

from __future__ import annotations

import uuid

from backend.db.models.poradca import PoradcaMessage
from backend.services import dedo_questions
from tests.test_poradca_api import _client, _fake_run, _project, _user  # noqa: F401

QUESTION = "Na akej adrese beží Plane?"
ANSWER = "Plane beží na https://plane.icc.sk (MAGER)."
MEASURED = "$ curl -s -o /dev/null -w '%{http_code}' https://plane.icc.sk/ → 200"


def _conversation(db, owner):
    project = _project(db, owner)
    client = _client(db, owner)
    cid = client.post(f"/api/v1/poradca/projects/{project.slug}/conversations", json={"question": "x"}).json()["id"]
    return client, uuid.UUID(cid)


def _continue(client, cid):
    return client.post(f"/api/v1/poradca/conversations/{cid}/continue-with-dedo")


def test_the_manazer_continues_with_dedos_answer_in_one_click(db_session, _fake_run):  # noqa: F811
    owner = _user(db_session)
    client, cid = _conversation(db_session, owner)
    question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    dedo_questions.answer(db_session, question.id, ANSWER, MEASURED)
    db_session.commit()

    r = _continue(client, cid)

    assert r.status_code == 200, r.text
    assert _fake_run[-1] == dedo_questions.CONTINUE_WITH_ANSWERS
    humans = [m["content"] for m in r.json()["messages"] if m["author"] == "human"]
    assert humans[-1] == dedo_questions.CONTINUE_WITH_ANSWERS, "the conversation shows what the Manažér did"


def test_with_no_answer_waiting_there_is_nothing_to_continue(db_session, _fake_run):  # noqa: F811
    owner = _user(db_session)
    client, cid = _conversation(db_session, owner)
    asked = len(_fake_run)

    no_question = _continue(client, cid)
    question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    db_session.commit()
    unanswered = _continue(client, cid)
    dedo_questions.answer(db_session, question.id, ANSWER, MEASURED)
    dedo_questions.mark_delivered(db_session, [question.id])
    db_session.commit()
    delivered = _continue(client, cid)

    assert [r.status_code for r in (no_question, unanswered, delivered)] == [409, 409, 409]
    assert {r.json()["detail"] for r in (no_question, unanswered, delivered)} == {dedo_questions.NOTHING_TO_CONTINUE}
    assert len(_fake_run) == asked, "no turn started"


def test_while_the_agent_works_it_is_busy_like_any_question(db_session, _fake_run):  # noqa: F811
    owner = _user(db_session)
    client, cid = _conversation(db_session, owner)
    question = dedo_questions.ask(db_session, cid, "poradca", QUESTION)
    dedo_questions.answer(db_session, question.id, ANSWER, MEASURED)
    db_session.add(PoradcaMessage(conversation_id=cid, author="poradca", content="", status="running"))
    db_session.commit()

    assert _continue(client, cid).status_code == 409


def test_only_who_may_read_the_conversation_continues_it(db_session, _fake_run):  # noqa: F811
    owner = _user(db_session)
    _client_of_owner, cid = _conversation(db_session, owner)
    question = dedo_questions.ask(db_session, cid, "poradca", QUESTION)
    dedo_questions.answer(db_session, question.id, ANSWER, MEASURED)
    db_session.commit()
    asked = len(_fake_run)

    assert _continue(_client(db_session, _user(db_session)), cid).status_code == 404
    assert len(_fake_run) == asked


def test_the_card_knows_whether_the_agent_has_the_answer(db_session, _fake_run):  # noqa: F811
    owner = _user(db_session)
    client, cid = _conversation(db_session, owner)
    question = dedo_questions.ask(db_session, cid, "projektant", QUESTION)
    dedo_questions.answer(db_session, question.id, ANSWER, MEASURED)
    db_session.commit()

    def card():
        detail = client.get(f"/api/v1/poradca/conversations/{cid}").json()
        return next(m["dedo_question"] for m in detail["messages"] if m["author"] == "dedo")

    assert card()["delivered_at"] is None
    dedo_questions.mark_delivered(db_session, [question.id])
    db_session.commit()
    assert card()["delivered_at"] is not None
