"""What Plane refused for its load when a version's ticket moved there, NEX Studio Visual finishes by itself (DEV-1384).

02.01.2027 the Manažér founded the fast fix NEX Team Calendar 0.5.1 with 7 tickets: the version had them, but Plane
answered 429 to 13 of the writes — DEV-1378 went to In Progress without the version's label, six tickets stayed in Todo
without it — and the page said 13 times „Plane je práve preťažený (príliš veľa požiadaviek) — skús to o chvíľu znova“,
with nothing to try it with. Only a PROD deploy finished such work by itself (DEV-1344). Director: „Súhlasím, založ
tiket a oprav.“

A move of a version's ticket in Plane is a list of steps — the comment (:func:`comment`), the column and the labels in
one write (:func:`update`), the version's label deleted with its last ticket (:func:`delete_label`). :func:`follow` does
them in order. What Plane refuses for its load is kept with the steps left (:class:`PlaneFollowup`), and the Manažér is
told nothing: there is nothing for him to do (ICCINT-369, „to čo nie je potrebné nemá byť vôbec zobrazené“). A ticket
with steps still kept takes its new steps after them, so a ticket put in and taken out at once ends as taken out.

The Plane-follow loop of ``backend.main`` finishes them (:func:`follow_once`) in the background's share of the key's
window (:class:`backend.services.plane_gateway._Budget`): the steps of the oldest first, a pass ends at Plane's load.
A failure other than Plane's load is said at the click as before; in the loop the step is tried again after a growing
wait, at most ``plane_followup_attempts`` times, then it is logged and left.

:func:`ensure_assigned` — a ticket of a version not built yet, read and finished only where its move into the version
did not happen (still in Todo or Backlog, or without the version's label): migration 205 gave every such ticket one, so
the tickets 429 left before DEV-1384 — NEX Team Calendar 0.5.1 — are finished too.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.core.offload import run_blocking
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.version_tickets import PlaneFollowup, VersionTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets, version_labels
from backend.services.plane_gateway import PlaneError, PlaneGateway, PlaneThrottled

logger = logging.getLogger(__name__)

COMMENT = "comment"
UPDATE = "update"
DELETE_LABEL = "delete_label"
#: Written only by migration 205 for the links kept before DEV-1384 (:func:`_ensured`).
ENSURE_ASSIGNED = "ensure_assigned"

#: The column a ticket moves to when it goes into a version (``version_tickets.MOVES["assigned"]``).
ASSIGNED_STATE = "In Progress"
#: The column groups of a ticket nobody started — a ticket there did not move into its version.
NOT_STARTED = ("backlog", "unstarted")
#: The versions whose tickets may still be moved into them.
OPEN_VERSION = ("planned", "active")


def comment(text: str) -> dict:
    return {"do": COMMENT, "text": text}


def update(*, state: Optional[str] = None, carry: Optional[str] = None, off: bool = False) -> dict:
    """The column ``state`` and the version's label: ``carry`` — the ticket carries this version label and no other of
    the group; ``off`` — none of the group. Neither — the labels stay as they are."""
    return {"do": UPDATE, "state": state, "carry": carry, "off": off}


def delete_label(label: str, project_id, version_number: str) -> dict:
    """The version's label deleted — when no ticket of the version waits for its PROD deploy by the time it is done."""
    return {"do": DELETE_LABEL, "label": label, "project": str(project_id), "version": version_number}


@dataclass
class Outcome:
    #: The sentences of the failures other than Plane's load.
    said: list[str] = field(default_factory=list)
    #: The steps left — Plane refused the first for its load (``busy``), or the loop tries it again.
    left: list[dict] = field(default_factory=list)
    busy: bool = False


