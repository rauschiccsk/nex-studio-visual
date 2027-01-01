"""A ticket „Nefunguje v UAT“ knows the change of the test guide it reports; closed once that change works (DEV-624).

02.12.2026, Orthodox Typikon: four tickets „Nefunguje v UAT“ were filed while UAT still ran 1.1.0; in 1.1.1 the same
changes were tried again and marked „Vyskúšané“ — and the tickets stayed open (DEV-591 to DEV-594): the ticket knew
only its name and text. Director, on closing such a ticket once its change works: „Súhlasím“.

Filing from „Nefunguje“ remembers the customer, the version and the change (:func:`link`). Once that change is marked
„Vyskúšané“ for that customer in that version, the background follow closes the ticket in Plane — Cancelled, nothing
was to be fixed — with who found it working and when. A ticket put into a version meanwhile is that version's: it
closes at its PROD. Plane is told apart from the click, so marking a change never waits for Plane or fails on it.

DEV-1129 — the ticket „Chýba príprava v UAT“ Tester UAT files for a card it could not try for its missing test data or
file is followed the same way: once the card works, it is closed with a sentence that the preparation is there.
DEV-1270 — such a ticket lists every card of its installation and version (:mod:`uat_preparation_tickets`): a card that
works is marked done in the ticket's text, and the ticket closes only once every one of its cards works.

DEV-1325 — a card a later version removed from its guide (:func:`uat_checks.removed_cards`) is done as well: it is
never tried again, so its ticket „Nefunguje v UAT“ closes, and in a ticket „Chýba príprava v UAT“ its line says which
version removed it. 01.01.2027 NEX HelpDesk 1.3.0 at ICC s.r.o.: DEV-1273 waited for such a card.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from backend.core.local_time import local_time
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.uat_check import TESTED, TICKET_BROKEN, TICKET_PREPARATION, UatCheck, UatTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets, uat_checks, uat_preparation_tickets, version_tickets
from backend.services.plane_gateway import PlaneError, PlaneNotFound, TicketRef

#: Where the ticket goes once its change works, and what its comment says.
WORKS = (
    "Cancelled",
    "Pri opakovanej skúške v UAT u zákazníka {customer} vo verzii {version} bod „{item}“ funguje — označil ho {who} "
    "{when}. Nebolo čo opraviť, tiket je preto uzavretý.",
)
#: DEV-1129 — where a ticket „Chýba príprava v UAT“ goes once its card works, and what its comment says; DEV-1270 — once
#: the last of its cards works, all of them do.
PREPARED = (
    "Cancelled",
    "Pri opakovanej skúške v UAT u zákazníka {customer} vo verzii {version} karta „{item}“ prešla — označil ju {who} "
    "{when}. {others}, príprava už nechýba, tiket je preto uzavretý.",
)
#: DEV-1270 / DEV-1325 — what the closing comment says of a ticket's other cards.
ALL_GREEN = "Zelené sú všetky karty tiketu"
GREEN_OR_REMOVED = "Ostatné karty tiketu sú zelené alebo ich novšia verzia z návodu vyradila"
NO_OTHERS = "Iné karty tiket nemá"
CLOSED_AS = {TICKET_BROKEN: WORKS, TICKET_PREPARATION: PREPARED}
#: DEV-1325 — where a ticket goes whose card a later version removed from its guide, and what its comment says.
REMOVED_AS = {
    TICKET_BROKEN: (
        "Cancelled",
        "V UAT u zákazníka {customer} vo verzii {version} sa bod „{item}“ už neskúša: {removed} Nebolo čo opraviť, "
        "tiket je preto uzavretý.",
    ),
    TICKET_PREPARATION: (
        "Cancelled",
        "V UAT u zákazníka {customer} vo verzii {version} sa karta „{item}“ už neskúša: {removed} {others}, tiket je "
        "preto uzavretý.",
    ),
}


def link(
    db: Session,
    *,
    project: Project,
    ticket: TicketRef,
    customer_id: uuid.UUID,
    version_number: str,
    item: str,
    user: User,
    kind: str = TICKET_BROKEN,
) -> Optional[UatTicket]:
    """Remember the change the ticket just filed reports, and what of it (*kind*, DEV-1129) — ``None`` when the customer
    or the version is not the project's (the ticket stays filed, it is just not followed)."""
    customer = db.get(Customer, customer_id)
    if customer is None or customer.project_id != project.id:
        return None
    version = db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == version_number)
    ).scalar_one_or_none()
    if version is None:
        return None
    row = UatTicket(
        customer_id=customer.id,
        version_id=version.id,
        item=item,
        plane_issue_id=ticket.id,
        plane_identifier=ticket.identifier,
        filed_by=user.id,
        kind=kind,
    )
    db.add(row)
    db.flush()
    return row


