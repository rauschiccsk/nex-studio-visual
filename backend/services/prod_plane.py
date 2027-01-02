"""What a PROD deploy did not get into Plane, NEX Studio Visual finishes later by itself (DEV-1344).

A PROD deploy moves the tickets of its version — and of the older versions it contains (DEV-621) — to Done, deletes the
labels of the versions no open ticket is left in (DEV-935) and moves a fast fix's ticket to Done (DEV-122). 01.01.2027
NEX Legal Watch 1.0.0 went to PROD at ICC s.r.o. and its page said nine times „Plane je práve preťažený (príliš veľa
požiadaviek) — skús to o chvíľu znova“: four tickets stayed In Review, five labels stayed, and nothing would ever try
again but another PROD deploy — 9 minutes of PROD for a few requests. Six PROD deploys since 23.12.2026 left such work,
NEX DualBook 1.0.0 52 tickets, all for Plane's 429 under the burst. Director: „Súhlasím, založ tikety a oprav“.

What is left is kept on the deploy's record (:func:`keep` — ``plane_due_at``, ``plane_left``) and the deploy says it
is finished by itself: information, nothing for the Manažér to do. The Plane-follow loop of ``backend.main`` finishes
it (:func:`follow_once`): a pass takes what fits in ``prod_plane_pass_seconds`` with its requests spaced, stops at
Plane's first 429 and the next pass goes on. A failure other than Plane's load is tried again after a growing wait, at
most ``prod_plane_attempts`` times — then the deploy's record says what is left and what to do. Once nothing is left,
the record says what was finished and when, in place of what the deploy said about it.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.core.local_time import local_time
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import deploy_notices

logger = logging.getLogger(__name__)

#: What the deploy says when Plane did not take all of it — information: no one has to do anything.
LEFT_SAID = "V Plane sa pri nasadení nedokončilo: {what}. {why} NEX Studio Visual to dokončí sám — netreba nič robiť."
#: Why, when it was Plane's load.
BUSY_WHY = "Plane bol preťažený."
#: What the record says in place of it once nothing is left.
DONE_SAID = "NEX Studio Visual v Plane dokončil, čo pri nasadení ostalo ({what}) — {at}."
DONE_NOTHING = "NEX Studio Visual overil, že v Plane po nasadení nič neostalo — {at}."
#: What the record says when the tries are over — a warning: a person has to finish it.
GAVE_UP = (
    "V Plane ostalo po nasadení nedokončené ({what}) ani po {attempts} pokusoch: {why} Dokonči to v Plane ručne, alebo "
    "nasaď PROD znova."
)

#: What the deploy says when Plane did not answer at all in its time — what it took is not known there.
NO_ANSWER_SAID = (
    "Plane pri nasadení neodpovedal včas, tikety verzie v{version} a starších verzií, ktoré obsahuje, sa preto "
    "nemuseli uzavrieť. NEX Studio Visual to overí a dokončí sám — netreba nič robiť."
)
#: When finishing failed in NEX Studio Visual itself, as many times as it may try — a warning.
BROKEN = (
    "NEX Studio Visual nedokázal dokončiť v Plane, čo po nasadení ostalo, ani po {attempts} pokusoch — chyba NEX "
    "Studio Visual ({why}). Dokonči to v Plane ručne, alebo nasaď PROD znova."
)
#: When the project, the customer or the version is no longer in the cockpit — a warning.
GONE = (
    "V Plane ostalo po nasadení nedokončené a NEX Studio Visual to už nedokončí: projekt, zákazník alebo verzia už "
    "v ňom nie sú. Dokonči to v Plane ručne."
)

#: The sentences a PROD deploy said before 6.16.2 when Plane did not take its work (the same as migration 203's) — the
#: record of a deploy finished later drops them.
UNDONE = re.compile(
    r"^(Tiket \S+ sa po nasadení na PROD neuzavrel"
    r"|Tikety verzie \S+ sa (do 2 minút )?neuzavreli"
    r"|Štítok „[^“]+“ sa v Plane nezmazal"
    r"|Štítky verzií .+ sa v Plane (do minúty )?nezmazali"
    r"|Tiket \S+ rýchlej opravy sa po nasadení na PROD neuzavrel)"
)


@dataclass(frozen=True)
class Left:
    """What Plane has not taken yet: the tickets still open, the labels still there, the fast fix's ticket not moved."""

    tickets: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()
    fix: Optional[str] = None
    why: Optional[str] = None
    #: Plane's load (429) or the round's time stopped it — the next pass goes on, no failure of its own.
    busy: bool = False

    def __bool__(self) -> bool:
        return bool(self.tickets or self.labels or self.fix)


def _what(tickets, labels, fix: Optional[str], *, done: bool) -> str:
    parts = []
    if tickets:
        parts.append(f"{'uzavreté' if done else 'neuzavreté'} tikety {', '.join(tickets)}")
    if labels:
        parts.append(f"{'zmazané' if done else 'nezmazané'} štítky {', '.join(f'„{label}“' for label in labels)}")
    if fix:
        parts.append(f"{'posunutý' if done else 'neposunutý'} tiket rýchlej opravy {fix}")
    return "; ".join(parts)


