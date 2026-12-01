"""A build that waits on another project of the cockpit (DEV-571).

Director 01.12.2026 — NEX Finance 0.1.0 stopped in Programovanie because the description of NEX DualBook's interface
lacked the fields of four of its endpoints: „Vznikol problém, že treba doplniť niečo di projektu NEX DualBook. Ako
budeme riešiť takéto prípady?“ On the proposal (a ticket for that project with one click, the wait seen on both sides,
the build going on by itself once that project delivered): „Áno súhlasím, presne takú predstavu som mal aj ja.“

A row ties the waiting build (``version_id``) and the Staviteľ's question it stopped with (``subject_seq``) to the
ticket for the other project — prepared by Poradca, founded by the Manažér's click — and to the version of that
project that delivered it. The way end to end is in :mod:`backend.services.project_wait`.
"""

from sqlalchemy import BigInteger, CheckConstraint, Column, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin

#: Poradca prepared the ticket — the Manažér founds it with one click.
PROPOSED = "proposed"
#: The ticket is in the other project — the build waits for the version that carries it to be done.
WAITING = "waiting"
#: That version is done — the build goes on (by itself in the agreement, with „Pokračovať“ without it).
DELIVERED = "delivered"
#: The build went on with it.
RESUMED = "resumed"
#: The build moved on otherwise — the Manažér answered the question himself.
DROPPED = "dropped"
STATUSES = (PROPOSED, WAITING, DELIVERED, RESUMED, DROPPED)
#: The statuses in which the build stands on the wait — at most one such row per build.
OPEN = (PROPOSED, WAITING, DELIVERED)


class ProjectWait(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "project_waits"

    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False, index=True)
    #: The project the build waits on.
    target_project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    #: The Staviteľ's question the build stopped with.
    subject_seq = Column(BigInteger, nullable=True)
    #: Poradca's answer that proposed the ticket.
    poradca_message_id = Column(
        UUID(as_uuid=True), ForeignKey("poradca_messages.id", ondelete="SET NULL"), nullable=True
    )
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, server_default="")
    #: Poradca's proposal — the work kind (fix / gift / change) and the way (version / fast_fix).
    work_kind = Column(String(10), nullable=True)
    way = Column(String(10), nullable=True)
    status = Column(String(10), nullable=False, server_default=PROPOSED)
    plane_issue_id = Column(String(64), nullable=True, index=True)
    plane_identifier = Column(String(32), nullable=True)
    plane_url = Column(String(500), nullable=True)
    #: The version of the other project that carried the ticket and is done.
    delivered_version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="SET NULL"), nullable=True)
    delivered_at = Column(TIMESTAMP(timezone=True), nullable=True)
    resumed_at = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(f"status IN {STATUSES}", name="ck_project_waits_status"),
        Index(
            "uq_project_waits_open",
            "version_id",
            unique=True,
            postgresql_where=text(f"status IN {OPEN}"),
        ),
    )
