"""DEV-1331 — a fault of NEX Studio Visual itself on its way to the cockpit's vendor (:mod:`backend.services.
vendor_report`): found by the sorting of the cards after Tester UAT (group 5), kept here until the vendor has it.

One row per fault — a card, the rule that found it and the version (``fingerprint``) — however many runs or customers
meet it again; the way it goes (a ticket in Plane, a POST to the vendor's intake, nowhere) is the setting
``vendor_report_mode``.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin

PENDING = "pending"
SENT = "sent"
FAILED = "failed"
STATUSES = (PENDING, SENT, FAILED)


class CockpitFault(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "cockpit_faults"

    #: The fault, whoever meets it: its kind, the version and the card (:func:`backend.services.vendor_report.
    #: fingerprint`).
    fingerprint = Column(String(64), nullable=False, unique=True)
    #: The rule that found it (:mod:`backend.services.uat_triage`).
    kind = Column(String(32), nullable=False)
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="SET NULL"), nullable=True)
    #: The installation where it was met first.
    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    #: The Manažér whose run met it — the founder of its ticket in Plane.
    reported_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(Text, nullable=False)
    body = Column(Text, nullable=False)
    status = Column(String(8), nullable=False, default=PENDING, server_default=PENDING)
    #: What the vendor calls it — the ticket's identifier in Plane, or the intake's answer.
    vendor_ref = Column(String(64), nullable=True)
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(Text, nullable=True)
    #: Not before — the wait after a failed attempt grows with each (``vendor_report_retry_seconds``).
    next_attempt_at = Column(TIMESTAMP(timezone=True), nullable=True)
    sent_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: DEV-1388 — when Dedo got the fault by his bell (:func:`backend.services.vendor_report.for_dedo`).
    dedo_got_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: DEV-1395 — the version of NEX Studio Visual that fixes the fault: the label „Verzia: NEX Studio Visual X.Y.Z“ its
    #: ticket carries (:func:`backend.services.vendor_report.follow_fixes_once`) …
    fix_version = Column(String(32), nullable=True)
    #: … and when this cockpit first ran that version or a later one — the card on the UAT page then says so.
    fix_released_at = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status IN (" + ", ".join(f"'{s}'" for s in STATUSES) + ")", name="ck_cockpit_faults_status"),
    )
