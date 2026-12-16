"""DEV-714 — a question a cockpit's agent (Poradca, Projektant) put to Dedo, and Dedo's answer.

10.12.2026 the Director, after copying the Projektant's questions about Plane and Jitsi to Dedo and the answers back:
„…ako projektant by mohol opýtať niečo do teba priamo a nie takýmto spôsobom.“ — the batch: „Súhlasím“. The question
stands in the agent's conversation (a message of the author ``dedo``) for the Manažér to see; Dedo answers through his
door; the answer replaces the message's text and reaches the agent at its next turn (``delivered_at``).
"""

from __future__ import annotations

from sqlalchemy import Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin


class DedoQuestion(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "dedo_questions"

    conversation_id = Column(
        UUID(as_uuid=True), ForeignKey("poradca_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: The conversation's message that shows the question (and later the answer) to the Manažér.
    message_id = Column(UUID(as_uuid=True), ForeignKey("poradca_messages.id", ondelete="SET NULL"), nullable=True)
    #: The agent that asked: ``poradca`` or ``projektant``.
    asked_by = Column(String(16), nullable=False)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=True)
    #: The measurement the answer stands on (a command and its output) — Dedo states nothing without one.
    measured = Column(Text, nullable=True)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    #: When the answer went to the agent in its turn; ``None`` while it waits for the next one.
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    #: DEV-767 — when Dedo got the question (his bell, or his queue read through the door); the bell rings it once.
    seen_by_dedo_at = Column(DateTime(timezone=True), nullable=True)
