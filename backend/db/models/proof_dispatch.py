"""A red proof waiting for its check on GitHub (DEV-627).

03.12.2026, NEX Inbox 2.0.0: the checks of two red proofs took the project's runners 17:40–18:50 UTC while the CI of the
last commit of the build waited — the Manažér saw „Čaká na kontroly na GitHube“ for an hour. The proof branch goes to
GitHub at once; its check is written here and started later, one at a time, when nothing else runs or waits on the
project's GitHub (:mod:`backend.services.proof_dispatch`).
"""

from sqlalchemy import Column, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin


class ProofDispatch(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "proof_dispatches"

    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    branch = Column(String(255), nullable=False)
    sha = Column(String(40), nullable=False)
    #: The check its guard turns red in — a file of ``.github/workflows`` (DEV-626).
    workflow = Column(String(255), nullable=False)
    #: When the check was started on GitHub; NULL while it waits.
    dispatched_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: How many times the start was tried and refused, and the last refusal — given up after a few.
    attempts = Column(Integer, nullable=False, server_default="0")
    problem = Column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("project_id", "branch", "sha", name="uq_proof_dispatches_branch_sha"),)