@dataclass(frozen=True)
class Working:
    """A ticket whose change works now — plain data, safe to hand to a thread."""

    #: The rows the ticket's follow settles — DEV-1270: of a ticket „Chýba príprava v UAT“, every card of it that works.
    link_ids: tuple[object, ...]
    issue_id: str
    identifier: str
    customer: str
    version: str
    item: str
    who: str
    when: str
    #: DEV-1129 — what the ticket reports (``TICKET_*``), which its closing comment says.
    kind: str = TICKET_BROKEN
    #: DEV-1270 — a ticket „Chýba príprava v UAT“ with a card still not working is not closed: its text is told anew,
    #: the cards that work marked done.
    retold: Optional[uat_preparation_tickets.Told] = None
    #: DEV-1325 — the card is done because a later version removed it from its guide: the sentence that says which.
    removed: Optional[str] = None
    #: DEV-1325 — what the closing comment of a ticket „Chýba príprava v UAT“ says of its other cards: a card removed
    #: from its guide is not called green.
    others: str = ALL_GREEN


def due(db: Session) -> tuple[list[Working], list[object]]:
    """The tickets whose change is marked working: ``(those to close in Plane, links settled without Plane)`` — a
    ticket put into a version meanwhile is that version's and closes at its PROD."""
    rows = db.execute(
        select(UatTicket, UatCheck, Customer.name, Version.version_number, User)
        .join(
            UatCheck,
            and_(
                UatCheck.customer_id == UatTicket.customer_id,
                UatCheck.version_id == UatTicket.version_id,
                UatCheck.item == UatTicket.item,
            ),
        )
        .join(Customer, Customer.id == UatTicket.customer_id)
        .join(Version, Version.id == UatTicket.version_id)
        .outerjoin(User, User.id == UatCheck.checked_by)
        .where(UatTicket.followed_at.is_(None), UatCheck.status == TESTED)
        .order_by(UatCheck.updated_at, UatTicket.plane_identifier)
    ).all()
    working: list[Working] = []
    settled: list[object] = []
    prepared: dict[str, list[Working]] = {}
    green = {ticket.id for ticket, *_ in rows}
    for ticket, check, customer, number, user in rows:
        if version_tickets.of_issue(db, ticket.plane_issue_id) is not None:
            settled.append(ticket.id)
            continue
        found = Working(
            link_ids=(ticket.id,),
            issue_id=ticket.plane_issue_id,
            identifier=ticket.plane_identifier,
            customer=customer,
            version=number,
            item=ticket.item,
            # DEV-981: a change Tester UAT found working again is closed in its name.
            who=uat_checks.SKUSAC if check.skusac_result_id is not None else plane_tickets.person(user),
            when=local_time(check.updated_at).strftime("%d.%m.%Y o %H:%M"),
            kind=ticket.kind,
        )
        if ticket.kind == TICKET_PREPARATION:
            prepared.setdefault(ticket.plane_issue_id, []).append(found)
        else:
            working.append(found)
    for ticket, customer, number, why in _removed(db, green):
        if version_tickets.of_issue(db, ticket.plane_issue_id) is not None:
            settled.append(ticket.id)
            continue
        found = Working(
            link_ids=(ticket.id,),
            issue_id=ticket.plane_issue_id,
            identifier=ticket.plane_identifier,
            customer=customer,
            version=number,
            item=ticket.item,
            who="",
            when="",
            kind=ticket.kind,
            removed=why,
        )
        if ticket.kind == TICKET_PREPARATION:
            prepared.setdefault(ticket.plane_issue_id, []).append(found)
        else:
            working.append(found)
    for issue_id, works in prepared.items():
        working.append(_prepared(db, issue_id, works))
    return working, settled


def _removed(db: Session, green: set[object]) -> list[tuple[UatTicket, str, str, str]]:
    """DEV-1325 — the open tickets, not among *green*, whose card a later version removed from its guide — each with
    its customer's name, its version's number and the sentence that says which version removed it."""
    rows = db.execute(
        select(UatTicket, Customer.name, Version.version_number)
        .join(Customer, Customer.id == UatTicket.customer_id)
        .join(Version, Version.id == UatTicket.version_id)
        .where(UatTicket.followed_at.is_(None))
        .order_by(UatTicket.created_at, UatTicket.plane_identifier)
    ).all()
    groups: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[UatTicket, str, str]]] = {}
    for ticket, customer, number in rows:
        if ticket.id not in green:
            groups.setdefault((ticket.customer_id, ticket.version_id), []).append((ticket, customer, number))
    out: list[tuple[UatTicket, str, str, str]] = []
    for (customer_id, version_id), group in groups.items():
        gone = uat_checks.removed_cards(db, customer_id, version_id, [ticket.item for ticket, *_ in group])
        out.extend(
            (ticket, customer, number, gone[ticket.item]) for ticket, customer, number in group if ticket.item in gone
        )
    return out


