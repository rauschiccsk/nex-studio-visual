"""What the manager tried in UAT — one row per customer, version and change of the test guide (DEV-91)."""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, Column, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin

#: The change works as the guide expects.
TESTED = "tested"
#: The change does not work — the note says what happened.
BROKEN = "broken"
#: DEV-690 — the change cannot be tried now (a mail server not set, another app not there yet) — the note says why. It
#: is not tried: Sprievodca goes on past it and the acceptance names it.
POSTPONED = "postponed"

#: DEV-624 — a ticket „Nefunguje v UAT“: the change did not work.
TICKET_BROKEN = "broken"
#: DEV-1129 — a ticket „Chýba príprava v UAT“: Tester could not try the change, its test data or file is missing in UAT.
TICKET_PREPARATION = "preparation"
TICKET_KINDS = (TICKET_BROKEN, TICKET_PREPARATION)


class UatCheck(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "uat_checks"

    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False)
    #: The change as the guide titles it (or the release note's text for a version without a guide).
    item = Column(Text, nullable=False)
    status = Column(String(10), nullable=False)
    note = Column(Text, nullable=True)
    #: DEV-550 — „Bolo to pre teba jasné?“ after „Funguje“: yes, not quite (the note says what was unclear), or not
    #: asked (a broken change, or recorded before the question).
    clear = Column(Boolean, nullable=True)
    checked_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    #: DEV-981 — recorded by Tester UAT: the result that carries the evidence (what happened, the quote, the
    #: screenshot). ``None`` once a person records the change — the record is then the person's.
    skusac_result_id = Column(
        UUID(as_uuid=True), ForeignKey("skusac_results.id", ondelete="SET NULL"), nullable=True, index=True
    )

    __table_args__ = (
        CheckConstraint("status IN ('tested', 'broken', 'postponed')", name="ck_uat_checks_status"),
        UniqueConstraint("customer_id", "version_id", "item", name="uq_uat_checks_item"),
    )


class UatTicket(Base, UUIDMixin, TimestampMixin):
    """DEV-624 — a ticket „Nefunguje v UAT“ filed from a change of the test guide that did not work: which customer,
    version and change it reports. Once that change is tried again and works, the ticket is closed — apart from the
    check's own row, which taking the record back deletes.

    DEV-1270 — a ticket „Chýba príprava v UAT“ is one per installation and version: one row per card it lists, all of
    them with the same Plane ticket (:mod:`backend.services.uat_preparation_tickets`)."""

    __tablename__ = "uat_tickets"

    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False)
    item = Column(Text, nullable=False)
    plane_issue_id = Column(String(64), nullable=False)
    plane_identifier = Column(String(32), nullable=False)
    filed_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    #: When the change was found working again and Plane was told (closed, or found closed or in a version already).
    followed_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: DEV-1129 — what the ticket reports (:data:`TICKET_KINDS`): a change that does not work, or one whose preparation
    #: is missing. One of each may be open for a change at a time; both close once the change works.
    kind = Column(String(12), nullable=False, default=TICKET_BROKEN, server_default=TICKET_BROKEN)
    #: DEV-1270 — of a card in a ticket „Chýba príprava v UAT“: the version on UAT whose run of Tester found it
    #: unprepared — the ticket is that version's at the customer; a card carried from an earlier guide (DEV-995) keeps
    #: its own version in ``version_id``. ``None`` for any other ticket, and for one filed per card before DEV-1270
    #: (``python -m backend.scripts.merge_preparation_tickets`` merges those).
    tried_version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=True)
    #: DEV-1270 — what the card lacks, as the ticket's text lists it under the card.
    lacks = Column(Text, nullable=True)

    __table_args__ = (
        # DEV-1270 — a ticket „Chýba príprava v UAT“ lists many cards, each once.
        UniqueConstraint("plane_issue_id", "item", name="uq_uat_tickets_issue_item"),
        CheckConstraint("kind IN (" + ", ".join(f"'{k}'" for k in TICKET_KINDS) + ")", name="ck_uat_tickets_kind"),
    )
