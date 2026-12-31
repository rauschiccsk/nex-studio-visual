"""A ticket a finished version did not fix leaves the version and waits for the next one (DEV-1291).

31.12.2026 NEX Knowledge: 1.6.1 was to fix DEV-881. Tester UAT found its card broken on 1.6.2 twice and wrote both
results to the same open ticket (DEV-981, DEV-624) — and the ticket stayed the finished version's: „Nová verzia“ did
not offer it („Tiket DEV-881 už rieši verzia v1.6.1.“) and the PROD deploy of 1.6.2 would have closed it as solved
(DEV-621). Director to implementing DEV-1291: „súhlasím“.

When the card of an open ticket is found not working again — broken, its preparation still missing (DEV-1270), or
Tester still not getting into the app (DEV-1067) — on the customer's UAT, and the ticket is in a finished version that
UAT carries (:func:`backend.services.deploy.uat_versions_to_test`, DEV-247) and no PROD deploy has closed, the link is
taken out in the same step as the result, as the Manažér's „Vyradiť z verzie“ does (DEV-933): the ticket is offered for
a new version again and no PROD deploy closes it. A ticket of a version not finished, or one UAT does not carry yet,
waits for its version. Plane is told apart (:func:`follow_once`), so a result never waits for Plane: the ticket goes
back to Todo with which version did not fix the card, where, when and by whom it was found, and the version's label
goes off it.

A ticket a PROD deploy closed is done (:func:`closed_by_prod`): a card found not working again after it files a new one.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.local_time import local_time
from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.uat_check import TICKET_BROKEN, TICKET_PREPARATION, UatTicket
from backend.db.models.version_tickets import UnfixedTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets, version_labels, version_tickets
from backend.services.plane_gateway import PlaneError, PlaneNotFound

#: What the card was found as again, by what its ticket reports.
FOUND_AS = {TICKET_BROKEN: "nefunkčnú", TICKET_PREPARATION: "bez prípravy"}

#: Where the ticket goes, and what its comment says.
UNFIXED = (
    "Todo",
    "Verzia {version} projektu {project}, do ktorej bol tiket zaradený, ho nevyriešila: {who} našiel kartu „{item}“ "
    "u zákazníka {customer} vo verzii {tried} {when} znova {found}. Tiket je z verzie {version} vyradený a čaká na "
    "ďalšiu verziu — nasadenie do PROD ho nezatvorí.",
)


def _prod_closed(db: Session, link, version: Version) -> bool:
    in_prod = version.version_number in version_tickets.prod_versions(db, version.project_id)
    return version_tickets.removal_refusal(link, version, in_prod=in_prod) is not None


def closed_by_prod(db: Session, issue_id: str) -> bool:
    """Has a PROD deploy closed the ticket — its version, or a newer one containing it, runs on PROD (DEV-621, DEV-933)?
    Then it is done: a card found not working again files a new ticket instead of writing to this one."""
    link = version_tickets.of_issue(db, issue_id)
    return link is not None and _prod_closed(db, link, db.get(Version, link.version_id))


def release(
    db: Session,
    *,
    issue_id: str,
    identifier: str,
    customer_id: uuid.UUID,
    tried_version_id: uuid.UUID,
    item: str,
    kind: str,
    found_by: str,
) -> Optional[str]:
    """The card *item* of the open ticket was found not working again (*kind*: what the ticket reports) on the
    customer's UAT running *tried_version_id* — the ticket leaves the finished version that did not fix it. The
    version's number („v1.6.1“), ``None`` when the ticket stays: in no version, in one the customer's UAT does not carry
    (not finished, or not deployed there yet — it waits for its version), or in one a PROD deploy closed."""
    from backend.services import deploy

    link = version_tickets.of_issue(db, issue_id)
    if link is None:
        return None
    version = db.get(Version, link.version_id)
    if _prod_closed(db, link, version):
        return None
    project = db.get(Project, version.project_id)
    if version.version_number not in deploy.uat_versions_to_test(db, project, customer_id):
        return None
    db.delete(link)
    db.add(
        UnfixedTicket(
            version_id=version.id,
            plane_issue_id=issue_id,
            plane_identifier=identifier,
            customer_id=customer_id,
            tried_version_id=tried_version_id,
            item=item,
            kind=kind,
            found_by=found_by,
        )
    )
    db.flush()
    return f"v{version.version_number}"


def release_marked(db: Session, *, customer_id: uuid.UUID, version_id: uuid.UUID, item: str, who: str) -> list[str]:
    """A person marked the card *item* of *version_id* not working on the customer's UAT page: each open ticket
    „Nefunguje v UAT“ of the card leaves the finished version that did not fix it (:func:`release`) — the numbers of
    the versions they left."""
    from backend.services import deploy

    on_uat = deploy.current_version(db, customer_id, "uat")
    customer = db.get(Customer, customer_id)
    tried = db.execute(
        select(Version.id).where(Version.project_id == customer.project_id, Version.version_number == on_uat)
    ).scalar_one_or_none()
    if tried is None:
        return []
    tickets = (
        db.execute(
            select(UatTicket)
            .where(
                UatTicket.customer_id == customer_id,
                UatTicket.version_id == version_id,
                UatTicket.item == item,
                UatTicket.kind == TICKET_BROKEN,
                UatTicket.followed_at.is_(None),
            )
            .order_by(UatTicket.created_at)
        )
        .scalars()
        .all()
    )
    left = [
        release(
            db,
            issue_id=ticket.plane_issue_id,
            identifier=ticket.plane_identifier,
            customer_id=customer_id,
            tried_version_id=tried,
            item=item,
            kind=TICKET_BROKEN,
            found_by=who,
        )
        for ticket in tickets
    ]
    return [number for number in left if number]


@dataclass(frozen=True)
class Unfixed:
    """A ticket that left a version Plane has not been told about yet — plain data, safe to hand to a thread."""

    record_id: object
    issue_id: str
    identifier: str
    words: dict
    #: The label of the version the ticket left („Verzia: NEX Knowledge 1.6.1“).
    label: str
    #: The Manažér put the ticket into a version meanwhile — that move stands; Plane gets only the comment.
    relinked: bool
    #: No ticket of the version waits for PROD any more — its label goes away.
    last: bool


def due(db: Session) -> list[Unfixed]:
    """The tickets that left a version, Plane not told yet — oldest first."""
    rows = db.execute(
        select(UnfixedTicket, Version, Project.name, Customer.name)
        .join(Version, Version.id == UnfixedTicket.version_id)
        .join(Project, Project.id == Version.project_id)
        .join(Customer, Customer.id == UnfixedTicket.customer_id)
        .where(UnfixedTicket.told_at.is_(None))
        .order_by(UnfixedTicket.created_at, UnfixedTicket.plane_identifier)
    ).all()
    found: list[Unfixed] = []
    for record, version, project, customer in rows:
        tried = db.get(Version, record.tried_version_id)
        found.append(
            Unfixed(
                record_id=record.id,
                issue_id=record.plane_issue_id,
                identifier=record.plane_identifier,
                words={
                    "version": f"v{version.version_number}",
                    "project": project,
                    "who": record.found_by,
                    "item": record.item,
                    "customer": customer,
                    "tried": tried.version_number,
                    "when": local_time(record.created_at).strftime("%d.%m.%Y o %H:%M"),
                    "found": FOUND_AS.get(record.kind, FOUND_AS[TICKET_BROKEN]),
                },
                label=version_labels.label_of(project, version.version_number),
                relinked=version_tickets.of_issue(db, record.plane_issue_id) is not None,
                last=not version_labels.has_open_tickets(db, version.project_id, version.version_number),
            )
        )
    return found


def follow(plane_factory, unfixed: list[Unfixed]) -> tuple[list[object], list[str]]:
    """Tell Plane of each ticket that left a version: its comment, back to Todo, the version's label off — ``(told
    record ids, sentences of those that did not follow)``. A ticket put into a version meanwhile, or closed in Plane by
    hand, keeps its column and labels — it gets only the comment; one gone from Plane is not asked about again. Any
    other failure leaves it due for the next pass. Blocking (Plane)."""
    if not unfixed:
        return [], []
    try:
        plane = plane_factory()
    except PlaneError as exc:
        return [], [f"Tikety, ktoré hotová verzia nevyriešila, sa do Todo nevrátili: {exc}"]
    told: list[object] = []
    warnings: list[str] = []
    groups: dict[str, tuple[str, str]] = {}
    state, sentence = UNFIXED
    for u in unfixed:
        try:
            plane.comment(u.issue_id, sentence.format(**u.words))
            if not u.relinked and not version_tickets.closed_in_plane(plane, u.issue_id, groups):
                plane.set_state(u.issue_id, state)
                version_labels.take_off(plane, u.issue_id)
            if u.last:
                version_labels.delete(plane, u.label)
        except PlaneNotFound:
            warnings.append(f"Tiket {u.identifier}, ktorý verzia {u.words['version']} nevyriešila, v Plane už nie je.")
            told.append(u.record_id)
        except PlaneError as exc:
            warnings.append(
                f"Tiket {u.identifier}, ktorý verzia {u.words['version']} nevyriešila, sa do Todo nevrátil: {exc}"
            )
        else:
            told.append(u.record_id)
    return told, warnings


def mark_told(db: Session, record_ids: list[object]) -> None:
    now = datetime.now(timezone.utc)
    for record_id in record_ids:
        record = db.get(UnfixedTicket, record_id)
        if record is not None and record.told_at is None:
            record.told_at = now
    if record_ids:
        db.flush()


async def follow_once(db: Session) -> list[str]:
    """One pass: Plane is asked off the event loop; what was told is committed — the sentences of those that were not
    (they stay due)."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking

    unfixed = due(db)
    if not unfixed:
        return []
    try:
        told, warnings = await run_blocking(follow, plane_tickets.gateway, unfixed, cap=120)
    except BlockingWorkTimedOut:
        return ["Tikety, ktoré hotová verzia nevyriešila, sa do 2 minút do Todo nevrátili — Plane neodpovedal."]
    mark_told(db, told)
    db.commit()
    return warnings