def _prepared(db: Session, issue_id: str, works: list[Working]) -> Working:
    """DEV-1270 — the cards of a ticket „Chýba príprava v UAT“ that work now (*works*): the ticket closes when every
    card of it works, in the name of the last one found working; else its text is told anew with them marked done."""
    said = uat_preparation_tickets.told(db, issue_id)
    last = works[-1]
    together = replace(
        last,
        link_ids=tuple(link for w in works for link in w.link_ids),
        version=said.version,
        others=_others(said),
    )
    if all(entry.done for entry in said.entries):
        return together
    return replace(together, retold=said)


def _others(said: uat_preparation_tickets.Told) -> str:
    """DEV-1325 — what the closing comment says of the ticket's other cards."""
    if not any(entry.removed for entry in said.entries):
        return ALL_GREEN
    return GREEN_OR_REMOVED if len(said.entries) > 1 else NO_OTHERS


def close_working(plane_factory, working: list[Working]) -> tuple[list[object], list[str]]:
    """Close each ticket whose change works, with who found it working and when — ``(followed link ids, sentences of
    those that did not follow)``. A ticket closed in Plane already is not touched, one gone from Plane is not asked
    about again; both count as followed. Any other failure leaves it due for the next pass. Blocking (Plane)."""
    if not working:
        return [], []
    try:
        plane = plane_factory()
    except PlaneError as exc:
        return [], [f"Tikety z UAT sa neuzavreli: {exc}"]
    followed: list[object] = []
    warnings: list[str] = []
    groups: dict[str, tuple[str, str]] = {}
    for w in working:
        try:
            if not version_tickets.closed_in_plane(plane, w.issue_id, groups):
                _tell(plane, w)
        except PlaneNotFound:
            warnings.append(f"Tiket {w.identifier} z UAT v Plane už nie je.")
            followed.extend(w.link_ids)
        except PlaneError as exc:
            if w.retold is not None:
                warnings.append(f"V tikete {w.identifier} z UAT sa karta „{w.item}“ neoznačila ako hotová: {exc}")
            elif w.removed is not None:
                warnings.append(f"Tiket {w.identifier} z UAT sa neuzavrel, hoci sa bod „{w.item}“ už neskúša: {exc}")
            else:
                warnings.append(f"Tiket {w.identifier} z UAT sa neuzavrel, hoci bod „{w.item}“ funguje: {exc}")
        else:
            followed.extend(w.link_ids)
    return followed, warnings


def _tell(plane, w: Working) -> None:
    """Close the ticket with who found its change working and when — DEV-1270: or, of a ticket „Chýba príprava v UAT“
    with a card still not working, tell its text anew."""
    if w.retold is not None:
        uat_preparation_tickets.retell(plane, w.issue_id, w.retold)
        return
    state, sentence = (REMOVED_AS if w.removed is not None else CLOSED_AS)[w.kind]
    plane.comment(
        w.issue_id,
        sentence.format(
            customer=w.customer,
            version=w.version,
            item=w.item,
            who=w.who,
            when=w.when,
            removed=w.removed,
            others=w.others,
        ),
    )
    plane.set_state(w.issue_id, state)


def mark_followed(db: Session, link_ids: list[object]) -> None:
    now = datetime.now(timezone.utc)
    for link_id in link_ids:
        row = db.get(UatTicket, link_id)
        if row is not None and row.followed_at is None:
            row.followed_at = now
    if link_ids:
        db.flush()


async def follow_once(db: Session) -> list[str]:
    """One pass: Plane is asked off the event loop; what followed is committed — the sentences of those that did not
    (they stay due)."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking

    working, settled = due(db)
    mark_followed(db, settled)
    warnings: list[str] = []
    if working:
        try:
            followed, warnings = await run_blocking(close_working, plane_tickets.gateway, working, cap=120)
        except BlockingWorkTimedOut:
            followed, warnings = [], ["Tikety z UAT sa do 2 minút neuzavreli — Plane neodpovedal."]
        mark_followed(db, followed)
    db.commit()
    return warnings
