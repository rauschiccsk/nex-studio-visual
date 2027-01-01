"""DEV-1331 — a card the Manažér marked „Vyskúša sa v PROD“: it cannot be tried in UAT for a thing outside the app
(group 4 of the sorting after Tester UAT), so it is tried at the deployment to PROD for that customer and version — and
it no longer holds the acceptance (:mod:`backend.services.uat_prod_moves`).

Director 01.01.2027: „ok“ to: „Manažér smie kartu, ktorá v UAT nejde vyskúšať pre vec mimo aplikácie (skupina 4), a len
takú, označiť ‚Vyskúša sa v PROD‘, vždy s dôvodom; karta sa presunie medzi skúšky pri nasadení do PROD, tam sa naozaj
vyskúša a pri zlyhaní z nej vznikne tiket; nefunkčné karty a karty s chýbajúcou prípravou blokujú akceptáciu ďalej“.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin


class UatProdMove(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "uat_prod_moves"

    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    #: The version whose guide the card is in — an earlier one the customer's UAT carries, or the version on UAT.
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False)
    #: The card as its guide titles it.
    item = Column(Text, nullable=False)
    #: Why the card cannot be tried in UAT — always said.
    reason = Column(Text, nullable=False)
    moved_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        CheckConstraint("length(btrim(reason)) > 0", name="ck_uat_prod_moves_reason"),
        UniqueConstraint("customer_id", "version_id", "item", name="uq_uat_prod_moves_card"),
    )
