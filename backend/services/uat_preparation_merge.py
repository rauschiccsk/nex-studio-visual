"""The tickets „Chýba príprava v UAT“ filed per card before DEV-1270, merged into one per installation and version.

30.12.2026 between 20:53 and 22:15 Tester UAT filed 123 of them (DEV-1139 to DEV-1266). The Director: „Súhlasím“ —
replace them with summary tickets. Run once in the backend container (:mod:`backend.scripts.merge_preparation_tickets`).

The open per-card tickets are grouped by customer and by the version whose run filed them (the result that names the
ticket says which run). Each group gets one summary ticket (:mod:`uat_preparation_tickets`) in the name of the person
the first of them was filed in, listing every card with what its stored result says it lacks — or joins the summary
ticket the version has at the customer already. Then each per-card ticket is closed as Cancelled with a comment that
names the summary, and only then its row goes: the card's row in the summary takes its place, and the card's results
name the summary. A per-card ticket put into a version is that version's and stays.

Plane answers 429 under a burst, so the gateway fills only the background's share of the key's window (DEV-1384,
``settings.plane_background_share``). The first Plane error stops the merge: what was closed is recorded, what was not
keeps its row and its ticket, and a second run goes on from there — a group merged already has no per-card ticket
left, a summary filed already is joined.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import TICKET_PREPARATION, UatTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets, uat_preparation_tickets, version_tickets
from backend.services.plane_gateway import PlaneError, PlaneGateway, PlaneNotFound
from backend.services.skusac.runner import TICKET_WORK_KIND
from backend.services.uat_preparation_tickets import Entry

#: Where a merged per-card ticket goes, and what its comment says (the Director's approval of DEV-1270).
MERGED = ("Cancelled", "Zlúčené do súhrnného tiketu {identifier} — jeden tiket za inštaláciu a verziu (DEV-1270).")
#: A group whose per-card tickets name no account that still exists — no summary is filed for it, its tickets stay.
NO_FILER = "súhrnný tiket nezaloží — nie je Manažér, v mene ktorého by sa založil; tikety ostávajú"


class NoFiler(Exception):
    """The group has nobody in whose name its summary would be filed."""


@dataclass(frozen=True)
class Card:
    """A per-card ticket to merge — its row, the card, its ticket in Plane, what the card lacks."""

    link_id: UUID
    item: str
    version_id: UUID
    issue_id: str
    identifier: str
    lacks: str
    filed_by: Optional[UUID]


@dataclass(frozen=True)
class Group:
    """The per-card tickets of one version at one customer."""

    customer_id: UUID
    customer: str
    project_id: UUID
    project: str
    tried_version_id: UUID
    version: str
    cards: tuple[Card, ...]
    #: The summary ticket the version has at the customer already — the group joins it; ``None``: one is filed.
    summary: Optional[str] = None


@dataclass
class Plan:
    groups: list[Group] = field(default_factory=list)
    #: Per-card tickets put into a version — that version's; they stay.
    in_versions: list[str] = field(default_factory=list)


@dataclass
class Outcome:
    summaries: list[str] = field(default_factory=list)
    closed: int = 0
    #: The sentence of the Plane error that stopped the merge — ``None`` when it went through.
    stopped: Optional[str] = None


def gateway(**door) -> PlaneGateway:
    """The cockpit's door to Plane in the background's share of the key's window (DEV-1384)."""
    return PlaneGateway(share=settings.plane_background_share, **door)


def _filing_result(db: Session, row: UatTicket) -> Optional[tuple[SkusacResult, SkusacRun]]:
    """The newest result of the card that names the row's ticket — the run that filed it, what the card lacked."""
    found = db.execute(
        select(SkusacResult, SkusacRun)
        .join(SkusacRun, SkusacRun.id == SkusacResult.run_id)
        .where(
            SkusacRun.customer_id == row.customer_id,
            SkusacResult.item == row.item,
            SkusacResult.ticket == row.plane_identifier,
        )
        .order_by(SkusacResult.created_at.desc())
    ).first()
    return (found[0], found[1]) if found is not None else None


def plan(db: Session) -> Plan:
    """The open per-card tickets „Chýba príprava v UAT“ (rows of no summary ticket), grouped by customer and version."""
    out = Plan()
    rows = db.execute(
        select(UatTicket)
        .where(
            UatTicket.kind == TICKET_PREPARATION,
            UatTicket.tried_version_id.is_(None),
            UatTicket.followed_at.is_(None),
        )
        .order_by(UatTicket.created_at, UatTicket.id)
    ).scalars()
    grouped: dict[tuple[UUID, UUID], list[Card]] = {}
    for row in rows:
        if version_tickets.of_issue(db, row.plane_issue_id) is not None:
            out.in_versions.append(row.plane_identifier)
            continue
        filing = _filing_result(db, row)
        tried_id = filing[1].version_id if filing is not None else row.version_id
        origin = db.get(Version, row.version_id).version_number
        tried = db.get(Version, tried_id).version_number
        lacks = uat_preparation_tickets.card_lacks(filing[0].said if filing is not None else None, origin, tried)
        grouped.setdefault((row.customer_id, tried_id), []).append(
            Card(row.id, row.item, row.version_id, row.plane_issue_id, row.plane_identifier, lacks, row.filed_by)
        )
    for (customer_id, tried_id), cards in grouped.items():
        customer = db.get(Customer, customer_id)
        project = db.get(Project, customer.project_id)
        summary = uat_preparation_tickets.open_ticket(db, customer_id, tried_id)
        out.groups.append(
            Group(
                customer_id=customer_id,
                customer=customer.name,
                project_id=project.id,
                project=project.name,
                tried_version_id=tried_id,
                version=db.get(Version, tried_id).version_number,
                cards=tuple(cards),
                summary=summary.plane_identifier if summary is not None else None,
            )
        )
    return out


