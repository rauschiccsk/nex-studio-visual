"""„Vyskúša sa v PROD“ — a card that cannot be tried in UAT for a thing outside the app is tried at the deployment to
PROD (DEV-1331).

Director 01.01.2027: „ok“ to: „Manažér smie kartu, ktorá v UAT nejde vyskúšať pre vec mimo aplikácie (skupina 4), a len
takú, označiť ‚Vyskúša sa v PROD‘, vždy s dôvodom; karta sa presunie medzi skúšky pri nasadení do PROD, tam sa naozaj
vyskúša a pri zlyhaní z nej vznikne tiket; nefunkčné karty a karty s chýbajúcou prípravou blokujú akceptáciu ďalej“.

The mark is kept per customer, version and card (:class:`backend.db.models.uat_prod_move.UatProdMove`); its effect is
one rule with the cards a guide marks as tried at the deployment (:class:`backend.services.uat_checks.MovedToProd` in
:func:`backend.services.uat_checks.carried_scope`): apart from the UAT list, not counted by the acceptance, left out by
Tester UAT, offered and recorded at the deployment to PROD, where a „Nefunguje“ files a ticket (:func:`file_broken`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.uat_card_decision import BY_AGENT
from backend.db.models.uat_check import TICKET_BROKEN, UatTicket
from backend.db.models.uat_prod_move import UatProdMove
from backend.db.models.versions import Version
from backend.services import (
    claude_agent,
    delivery_statement,
    deploy,
    plane_tickets,
    prepared_tickets,
    uat_card_decisions,
    uat_guide,
    uat_tickets,
)
from backend.services.people import person_name
from backend.services.plane_gateway import PlaneError
from backend.services.uat_checks import title_key
from backend.services.uat_triage import GROUP_OUTSIDE

ONLY_OUTSIDE = (
    "„Vyskúša sa v PROD“ smie len karta, ktorá sa v UAT nedá vyskúšať pre vec mimo aplikácie (skupina Mimo "
    "aplikácie) — karta s chybou aplikácie či s chýbajúcou prípravou blokuje akceptáciu ďalej."
)
MOVE_WITHOUT_WHY = "Napíš, prečo sa karta v UAT vyskúšať nedá a vyskúša sa až v PROD."
CONFIRM_FIRST = "Skupinu karty navrhol agent — najprv ju potvrď, potom kartu označ „Vyskúša sa v PROD“."
ACCEPTED_ALREADY = "Verzia je už akceptovaná — karta sa vyskúša pri nasadení na PROD."
NOT_MOVED = "Karta nie je označená „Vyskúša sa v PROD“ — nie je čo vrátiť."
#: The ticket of a card marked so that did not work at the deployment — the work kind of every ticket from a test.
TICKET_WORK_KIND = "fix"
TICKET_FAILED = "Tiket sa nepodarilo založiť: {why}"


class MoveRefused(ValueError):
    """Why the mark is refused — the sentence the Manažér reads."""


@dataclass(frozen=True)
class Move:
    """A card marked „Vyskúša sa v PROD“ as the UAT and PROD pages show it."""

    item: str
    reason: str
    moved_by: Optional[str]
    moved_at: datetime
    #: The ticket a „Nefunguje“ at the deployment filed.
    ticket: Optional[str] = None


def mark(
    db: Session,
    customer: Customer,
    project: Project,
    card_version: str,
    title: str,
    reason: Optional[str],
    user_id: UUID,
) -> UatProdMove:
    """Mark the card of *card_version* „Vyskúša sa v PROD“ with *reason*: only a card of the acceptance of the version
    on the customer's UAT whose group is „Mimo aplikácie“ (4) — the rule's, a person's, or the agent's a person
    confirmed — and only before the acceptance. Raises :class:`MoveRefused` before anything is written."""
    if deploy.covered_by_acceptance(db, customer.id, card_version):
        raise MoveRefused(ACCEPTED_ALREADY)
    card = _card(db, customer, project, card_version, title)
    if card.verdict.group != GROUP_OUTSIDE:
        raise MoveRefused(ONLY_OUTSIDE)
    if card.decided_by == BY_AGENT and not card.confirmed:
        raise MoveRefused(CONFIRM_FIRST)
    why = (reason or "").strip()
    if not why:
        raise MoveRefused(MOVE_WITHOUT_WHY)
    db.execute(
        insert(UatProdMove)
        .values(
            customer_id=customer.id,
            version_id=card.facts.version_id,
            item=card.facts.title,
            reason=why,
            moved_by=user_id,
        )
        .on_conflict_do_update(constraint="uq_uat_prod_moves_card", set_={"reason": why, "moved_by": user_id})
    )
    db.flush()
    return _row(db, customer.id, card.facts.version_id, card.facts.title)


def take_back(db: Session, customer: Customer, project: Project, card_version: str, title: str) -> None:
    """The card is tried in UAT again — before the acceptance only; afterwards the acceptance counted it out. Raises
    :class:`MoveRefused` before anything is written."""
    if deploy.covered_by_acceptance(db, customer.id, card_version):
        raise MoveRefused(ACCEPTED_ALREADY)
    version = _version(db, project, card_version)
    row = _row(db, customer.id, version.id, title) if version is not None else None
    if row is None:
        raise MoveRefused(NOT_MOVED)
    db.delete(row)
    db.flush()


def of_version(db: Session, customer_id: UUID, version: Version) -> list[Move]:
    """The cards of *version* marked „Vyskúša sa v PROD“ at the customer, who marked each and the ticket a „Nefunguje“
    at the deployment filed for it, the oldest mark first."""
    rows = db.execute(
        select(UatProdMove, User)
        .outerjoin(User, User.id == UatProdMove.moved_by)
        .where(UatProdMove.customer_id == customer_id, UatProdMove.version_id == version.id)
        .order_by(UatProdMove.created_at, UatProdMove.id)
    ).all()
    return [
        Move(
            item=row.item,
            reason=row.reason,
            moved_by=person_name(user),
            moved_at=row.created_at,
            ticket=_open_ticket(db, customer_id, version.id, row.item),
        )
        for row, user in rows
    ]


def file_broken(
    db: Session, customer: Customer, version: Version, item: str, note: Optional[str], user: User
) -> tuple[Optional[str], Optional[str]]:
    """A card marked „Vyskúša sa v PROD“ did not work at the deployment: its ticket „Nefunguje v PROD“ in the name of
    the Manažér who found it — the same way Tester files „Nefunguje v UAT“ — unless the card has one open. ``(the
    ticket's identifier, why there is none)``."""
    found = _open_ticket(db, customer.id, version.id, item)
    if found is not None:
        return found, None
    project = db.get(Project, customer.project_id)
    move = _row(db, customer.id, version.id, item)
    title, text = ticket_text(db, customer.name, version, item, note, move.reason if move is not None else None)
    try:
        ref = prepared_tickets.file(
            db,
            plane_tickets.gateway(),
            user,
            project,
            title=title,
            description=text,
            work_kind=TICKET_WORK_KIND,
            source="uat",
        )
    except PlaneError as exc:
        return None, TICKET_FAILED.format(why=exc)
    uat_tickets.link(
        db,
        project=project,
        ticket=ref,
        customer_id=customer.id,
        version_number=version.version_number,
        item=item,
        user=user,
        kind=TICKET_BROKEN,
    )
    return ref.identifier, None


def ticket_text(
    db: Session, customer: str, version: Version, item: str, note: Optional[str], reason: Optional[str]
) -> tuple[str, str]:
    """The name and text of the ticket „Nefunguje v PROD“ — the shape of „Nefunguje v UAT“, with the card's steps as its
    guide in the delivered code has them and why it was tried only in PROD."""
    project = db.get(Project, version.project_id)
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, version, repo)
    found = uat_guide.for_commit(repo, version.version_number, sha, earlier=version.graduated_from)
    section = (
        next((s for s in found.guide.sections if title_key(s.title) == title_key(item)), None)
        if found.source == uat_guide.GUIDE
        else None
    )
    lines = [f"V PROD u zákazníka {customer} vo verzii {version.version_number} nefunguje: {item}."]
    if section is not None and section.steps:
        lines += ["Kroky:", *(f"{i}. {step}" for i, step in enumerate(section.steps, 1))]
    if section is not None:
        lines += [f"Očakávané: {e}" for e in section.expected]
    if note and note.strip():
        lines.append(f"Čo sa stalo: {note.strip()}")
    if reason:
        lines.append(f"V UAT sa karta vyskúšať nedala — Manažér ju označil „Vyskúša sa v PROD“: {reason.rstrip('.')}.")
    lines.append("Zistené pri nasadení na PROD, na stránke PROD v časti „Skúšky pri nasadení“ v NEX Studio Visual.")
    lines.append("Oprav to tak, aby sa stalo očakávané.")
    return f"Nefunguje v PROD: {item}"[:255], "\n".join(lines)