def run(
    plane: PlaneGateway,
    issue_id: str,
    identifier: str,
    steps: list[dict],
    *,
    moved: Callable[[str], str],
    db: Optional[Session] = None,
    retry: bool = False,
) -> Outcome:
    """Do *steps* for the ticket in order. Plane's load stops them — the rest is :attr:`Outcome.left`. Another failure
    is said with *moved* (the column and the comment) or the version label's sentence: at the click the next step goes
    on (a ticket whose comment Plane did not keep is not moved, its label is still set — as before DEV-1384); with
    *retry* (the loop) it stops there and the step is left for the next try. *db* — the loop reads what a step needs."""
    out = Outcome()
    left = [dict(step) for step in steps]
    while left:
        step = left[0]
        try:
            if step["do"] == ENSURE_ASSIGNED:
                left[0:1] = _ensured(db, plane, issue_id, step)
                continue
            out.said += _do(db, plane, issue_id, identifier, step)
        except PlaneThrottled:
            out.left, out.busy = left, True
            return out
        except PlaneError as exc:
            by_move = step["do"] in (COMMENT, UPDATE, ENSURE_ASSIGNED)
            out.said.append(moved(str(exc)) if by_move else version_labels.failed(identifier, exc))
            if retry:
                out.left = left
                return out
            if step["do"] == COMMENT and len(left) > 1 and left[1]["do"] == UPDATE:
                left[1] = {**left[1], "state": None}
        left.pop(0)
    return out


def _do(db: Optional[Session], plane: PlaneGateway, issue_id: str, identifier: str, step: dict) -> list[str]:
    if step["do"] == COMMENT:
        plane.comment(issue_id, step["text"])
        return []
    if step["do"] == DELETE_LABEL:
        if db is None or not version_labels.has_open_tickets(db, uuid.UUID(step["project"]), step["version"]):
            version_labels.delete(plane, step["label"])
        return []
    return _update(plane, issue_id, identifier, step)


def _update(plane: PlaneGateway, issue_id: str, identifier: str, step: dict) -> list[str]:
    """The column and the labels in one write — what already holds is not written again."""
    said: list[str] = []
    issue = plane.get_ticket(issue_id)
    labels: Optional[list[str]] = None
    if step.get("carry") or step.get("off"):
        try:
            keep = version_labels.ensure(plane, step["carry"]) if step.get("carry") else None
        except PlaneThrottled:
            raise
        except PlaneError as exc:
            said.append(version_labels.failed(identifier, exc))
        else:
            current = list(issue.get("labels") or [])
            after = version_labels.carried(plane, current, keep)
            if sorted(set(after)) != sorted(set(current)):
                labels = after
    state = step.get("state")
    if state and issue.get("state") == plane.state_id(state):
        state = None
    if state is None and labels is None:
        return said
    try:
        plane.update(issue_id, state=state, labels=labels)
    except PlaneThrottled:
        raise
    except PlaneError as exc:
        if state is not None:
            raise
        said.append(version_labels.failed(identifier, exc))
    return said


def _ensured(db: Optional[Session], plane: PlaneGateway, issue_id: str, step: dict) -> list[dict]:
    """The steps that finish the move of a ticket into its version where it did not happen — none where it did or
    where the ticket left the version or was closed by a PROD deploy. A ticket built already moved on since: it only
    gets the version's label it is missing (DEV-935), its column and comments stay."""
    from backend.services.version_tickets import MOVES

    link = db.get(VersionTicket, uuid.UUID(step["link"])) if db is not None else None
    version = db.get(Version, link.version_id) if link is not None else None
    if link is None or version is None or link.closed_at:
        return []
    project = db.get(Project, version.project_id)
    label = version_labels.label_of(project.name, version.version_number)
    if link.built_at or version.status not in OPEN_VERSION:
        return [update(carry=label)]
    issue = plane.get_ticket(issue_id)
    _name, group = plane.state_names().get(issue.get("state"), ("", ""))
    if group not in NOT_STARTED:
        return [update(carry=label)]
    who = db.get(User, link.added_by) if link.added_by else None
    said = MOVES["assigned"][1].format(
        version=f"v{version.version_number}", project=project.name, who=plane_tickets.person(who)
    )
    steps = [] if said in plane.comment_texts(issue_id) else [comment(said)]
    return steps + [update(state=ASSIGNED_STATE, carry=label)]


