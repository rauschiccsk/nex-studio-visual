"""DEV-714 — an agent of the cockpit asks Dedo directly; the answer comes back into the same conversation.

10.12.2026 the Director, after he had copied the Projektant's questions about Plane and Jitsi to Dedo and Dedo's answers
back: „…ako projektant by mohol opýtať niečo do teba priamo a nie takýmto spôsobom.“ — the batch: „Súhlasím“.

* **Asked by a tool.** Poradca and the Projektant have ``otazka_pre_deda``: facts about the servers, addresses,
  versions of services, accounts and keys the Dedos keep — never a decision (that is the Manažér's). The question
  stands in the conversation as a message of the author ``dedo`` with „čaká na odpoveď“; the Manažér sees it.
* **Answered through Dedo's door** (``/dedo/questions``): the answer carries its measurement and never a secret — the
  secret filter would change it, so the door refuses it. The message then shows the question and the answer.
* **Delivered at the next turn.** The conversation is a resumed Claude session; the answer goes to the agent at the
  start of its next turn and is marked delivered only when that turn finished — a failed turn delivers it again.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.dedo_question import DedoQuestion
from backend.db.models.poradca import AUTHOR_DEDO, DONE, PoradcaConversation, PoradcaMessage
from backend.db.models.projects import Project
from backend.services.poradca.secrets_filter import SecretFilter

ASKERS = ("poradca", "projektant")
QUESTION_MAX = 4000
EMPTY_QUESTION = "Otázka pre Deda je prázdna."
LONG_QUESTION = f"Otázka pre Deda má najviac {QUESTION_MAX} znakov."
EMPTY_ANSWER = "Odpoveď je prázdna."
NO_MEASUREMENT = "Odpoveď Deda nesie meranie — príkaz a jeho výstup, ktorým ju overil."
ALREADY = "Na túto otázku už Dedo odpovedal."
GONE = "Rozhovor s touto otázkou Manažér vymazal — odpoveď by nemal kto čítať."
CARRIES_SECRET = "Odpoveď nesie tajomstvo (heslo, kľúč či token) — tajomstvá Dedo agentovi nedáva; prepíš ju bez neho."
#: DEV-766 — what the Manažér's „Pokračovať s odpoveďou Deda“ says in the conversation and to the agent.
CONTINUE_WITH_ANSWERS = "Pokračuj s odpoveďou Deda."
NOTHING_TO_CONTINUE = "Na odpoveď Deda tu nič nečaká — Dedo ešte neodpovedal, alebo ju agent už dostal."


def _text(question: DedoQuestion) -> str:
    """What the conversation shows: the question, and the answer once there is one."""
    head = f"Otázka pre Deda:\n{question.question}"
    if question.answer is None:
        return f"{head}\n\nČaká na odpoveď."
    return f"{head}\n\nOdpoveď Deda:\n{question.answer}\n\nOverené: {question.measured}"


def ask(db: Session, conversation_id: UUID, asked_by: str, question: str) -> DedoQuestion:
    """Record the agent's question and show it in its conversation — raises :class:`ValueError` with the reason."""
    text = (question or "").strip()
    if not text:
        raise ValueError(EMPTY_QUESTION)
    if len(text) > QUESTION_MAX:
        raise ValueError(LONG_QUESTION)
    if asked_by not in ASKERS:
        raise ValueError(f"Deda sa pýta len {', '.join(ASKERS)}.")
    row = DedoQuestion(conversation_id=conversation_id, asked_by=asked_by, question=text)
    db.add(row)
    db.flush()
    message = PoradcaMessage(conversation_id=conversation_id, author=AUTHOR_DEDO, content=_text(row), status=DONE)
    db.add(message)
    db.flush()
    row.message_id = message.id
    db.flush()
    return row


def where_of(db: Session, conversation: PoradcaConversation) -> str:
    """Where the question was asked, for Dedo's queue: the project, or the new idea by its title."""
    if conversation.project_id is not None:
        project = db.get(Project, conversation.project_id)
        if project is not None:
            return f"{project.name} ({project.slug})"
    return f"nový nápad „{conversation.title}“"


def open_questions(db: Session) -> list[tuple[DedoQuestion, PoradcaConversation]]:
    """Every question Dedo has not answered yet, the oldest first — his queue."""
    return list(
        db.execute(
            select(DedoQuestion, PoradcaConversation)
            .join(PoradcaConversation, PoradcaConversation.id == DedoQuestion.conversation_id)
            .where(DedoQuestion.answered_at.is_(None), PoradcaConversation.deleted_at.is_(None))
            .order_by(DedoQuestion.created_at)
        ).all()
    )


def unseen_questions(db: Session) -> list[tuple[DedoQuestion, PoradcaConversation]]:
    """DEV-767 — the open questions Dedo has not got yet: what his bell brings him, the oldest first."""
    return [(question, conversation) for question, conversation in open_questions(db) if not question.seen_by_dedo_at]


