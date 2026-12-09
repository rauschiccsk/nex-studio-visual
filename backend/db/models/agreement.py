"""One round of the agreement between the Staviteľ and Poradca (DEV-540).

Director 28.11.2026: „Ak vzniknú otázky Staviteľa zadá ich priamo Poradcovi. Poradca odpovie avšak Staviteľ neprijíma
ich slepo ale vyhodnotí. … Takto to môže pokračovať 5 krát … Ak po 5 pokusov Staviteľ a Poradca nevedeli odstrániť
problém až potom kokpit sa obráti na mňa na definitívne rozhodnutie. Taký istý postup bude aj pri: Schválení
špecifikácie, Schválení plánu, Pri otázkach programátora.“

A row ties what the Staviteľ stopped on — the message (``subject_seq``) with his cards, his question, or the phase he
closed — to Poradca's answer and to what came of it. The rounds are counted from these rows.
"""

from sqlalchemy import BigInteger, CheckConstraint, Column, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin

#: What the Staviteľ stopped on.
KIND_CARDS = "cards"
KIND_QUESTION = "question"
KIND_SPEC = "spec"
KIND_PLAN = "plan"
#: DEV-701 — the Staviteľ stopped on a change of the database structure in Programovanie (``schema_approval``).
KIND_SCHEMA = "schema"
KINDS = (KIND_CARDS, KIND_QUESTION, KIND_SPEC, KIND_PLAN, KIND_SCHEMA)

#: What came of the round.
ASKING = "asking"  # Poradca is answering
AGREED = "agreed"  # Poradca's answer went to the Staviteľ (cards decided, question answered, phase approved)
RETURNED = "returned"  # Poradca found holes in the Špecifikácia or the plan — they went back to the Staviteľ
MANAZER = "manazer"  # a decision only the Manažér makes — it waits for him
ESCALATED = "escalated"  # no agreement within the rounds — the Manažér decides
FAILED = "failed"  # Poradca could not answer — the Manažér decides as before
COCKPIT = "cockpit"  # DEV-549: a fault of the cockpit — the ticket is filed and the build waits for the fix
OUTCOMES = (ASKING, AGREED, RETURNED, MANAZER, ESCALATED, FAILED, COCKPIT)


class Agreement(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "agreements"

    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False, index=True)
    #: The phase it happened in — rounds are counted per phase and kind.
    stage = Column(String(20), nullable=False)
    kind = Column(String(10), nullable=False)
    #: The message the Staviteľ stopped with — a new stop is a new message, so a new round.
    subject_seq = Column(BigInteger, nullable=False)
    round = Column(Integer, nullable=False, server_default="1")
    conversation_id = Column(
        UUID(as_uuid=True), ForeignKey("poradca_conversations.id", ondelete="SET NULL"), nullable=True
    )
    answer_message_id = Column(
        UUID(as_uuid=True), ForeignKey("poradca_messages.id", ondelete="SET NULL"), nullable=True
    )
    outcome = Column(String(10), nullable=False, server_default=ASKING)
    #: Why it went to the Manažér (a decision only he makes, no agreement, Poradca could not answer) — his words.
    reason = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("version_id", "kind", "subject_seq", name="uq_agreements_version_kind_subject"),
        CheckConstraint(f"kind IN {KINDS}", name="ck_agreements_kind"),
        CheckConstraint(f"outcome IN {OUTCOMES}", name="ck_agreements_outcome"),
    )