def _card(db: Session, customer: Customer, project: Project, card_version: str, title: str):
    on_uat = deploy.current_version(db, customer.id, "uat")
    cards = uat_card_decisions.triage(db, customer, project, on_uat) if on_uat else []
    card = next(
        (c for c in cards if c.facts.version_number == card_version and title_key(c.facts.title) == title_key(title)),
        None,
    )
    if card is None:
        raise MoveRefused(uat_card_decisions.NO_SUCH_CARD)
    return card


def _version(db: Session, project: Project, number: str) -> Optional[Version]:
    return db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == number)
    ).scalar_one_or_none()


def _row(db: Session, customer_id: UUID, version_id: UUID, title: str) -> Optional[UatProdMove]:
    return next(
        (
            row
            for row in db.execute(
                select(UatProdMove).where(UatProdMove.customer_id == customer_id, UatProdMove.version_id == version_id)
            ).scalars()
            if title_key(row.item) == title_key(title)
        ),
        None,
    )


def _open_ticket(db: Session, customer_id: UUID, version_id: UUID, item: str) -> Optional[str]:
    """The card's open ticket „Nefunguje“ — the newest."""
    return (
        db.execute(
            select(UatTicket.plane_identifier)
            .where(
                UatTicket.customer_id == customer_id,
                UatTicket.version_id == version_id,
                UatTicket.item == item,
                UatTicket.kind == TICKET_BROKEN,
                UatTicket.followed_at.is_(None),
            )
            .order_by(UatTicket.created_at.desc(), UatTicket.id.desc())
        )
        .scalars()
        .first()
    )