def _why(left: Left) -> str:
    from backend.services.version_tickets import OUT_OF_TIME

    if left.why == OUT_OF_TIME:
        return OUT_OF_TIME
    if left.busy or not left.why:
        return BUSY_WHY
    return left.why if left.why.endswith((".", "!", "?")) else f"{left.why}."


def keep(event: Optional[DeployEvent], left: Left, said: Optional[str] = None) -> deploy_notices.Notice:
    """Keep *left* on the deploy's *event* for the Plane-follow loop, due at once, and say so (*said*, else what is
    left) — information. Without an event (a test of the closing alone) it is only said."""
    said = said or LEFT_SAID.format(what=_what(left.tickets, left.labels, left.fix, done=False), why=_why(left))
    if event is not None:
        kept = dict(event.plane_left or {})
        kept["labels"] = sorted(set(kept.get("labels") or []) | set(left.labels))
        kept["fix"] = left.fix or kept.get("fix")
        kept["said"] = [*(kept.get("said") or []), said]
        event.plane_left = kept
        event.plane_due_at = datetime.now(timezone.utc)
    return deploy_notices.information(said)


def labels_done(db: Session, project: Project, closed: list[object]) -> list[str]:
    """The labels of the versions the *closed* links belong to that no open ticket is left in (DEV-935)."""
    from backend.services import version_labels

    if not closed:
        return []
    numbers = sorted(
        set(
            db.execute(
                select(Version.version_number)
                .join(VersionTicket, VersionTicket.version_id == Version.id)
                .where(VersionTicket.id.in_(closed))
            ).scalars()
        )
    )
    return [
        version_labels.label_of(project.name, number)
        for number in numbers
        if not version_labels.has_open_tickets(db, project.id, number)
    ]


def due(db: Session) -> list[DeployEvent]:
    """The deploys whose Plane work is to be tried now, the longest waiting first."""
    return list(
        db.execute(
            select(DeployEvent)
            .where(DeployEvent.plane_due_at.is_not(None), DeployEvent.plane_due_at <= datetime.now(timezone.utc))
            .order_by(DeployEvent.plane_due_at, DeployEvent.seq)
        ).scalars()
    )


async def follow_once(db: Session) -> list[str]:
    """One pass of the Plane-follow loop: the due deploys one by one while the pass's time lasts; a deploy Plane was
    loaded for ends the pass. What was finished is committed per deploy — the sentences of the failures other than
    Plane's load."""
    from backend.core.offload import BlockingWorkTimedOut

    events = due(db)
    if not events:
        return []
    until = time.monotonic() + settings.prod_plane_pass_seconds
    said: list[str] = []
    for event in events:
        if time.monotonic() >= until:
            break
        event_id, number = event.id, event.version_number
        try:
            left = await _finish(db, event, until)
        except BlockingWorkTimedOut:
            db.rollback()
            said.append(f"Plane neodpovedal včas — nasadenie v{number} sa dokončí v ďalšom kole.")
            break
        except Exception as exc:  # a fault of the cockpit's own: tried again later, at last told — never every minute
            db.rollback()
            logger.exception("PROD deploy %s v%s: finishing its Plane work failed (DEV-1344)", event_id, number)
            fresh = db.get(DeployEvent, event_id)
            if fresh is not None:
                _broken(fresh, exc.__class__.__name__)
                db.commit()
            said.append(f"v{number}: chyba NEX Studio Visual ({exc.__class__.__name__})")
            continue
        db.commit()
        if left.busy:
            break
        if left:
            said.append(
                f"v{event.version_number}: {_what(left.tickets, left.labels, left.fix, done=False)} — {left.why}"
            )
    return said


