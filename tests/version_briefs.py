"""DEV-615 — the brief a test helper gives the version it makes, so the version may start.

Since 02.12.2026 a version starts Príprava only with something to work from: its saved Zadanie or a ticket put into it
(:func:`backend.services.orchestrator.why_cannot_start`). A helper whose version a test starts to check what comes
after the start gives it one ticket — the cheapest real brief, with no file to write."""

from __future__ import annotations

from sqlalchemy.orm import Session

from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version

TICKET = "DEV-1"


def give_a_brief(db: Session, version: Version) -> VersionTicket:
    """Put one ticket into *version* — its brief."""
    ticket = VersionTicket(
        version_id=version.id,
        plane_issue_id=f"issue-{version.id}",
        plane_identifier=TICKET,
        title="Zadanie verzie",
        text="Čo verzia prinesie.",
    )
    db.add(ticket)
    db.flush()
    return ticket