def waiting(db: Session, issue_id: str) -> bool:
    """Does the ticket have steps kept — its new steps go after them."""
    return (
        db.execute(
            select(PlaneFollowup.id)
            .where(
                PlaneFollowup.plane_issue_id == issue_id,
                PlaneFollowup.finished_at.is_(None),
                PlaneFollowup.gave_up_at.is_(None),
            )
            .limit(1)
        ).first()
        is not None
    )


def keep(db: Session, issue_id: str, identifier: str, steps: list[dict]) -> None:
    """Keep the steps left for the Plane-follow loop — the caller commits."""
    if steps:
        db.add(PlaneFollowup(plane_issue_id=issue_id, plane_identifier=identifier, steps=list(steps)))
        db.flush()


def follow(
    db: Session, plane: PlaneGateway, issue_id: str, identifier: str, steps: list[dict], *, moved: Callable[[str], str]
) -> list[str]:
    """Do the steps of a move the Manažér made — the sentences of the failures other than Plane's load; what Plane
    refused for its load is kept and the loop finishes it."""
    if waiting(db, issue_id):
        keep(db, issue_id, identifier, steps)
        return []
    out = run(plane, issue_id, identifier, steps, moved=moved, db=db)
    keep(db, issue_id, identifier, out.left)
    return out.said


def unfinished(db: Session) -> list[PlaneFollowup]:
    """Every kept step not finished nor left, in the order kept — a row not due yet holds the later ones of its
    ticket (:func:`_pass`)."""
    return list(
        db.execute(
            select(PlaneFollowup)
            .where(PlaneFollowup.finished_at.is_(None), PlaneFollowup.gave_up_at.is_(None))
            .order_by(PlaneFollowup.seq)
        ).scalars()
    )


def _moved(identifier: str) -> Callable[[str], str]:
    return lambda why: f"Tiket {identifier} sa v Plane nedokončil: {why}"


def _pass(db: Session, rows: list[PlaneFollowup]) -> list[str]:
    """The due steps, the oldest ticket first, while the pass's time lasts; the steps of a ticket whose earlier ones
    stay wait for them."""
    plane = plane_tickets.background_gateway()
    said: list[str] = []
    held: set[str] = set()
    now = datetime.now(timezone.utc)
    until = time.monotonic() + settings.plane_followup_pass_seconds
    for row in rows:
        if time.monotonic() >= until:
            break
        if row.plane_issue_id in held or row.due_at > now:
            # A ticket's steps go in the order kept: one not due yet holds the later ones of its ticket.
            held.add(row.plane_issue_id)
            continue
        out = run(
            plane,
            row.plane_issue_id,
            row.plane_identifier,
            row.steps,
            moved=_moved(row.plane_identifier),
            db=db,
            retry=True,
        )
        row.steps = out.left
        if out.busy:
            break
        if out.said:
            held.add(row.plane_issue_id)
            row.attempts += 1
            row.last_error = " ".join(out.said)
            if row.attempts >= settings.plane_followup_attempts:
                row.gave_up_at = now
                logger.warning("DEV-1384: %s left unfinished in Plane: %s", row.plane_identifier, row.last_error)
            else:
                row.due_at = now + timedelta(seconds=settings.plane_followup_retry_seconds * 2 ** (row.attempts - 1))
            said += out.said
            continue
        row.finished_at = now
    return said


async def follow_once(db: Session) -> list[str]:
    """One pass of the Plane-follow loop over the kept steps — the sentences of the failures other than Plane's load."""
    rows = unfinished(db)
    now = datetime.now(timezone.utc)
    if not any(row.due_at <= now for row in rows):
        return []
    # The pass keeps its own time; the cap is for a Plane that does not answer at all (its requests wait 30 s each).
    said = await run_blocking(_pass, db, rows, cap=settings.plane_followup_pass_seconds + 60)
    db.commit()
    return said