async def _finish(db: Session, event: DeployEvent, until: float) -> Left:
    """Try what is left of *event* once — the tickets its version and the older versions it contains still have open,
    the labels kept, the fast fix's ticket — and record how it stands (:func:`_settle`)."""
    from backend.core.offload import run_blocking
    from backend.services import claude_agent, plane_tickets, version_labels, version_tickets
    from backend.services.orchestrator import deployable_commit, deployable_commit_off_the_loop

    kept = dict(event.plane_left or {})
    project, customer = db.get(Project, event.project_id), db.get(Customer, event.customer_id)
    version = db.execute(
        select(Version).where(Version.project_id == event.project_id, Version.version_number == event.version_number)
    ).scalar_one_or_none()
    if project is None or customer is None or version is None:  # nothing left to finish it for
        said_before = set(kept.get("said") or [])
        event.information = [s for s in (event.information or []) if s not in said_before]
        event.warnings = [*(w for w in (event.warnings or []) if not UNDONE.match(w)), GONE]
        event.plane_left, event.plane_due_at = None, None
        return Left()
    cap = settings.prod_plane_pass_seconds + 40
    commit, _why = await deployable_commit_off_the_loop(db, version.id)
    # The repository keeps the commits of every version; without one, the older versions' tickets wait.
    repo = claude_agent.PROJECTS_ROOT / project.slug
    older = version_tickets.older_open(db, version, deployable_commit) if commit else []
    closing = await run_blocking(
        version_tickets.close_deployed,
        plane_tickets.background_gateway,
        version_tickets.deployed_tickets(db, version.id),
        version=f"v{event.version_number}",
        customer=customer.name,
        older=older,
        repo=repo,
        commit=commit,
        until=until,
        check_first=True,
        cap=cap,
    )
    version_tickets.mark_closed(db, closing.closed)
    labels = sorted(set(kept.get("labels") or []) | set(labels_done(db, project, closing.closed)))
    tidying = version_labels.Tidying()
    if labels and not closing.busy:
        tidying = await run_blocking(
            version_labels.tidy, plane_tickets.background_gateway, labels, until=until, cap=cap
        )
    else:
        tidying.left = labels
    fix, fix_why = kept.get("fix"), None
    if fix and not (closing.busy or tidying.busy):
        fix_why = await _follow_fix(version, event, customer)
        fix = fix if fix_why else None
    kept["closed"] = [*(kept.get("closed") or []), *closing.closed_names]
    kept["deleted"] = [*(kept.get("deleted") or []), *tidying.deleted]
    left = Left(
        tickets=tuple(ticket.identifier for ticket in closing.left),
        labels=tuple(tidying.left),
        fix=fix,
        why=closing.why or tidying.why or fix_why,
        busy=closing.busy or tidying.busy,
    )
    _settle(event, kept, left)
    return left


async def _follow_fix(version: Version, event: DeployEvent, customer: Customer) -> Optional[str]:
    """The fast fix's ticket to Done at its PROD (DEV-122) — ``None`` when it followed, else why not."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking
    from backend.services import plane_tickets

    if not version.plane_issue_id:
        return None
    ticket = plane_tickets.LinkedTicket(
        version.plane_issue_id, version.plane_identifier or version.plane_issue_id, version.plane_url or ""
    )
    try:
        failed = await run_blocking(
            plane_tickets.follow_fix,
            plane_tickets.background_gateway,
            ticket,
            "prod",
            version=f"v{event.version_number}",
            customer=customer.name,
            date=local_time(event.created_at or datetime.now(timezone.utc)).strftime("%d.%m.%Y"),
            cap=120,
        )
    except BlockingWorkTimedOut:
        return "Plane do 2 minút neodpovedal."
    return failed


def _later(event: DeployEvent, now: datetime) -> bool:
    """One more failed try: ``True`` with the next try set when the tries are not over, ``False`` when they are."""
    event.plane_attempts = (event.plane_attempts or 0) + 1
    if event.plane_attempts < settings.prod_plane_attempts:
        event.plane_due_at = now + timedelta(
            seconds=settings.prod_plane_retry_seconds * 2 ** (event.plane_attempts - 1)
        )
        return True
    event.plane_due_at = None
    return False


def _broken(event: DeployEvent, why: str) -> None:
    """Finishing failed in NEX Studio Visual itself: tried again later like Plane's failure, at last a warning."""
    if _later(event, datetime.now(timezone.utc)):
        return
    said_before = set((event.plane_left or {}).get("said") or [])
    event.information = [s for s in (event.information or []) if s not in said_before]
    event.warnings = [
        *(w for w in (event.warnings or []) if not UNDONE.match(w)),
        BROKEN.format(attempts=event.plane_attempts, why=why),
    ]


def _settle(event: DeployEvent, kept: dict, left: Left) -> None:
    """Record how the deploy's Plane work stands after a try."""
    now = datetime.now(timezone.utc)
    said_before = set(kept.get("said") or [])
    if not left:
        what = _what(kept.get("closed") or [], kept.get("deleted") or [], None, done=True)
        at = local_time(now).strftime("%d.%m.%Y %H:%M")
        event.information = [
            *(s for s in (event.information or []) if s not in said_before),
            DONE_SAID.format(what=what, at=at) if what else DONE_NOTHING.format(at=at),
        ]
        event.warnings = [w for w in (event.warnings or []) if not UNDONE.match(w)]
        event.plane_left, event.plane_due_at = None, None
        return
    kept["labels"], kept["fix"] = list(left.labels), left.fix
    event.plane_left = kept
    if left.busy:
        event.plane_due_at = now
        return
    if _later(event, now):
        return
    event.information = [s for s in (event.information or []) if s not in said_before]
    event.warnings = [
        *(w for w in (event.warnings or []) if not UNDONE.match(w)),
        GAVE_UP.format(
            what=_what(left.tickets, left.labels, left.fix, done=False), attempts=event.plane_attempts, why=_why(left)
        ),
    ]
    logger.warning("PROD deploy %s v%s: Plane work given up — %s", event.id, event.version_number, left.why)
