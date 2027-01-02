"""DEV-1346 — a graduated version's tickets carry the label of its new number in Plane; a finished one leaves none.

A version graduates to 1.0.0 at its first PROD under the same record (DEV-449), but its tickets carried the label of the
number before — „Verzia: NEX DualBook 0.9.3“ (:mod:`backend.services.version_labels`). The cleanup after PROD looks for
the label of the new number, did not find it and took it as gone, so the old label stayed in Plane for good. Measured
01.01.2027 after 6.16.2: „Verzia: NEX DualBook 0.9.3“, „Verzia: NEX Legal Watch 0.3.1“ and „Verzia: NEX Finance 0.7.2“
of finished versions stayed, and the two open tickets of Chat Desk 1.0.0 said 0.2.1. Director: „Súhlasím, oprav
DEV-1346 a DEV-1347“.

The Plane-follow loop settles each graduated version once (``versions.graduation_label_at``), those graduated before
6.16.3 included. While a ticket of the version waits for its PROD, the label is renamed to the new number — when a label
of the new number is there already (a ticket put in after the graduation), the open tickets move to it and the old one
is deleted. A finished version's old label is deleted, as its PROD deploy would have. A label Plane does not have leaves
nothing to do. Plane's 429 ends the round and the next pass goes on; another refusal is said and tried on the next pass.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets, version_labels
from backend.services.plane_gateway import PlaneError, PlaneGateway, PlaneThrottled

logger = logging.getLogger(__name__)

RENAMED, MOVED, DELETED, ABSENT = "renamed", "moved", "deleted", "absent"

#: What the log says of each settled version's old label (nothing when Plane did not have it).
DONE = {
    RENAMED: "renamed to „{new}“",
    MOVED: "deleted, its open tickets moved to „{new}“",
    DELETED: "deleted — the version is finished",
}

#: What the pass says when Plane did not answer within ``settings.graduation_label_cap_seconds``.
LATE = "Plane neodpovedal včas — štítky povýšených verzií sa upravia v ďalšom kole."


@dataclass(frozen=True)
class Graduated:
    """A graduated version whose Plane label is still to settle — plain data, safe to hand to a thread."""

    version_id: object
    #: „<project> <number>“ — for what is said and logged.
    name: str
    old_label: str
    new_label: str
    #: The Plane tickets of the version still waiting for its PROD; none — the version is finished.
    open_issues: tuple[str, ...]


@dataclass
class Round:
    """What one round in Plane did — plain data, safe to hand back from a thread."""

    settled: list[tuple[object, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def pending(db: Session) -> list[Graduated]:
    """The graduated versions of the projects not archived whose Plane label is still to settle."""
    rows = db.execute(
        select(Version, Project)
        .join(Project, Project.id == Version.project_id)
        .where(Version.graduated_from.is_not(None), Version.graduation_label_at.is_(None), Project.status != "archived")
        .order_by(Project.slug)
    ).all()
    found: list[Graduated] = []
    for version, project in rows:
        open_issues = db.execute(
            select(VersionTicket.plane_issue_id)
            .where(VersionTicket.version_id == version.id, VersionTicket.closed_at.is_(None))
            .order_by(VersionTicket.created_at)
        ).scalars()
        found.append(
            Graduated(
                version_id=version.id,
                name=f"{project.slug} {version.version_number}",
                old_label=version_labels.label_of(project.name, version.graduated_from),
                new_label=version_labels.label_of(project.name, version.version_number),
                open_issues=tuple(open_issues),
            )
        )
    return found


def settle(plane: PlaneGateway, graduated: Graduated) -> str:
    """Put the version's label right in Plane — :data:`RENAMED`, :data:`MOVED`, :data:`DELETED` or :data:`ABSENT`."""
    old = version_labels.named(plane, graduated.old_label)
    if not old:
        return ABSENT
    if not graduated.open_issues:
        for label_id in old:
            plane.delete_label(label_id)
        return DELETED
    if len(old) == 1 and not version_labels.named(plane, graduated.new_label):
        plane.rename_label(old[0], graduated.new_label)
        return RENAMED
    for issue_id in graduated.open_issues:
        version_labels.put_on(plane, issue_id, graduated.new_label)
    for label_id in old:
        plane.delete_label(label_id)
    return MOVED


def settle_all(plane_factory: Callable[[], PlaneGateway], items: list[Graduated]) -> Round:
    """One round over ``items`` — it stops at Plane's first 429 (the rest waits for the next pass without a word)."""
    done = Round()
    plane = plane_factory()
    for graduated in items:
        try:
            done.settled.append((graduated.version_id, settle(plane, graduated)))
        except PlaneThrottled:
            break
        except PlaneError as exc:
            done.warnings.append(f"{graduated.name}: štítok „{graduated.old_label}“ sa v Plane neupravil — {exc}")
    return done


async def follow_once(db: Session) -> list[str]:
    """One pass of the Plane-follow loop: Plane is asked off the event loop with its requests spaced; what was settled
    is committed — the sentences of the versions Plane refused (they are tried again on the next pass)."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking

    items = pending(db)
    if not items:
        return []
    try:
        done = await run_blocking(
            settle_all, plane_tickets.background_gateway, items, cap=settings.graduation_label_cap_seconds
        )
    except BlockingWorkTimedOut:
        return [LATE]
    now = datetime.now(timezone.utc)
    by_id = {graduated.version_id: graduated for graduated in items}
    for version_id, outcome in done.settled:
        version = db.get(Version, version_id)
        if version is not None:
            version.graduation_label_at = now
        graduated = by_id[version_id]
        if outcome in DONE:
            said = DONE[outcome].format(new=graduated.new_label)
            logger.info("%s: the Plane label „%s“ %s (DEV-1346)", graduated.name, graduated.old_label, said)
    db.commit()
    return done.warnings
