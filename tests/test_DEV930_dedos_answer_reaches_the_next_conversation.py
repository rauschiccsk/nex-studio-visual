"""DEV-930 — Dedo's answer reaches the agent also in the Manažér's next conversation about the same project.

25.12.2026 Shopping Assistant: Poradca asked Dedo about the networks of a deployment in a conversation started at 0:19;
Dedo answered at 0:33. That conversation had no further turn, so the answer never reached the agent. At 1:11 the Manažér
opened a new conversation about the project, and at 4:53 Poradca asked Dedo again whether the answer had come. The
answers were looked for only in the conversation where the question was asked.

Pinned here: an answer the agent has not had yet goes into the next turn of the same agent in any conversation of the
same Manažér about the same project — once; never into another project's or another Manažér's conversation; and the
new conversation shows that the agent goes on with Dedo's answer.
"""

from __future__ import annotations

import uuid

from backend.db.models.poradca import PoradcaConversation
from backend.services import dedo_questions
from tests.test_poradca_api import _project, _user

QUESTION = "Na ktorej sieti beží Traefik pri nasadení?"
ANSWER = "Traefik je na sieti nex-proxy-net."
MEASURED = "$ docker network ls → nex-proxy-net"


def _conversation(db, project, author, title="Rozhovor") -> PoradcaConversation:
    conversation = PoradcaConversation(
        project_id=project.id, author_id=author.id, title=title, claude_session_id=uuid.uuid4()
    )
    db.add(conversation)
    db.flush()
    return conversation


def _answered(db, conversation) -> uuid.UUID:
    question = dedo_questions.ask(db, conversation.id, "poradca", QUESTION)
    dedo_questions.answer(db, question.id, ANSWER, MEASURED)
    return question.id


def test_the_answer_from_the_old_conversation_opens_the_next_turn_in_the_new_one_once(db_session) -> None:
    manazer = _user(db_session)
    project = _project(db_session, manazer)
    old = _conversation(db_session, project, manazer, "Siete pri nasadení")
    asked = _answered(db_session, old)
    new = _conversation(db_session, project, manazer, "Nový rozhovor")

    text, ids = dedo_questions.pending(db_session, new.id)

    assert ids == [asked]
    assert text is not None and QUESTION in text and ANSWER in text
    assert dedo_questions.waits_for_agent(db_session, new.id)
    dedo_questions.mark_delivered(db_session, ids)
    assert dedo_questions.pending(db_session, new.id) == (None, [])
    assert dedo_questions.pending(db_session, old.id) == (None, []), "delivered once — not again in the old one"


def test_another_project_or_another_manazer_never_gets_it(db_session) -> None:
    manazer = _user(db_session)
    project = _project(db_session, manazer)
    _answered(db_session, _conversation(db_session, project, manazer))
    other_project = _conversation(db_session, _project(db_session, manazer), manazer)
    other_manazer = _conversation(db_session, project, _user(db_session))

    assert dedo_questions.pending(db_session, other_project.id) == (None, [])
    assert dedo_questions.pending(db_session, other_manazer.id) == (None, [])


def test_the_new_conversation_says_the_agent_goes_on_with_the_answer_from_the_old_one(db_session) -> None:
    manazer = _user(db_session)
    project = _project(db_session, manazer)
    old = _conversation(db_session, project, manazer, "Siete pri nasadení")
    asked = _answered(db_session, old)
    new = _conversation(db_session, project, manazer, "Nový rozhovor")

    assert dedo_questions.carried_from(db_session, new.id, [asked]) == ["Siete pri nasadení"]
    assert dedo_questions.carried_from(db_session, old.id, [asked]) == [], "in its own conversation the card says it"
