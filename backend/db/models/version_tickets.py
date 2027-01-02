"""The Plane tickets a version solves (DEV-455) — the one source of a version's work.

Director 21.11.2026: „Zásobník by sme mali teraz už úplne zrušiť a ponechať len jediný zdroj - PLANE tikety … Budeme
presne vedieť, ktoré tikety boli riešené v jednotlivých verziach.“ The Manažér puts a ticket of the project's module
into a version on the Plane tikety tab; the version keeps the ticket's text as it was then (the Príprava gets it even
when Plane does not answer), hands it to the Staviteľ and, once the version runs on PROD, moves the ticket to Done.
A ticket is solved by one version.
"""

from sqlalchemy import BigInteger, Column, ForeignKey, Identity, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin


class VersionTicket(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "version_tickets"

    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False, index=True)
    plane_issue_id = Column(String(64), nullable=False)
    plane_identifier = Column(String(32), nullable=False)
    plane_url = Column(String(500), nullable=True)
    title = Column(String(500), nullable=False)
    # The ticket's text without its „Robí:“ line when it was put into the version — what the Staviteľ is given.
    text = Column(Text, nullable=False, server_default="")
    added_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # When a round of Príprava carried it to the Staviteľ; NULL — the next round carries it (DEV-361).
    delivered_at = Column(TIMESTAMP(timezone=True), nullable=True)
    # When the version ran on PROD and the ticket was moved to Done.
    closed_at = Column(TIMESTAMP(timezone=True), nullable=True)
    # DEV-622: when the version's build reached Hotovo (NULL for versions finished before), and when Plane was told —
    # the ticket moved to In Review, or found closed there already. Built and not yet told: the review follow is due.
    built_at = Column(TIMESTAMP(timezone=True), nullable=True)
    review_followed_at = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (UniqueConstraint("plane_issue_id", name="uq_version_tickets_plane_issue_id"),)


class UnfixedTicket(Base, UUIDMixin, TimestampMixin):
    """DEV-1291 — a ticket a finished version did not fix: the card it reports was found not working again on a UAT
    that carries the version, and the ticket left the version (:mod:`backend.services.unfixed_tickets`). The record
    stays — which version did not fix which ticket, where and by whom it was found (``created_at``: when); Plane is told
    apart, the ticket back to Todo with that sentence (``told_at``: once it was)."""

    __tablename__ = "unfixed_tickets"

    #: The finished version the ticket left.
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False, index=True)
    plane_issue_id = Column(String(64), nullable=False)
    plane_identifier = Column(String(32), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    #: The version on the customer's UAT when the card was found not working.
    tried_version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False)
    item = Column(Text, nullable=False)
    #: What the ticket reports (``backend.db.models.uat_check.TICKET_KINDS``) — what the card was found as.
    kind = Column(String(12), nullable=False)
    #: Who found it — Tester UAT or the person who marked the card.
    found_by = Column(String(200), nullable=False)
    told_at = Column(TIMESTAMP(timezone=True), nullable=True)


class PlaneFollowup(Base, UUIDMixin, TimestampMixin):
    """DEV-1384 — what Plane refused for its load when a version's ticket moved there: the steps left, in order
    (:mod:`backend.services.plane_followups`). The Plane-follow loop does them; ``finished_at`` — all went,
    ``gave_up_at`` — a failure other than Plane's load stayed past the last try (``last_error`` says it)."""

    __tablename__ = "plane_followups"

    #: The order the steps were kept in — a ticket's steps are done in it, whatever their due time (a row kept later
    #: in the same transaction gets the same ``created_at``).
    seq = Column(BigInteger, Identity(), nullable=False, unique=True)
    plane_issue_id = Column(String(64), nullable=False, index=True)
    plane_identifier = Column(String(32), nullable=False)
    #: The steps left — ``{"do": "comment" | "update" | "delete_label" | "ensure_assigned", …}``.
    steps = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    due_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=text("now()"))
    attempts = Column(Integer, nullable=False, default=0, server_default=text("0"))
    last_error = Column(Text, nullable=True)
    finished_at = Column(TIMESTAMP(timezone=True), nullable=True)
    gave_up_at = Column(TIMESTAMP(timezone=True), nullable=True)
