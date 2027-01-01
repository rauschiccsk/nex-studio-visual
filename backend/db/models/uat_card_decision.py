"""DEV-1331 — a decision about the group of a card after Tester UAT that the rule could not make alone: the agent's
verdict on a result recorded before Tester said the kind of its reason, which a person confirms, or a person's own
choice of another group, always with why (:mod:`backend.services.uat_card_decisions`).

The rule itself (:func:`backend.services.uat_triage.classify`) is not stored — it is read again from the facts each
time. A decision belongs to the run whose result it judged: a newer run is sorted anew, nothing back in time.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin

#: Who decided: the rule (kept when a person confirms it), the agent (unconfirmed until a person confirms), a person.
BY_RULE = "rule"
BY_AGENT = "agent"
BY_PERSON = "person"
DECIDED_BY = (BY_RULE, BY_AGENT, BY_PERSON)


class UatCardDecision(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "uat_card_decisions"

    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    #: The version whose guide the card is in — an earlier one the customer's UAT carries, or the version on UAT.
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False)
    #: The card as its guide titles it.
    item = Column(Text, nullable=False)
    #: The run whose result was judged; ``None`` for a person's choice about a card no run tried (it waits, say).
    run_id = Column(UUID(as_uuid=True), ForeignKey("skusac_runs.id", ondelete="CASCADE"), nullable=True)
    #: 1–5 (:data:`backend.services.uat_triage.GROUPS`).
    group = Column(Integer, nullable=False)
    #: The rule by its name (:mod:`backend.services.uat_triage`) — ``agent`` for the agent's verdict.
    rule = Column(String(32), nullable=False)
    #: Why, in a sentence for the Manažér.
    why = Column(Text, nullable=False)
    decided_by = Column(String(8), nullable=False)
    confirmed_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: A person's reason for choosing another group than the rule's or the agent's.
    override_reason = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint('"group" BETWEEN 1 AND 5', name="ck_uat_card_decisions_group"),
        CheckConstraint(
            "decided_by IN (" + ", ".join(f"'{d}'" for d in DECIDED_BY) + ")", name="ck_uat_card_decisions_decided_by"
        ),
        # A person who chooses another group says why.
        CheckConstraint(
            f"decided_by <> '{BY_PERSON}' OR override_reason IS NOT NULL", name="ck_uat_card_decisions_override_why"
        ),
        # One decision of each kind per card and run — the agent judges a result once.
        UniqueConstraint(
            "customer_id", "version_id", "item", "run_id", "decided_by", name="uq_uat_card_decisions_card"
        ),
        Index("ix_uat_card_decisions_customer_version", "customer_id", "version_id"),
    )