def filer(db: Session, group: Group) -> Optional[User]:
    """The person the group's first per-card ticket was filed in the name of (the next one's, when that account is
    gone) — the summary goes in the same name."""
    for card in group.cards:
        user = db.get(User, card.filed_by) if card.filed_by is not None else None
        if user is not None:
            return user
    return None


def described(db: Session, group: Group) -> list[str]:
    """What the merge would do with the group, in sentences for a person."""
    if group.summary is not None:
        to = f"pridá ich do súhrnného tiketu {group.summary}"
    else:
        user = filer(db, group)
        to = f"založí súhrnný tiket v mene {plane_tickets.person(user)}" if user is not None else NO_FILER
    tickets = ", ".join(card.identifier for card in group.cards)
    return [
        f"{group.customer} · {group.project} {group.version}: {len(group.cards)} kariet — {to}",
        f"  zavrie ako Cancelled s komentárom: {tickets}",
    ]


def _summary(db: Session, plane: PlaneGateway, group: Group) -> tuple[str, str]:
    """``(issue id, identifier)`` of the group's summary ticket, every card of the group listed in it — filed, or the
    one the version has at the customer already with the missing cards added. Raises :class:`PlaneError`; a card is
    recorded in the summary only once Plane has it."""
    listed = uat_preparation_tickets.open_ticket(db, group.customer_id, group.tried_version_id)
    cards = _one_per_card(group.cards)
    if listed is None:
        user = filer(db, group)
        if user is None:
            raise NoFiler(NO_FILER)
        ref = uat_preparation_tickets.file(
            db,
            plane,
            user,
            db.get(Project, group.project_id),
            customer=group.customer,
            version=group.version,
            entries=[Entry(card.item, card.lacks) for card in cards],
            work_kind=TICKET_WORK_KIND,
        )
        issue_id, identifier, filed_by, missing = ref.id, ref.identifier, user.id, cards
    else:
        issue_id, identifier, filed_by = listed.plane_issue_id, listed.plane_identifier, listed.filed_by
        there = {row.item for row in uat_preparation_tickets.rows_of(db, issue_id) if row.followed_at is None}
        missing = [card for card in cards if card.item not in there]
        if missing:
            said = uat_preparation_tickets.told(db, issue_id)
            entries = list(said.entries)
            for card in missing:
                entries = uat_preparation_tickets.with_card(entries, Entry(card.item, card.lacks))
            uat_preparation_tickets.retell(plane, issue_id, said, entries)
    for card in missing:
        uat_preparation_tickets.link_card(
            db,
            issue_id=issue_id,
            identifier=identifier,
            customer_id=group.customer_id,
            version_id=card.version_id,
            tried_version_id=group.tried_version_id,
            item=card.item,
            lacks=card.lacks,
            filed_by=filed_by,
        )
    db.commit()
    return issue_id, identifier


def _one_per_card(cards: tuple[Card, ...]) -> list[Card]:
    """The cards of a group, each once — a summary lists a card once."""
    seen: set[str] = set()
    out: list[Card] = []
    for card in cards:
        if card.item not in seen:
            seen.add(card.item)
            out.append(card)
    return out


def _close(plane: PlaneGateway, card: Card, identifier: str, groups: dict[str, tuple[str, str]]) -> None:
    """Close the per-card ticket with the comment naming the summary — not touched when closed in Plane already, not
    asked about again when gone from it. Raises :class:`PlaneError`."""
    try:
        if version_tickets.closed_in_plane(plane, card.issue_id, groups):
            return
        state, sentence = MERGED
        plane.comment(card.issue_id, sentence.format(identifier=identifier))
        plane.set_state(card.issue_id, state)
    except PlaneNotFound:
        return


def _moved(db: Session, card: Card, identifier: str) -> None:
    """The card's per-card row goes — its row in the summary takes its place — and its results name the summary."""
    row = db.get(UatTicket, card.link_id)
    if row is not None:
        db.delete(row)
    db.execute(
        update(SkusacResult)
        .where(SkusacResult.item == card.item, SkusacResult.ticket == card.identifier)
        .values(ticket=identifier)
    )
    db.commit()


def apply(db: Session, plane: PlaneGateway, the_plan: Plan, say: Callable[[str], None]) -> Outcome:
    """Merge every group of *the_plan*: its summary ticket, then each per-card ticket closed and its row moved. Stops at
    the first Plane error — what it could not close keeps its row and its ticket."""
    out = Outcome()
    groups: dict[str, tuple[str, str]] = {}
    for group in the_plan.groups:
        try:
            _issue_id, identifier = _summary(db, plane, group)
        except NoFiler:
            say(f"{group.customer} · {group.project} {group.version}: {NO_FILER}")
            continue
        except PlaneError as exc:
            db.rollback()
            out.stopped = f"{group.customer} · {group.project} {group.version}: {exc}"
            return out
        out.summaries.append(identifier)
        closed = 0
        for card in group.cards:
            try:
                _close(plane, card, identifier, groups)
            except PlaneError as exc:
                out.stopped = f"tiket {card.identifier} sa nezavrel: {exc}"
                say(f"súhrnný tiket {identifier}: zlúčených {closed} z {len(group.cards)} tiketov")
                return out
            _moved(db, card, identifier)
            closed += 1
            out.closed += 1
        say(f"súhrnný tiket {identifier}: zlúčených {closed} z {len(group.cards)} tiketov")
    return out