def mark_seen(db: Session, question_ids: list[UUID]) -> list[DedoQuestion]:
    """DEV-767 — Dedo has the questions; returns those he got just now (the Manažér's card is told about them)."""
    if not question_ids:
        return []
    now = datetime.now(timezone.utc)
    fresh = []
    for row in db.execute(select(DedoQuestion).where(DedoQuestion.id.in_(question_ids))).scalars():
        if row.seen_by_dedo_at is None:
            row.seen_by_dedo_at = now
            fresh.append(row)
    db.flush()
    return fresh


def answer(db: Session, question_id: UUID, text: str, measured: str) -> DedoQuestion:
    """Dedo's answer — raises :class:`LookupError` for an unknown question, :class:`ValueError` with the reason."""
    row = db.get(DedoQuestion, question_id)
    if row is None:
        raise LookupError(str(question_id))
    if row.answered_at is not None:
        raise ValueError(ALREADY)
    conversation = db.get(PoradcaConversation, row.conversation_id)
    if conversation is None or conversation.deleted_at is not None:
        raise ValueError(GONE)
    text, measured = (text or "").strip(), (measured or "").strip()
    if not text:
        raise ValueError(EMPTY_ANSWER)
    if not measured:
        raise ValueError(NO_MEASUREMENT)
    secrets = SecretFilter()
    if secrets(text) != text or secrets(measured) != measured:
        raise ValueError(CARRIES_SECRET)
    row.answer, row.measured, row.answered_at = text, measured, datetime.now(timezone.utc)
    if row.message_id is not None:
        message = db.get(PoradcaMessage, row.message_id)
        if message is not None:
            message.content = _text(row)
    db.flush()
    return row


def _same_agent_conversations(db: Session, conversation_id: UUID) -> list[UUID]:
    """DEV-930 — the conversations whose answers this one's agent may carry: itself, and every conversation of the same
    Manažér about the same project (Poradca's). 25.12.2026 Shopping Assistant: Dedo answered in a conversation that had
    no further turn, the Manažér went on in a new one, and Poradca asked Dedo the same again four hours later. An idea's
    conversation (the Projektant's, no project yet) is the only one of its idea, so it carries its own."""
    conversation = db.get(PoradcaConversation, conversation_id)
    if conversation is None or conversation.project_id is None:
        return [conversation_id]
    return list(
        db.execute(
            select(PoradcaConversation.id).where(
                PoradcaConversation.project_id == conversation.project_id,
                PoradcaConversation.author_id == conversation.author_id,
            )
        ).scalars()
    )


def _pending_rows(db: Session, conversation_id: UUID) -> list[DedoQuestion]:
    return list(
        db.execute(
            select(DedoQuestion)
            .where(
                DedoQuestion.conversation_id.in_(_same_agent_conversations(db, conversation_id)),
                DedoQuestion.answered_at.is_not(None),
                DedoQuestion.delivered_at.is_(None),
            )
            .order_by(DedoQuestion.answered_at)
        ).scalars()
    )


def pending(db: Session, conversation_id: UUID) -> tuple[Optional[str], list[UUID]]:
    """The answers the agent has not had yet, as the opening of its next turn, and their ids; ``None`` when none.
    DEV-930: also those asked in another conversation of the same Manažér about the same project."""
    rows = _pending_rows(db, conversation_id)
    if not rows:
        return None, []
    parts = ["[Dedo odpovedal na tvoje otázky]"]
    parts += [f"Otázka: {row.question}\nOdpoveď: {row.answer}\nOverené: {row.measured}" for row in rows]
    return "\n\n".join(parts) + "\n\n", [row.id for row in rows]


def carried_from(db: Session, conversation_id: UUID, question_ids: list[UUID]) -> list[str]:
    """DEV-930 — the titles of the other conversations whose answers this turn carries, so the conversation it runs in
    says that the agent goes on with Dedo's answer (in its own conversation the question's card says it)."""
    if not question_ids:
        return []
    return list(
        db.execute(
            select(PoradcaConversation.title)
            .join(DedoQuestion, DedoQuestion.conversation_id == PoradcaConversation.id)
            .where(DedoQuestion.id.in_(question_ids), PoradcaConversation.id != conversation_id)
            .distinct()
            .order_by(PoradcaConversation.title)
        ).scalars()
    )


def waits_for_agent(db: Session, conversation_id: UUID) -> bool:
    """DEV-766 — an answer of Dedo the agent has not had yet: the Manažér may let the agent go on with it."""
    return bool(pending(db, conversation_id)[1])


def mark_delivered(db: Session, question_ids: list[UUID]) -> None:
    """The turn that carried the answers finished — the agent has them."""
    now = datetime.now(timezone.utc)
    for row in db.execute(select(DedoQuestion).where(DedoQuestion.id.in_(question_ids))).scalars():
        row.delivered_at = row.delivered_at or now
    db.flush()
