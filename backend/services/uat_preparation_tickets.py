"""One ticket „Chýba príprava v UAT“ per installation and version — it lists every card Tester UAT could not try for its
missing test data or file (DEV-1270).

30.12.2026 between 20:53 and 22:15 Tester UAT filed 123 tickets „Chýba príprava v UAT“ in DEV, one per card (DEV-1129
filed a ticket for every such card): 83 of them in Orthodox Register alone. The Director: „Súhlasím“ — one run files at
most one ticket, the 123 are replaced by summary tickets (:mod:`backend.services.uat_preparation_merge`).

The first card of a run without its preparation files the ticket; every later one — of the same run, or of a later run
while the ticket is open — joins it: a row per card with the same Plane ticket, and the ticket's text in Plane told anew
from those rows, every card with what it lacks (:func:`summary_text`). The text is what a fast fix gets (DEV-122), so it
is the text, not a comment, that lists the cards. A ticket is the version's on UAT whose run found its cards
(:attr:`UatTicket.tried_version_id`): a card carried from an earlier guide (DEV-995) joins the ticket of the version
tried, and keeps its own version where its record is. A card that turns green meanwhile is marked done in the list; once
every card is green, the follow closes the ticket (:func:`backend.services.uat_tickets.due`). A ticket put into a
version is that version's — its brief was taken when it was put in, so a card found later files a new ticket.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import TESTED, TICKET_PREPARATION, UatCheck, UatTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets, prepared_tickets, uat_checks, uat_guide, unfixed_tickets, version_tickets
from backend.services.plane_gateway import PlaneError, PlaneGateway, PlaneNotFound, TicketRef
from backend.services.uat_checks import SKUSAC

#: Where the ticket says it was founded from.
SOURCE = "uat"
TITLE = "Chýba príprava v UAT — {customer}, verzia {version}"
#: DEV-1331 — the preparation a card lacks: its data or a file, a state UAT cannot make, or Tester's own account that
#: cannot do it (:data:`backend.db.models.skusac.PREPARATION_REASONS`).
HEADER = (
    "V UAT u zákazníka {customer} vo verzii {version} Tester UAT nevyskúšal tieto karty — chýba im príprava: údaje či "
    "súbor, stav, ktorý UAT nevie navodiť, alebo konto Testera. Jeden tiket za inštaláciu a verziu: karta, ktorej "
    "príprava chýba, sa pridá sem."
)
HOW = (
    f"Čo pripraviť: v karte návodu priprav stav, ktorý obrazovky nevytvoria, riadkom „{uat_guide.PROGRAM_PREFIX} "
    f"{uat_guide.TEST_SET_DIR}/<meno>{uat_guide.PROGRAM_SUFFIX}“ (program skúšobnej sady, ktorý ho pripraví kódom "
    "aplikácie v backende inštalácie UAT); súbor, ktorý karta potrebuje, ulož do skúšobnej sady a pomenuj riadkom "
    f"„{uat_guide.FILE_PREFIX} {uat_guide.TEST_SET_DIR}/<meno súboru>“. Program, ktorý karta už menuje, treba doplniť "
    "alebo opraviť, aby pripravil, čo chýba. Rovnako program pripraví stav či konto Testera, ktoré karta potrebuje."
)
FOOTER = (
    "Zistil Tester UAT; jeho výsledky sú pri kartách na stránke UAT v NEX Studio Visual.\n"
    "Karta, ktorá v UAT prejde, sa v zozname označí ako hotová; keď budú zelené všetky karty, tiket sa uzavrie sám."
)
CARD = "{n}. Karta „{item}“"
CARD_DONE = "{n}. Karta „{item}“ — hotové, v UAT prešla."
#: DEV-1325 — a card a later version removed from its guide is done as well: its line says which version removed it.
CARD_REMOVED = "{n}. Karta „{item}“ — hotové: {removed}"
GUIDE = "Návod: {guide}"
CARRIED = " (karta zo sprievodcu verzie {origin})"
LACKS = "Čo chýba: {said}"
#: The card could not be added to the open ticket — Plane did not take the new text; the next run tries again.
JOIN_FAILED = "Kartu sa nepodarilo pridať do tiketu {identifier}: {why}"


def card_lacks(said: Optional[str], origin: str, tried: str, section: Optional[uat_guide.Section] = None) -> str:
    """The lines under a card in the ticket's text: the guide it is in (*origin*, the version whose guide it comes
    from; DEV-1119 — and that it was carried, when that is not the version *tried*), what Tester said it lacks (when its
    result is kept), and — from the card itself, when at hand — its test data, preparation, files and programs."""
    carried = CARRIED.format(origin=origin) if origin != tried else ""
    lines = [GUIDE.format(guide=uat_guide.relative_path(origin)) + carried]
    if said:
        lines.append(LACKS.format(said=said))
    if section is not None:
        if section.data:
            lines.append(f"Testovacie údaje karty: {section.data}")
        lines += [f"{uat_guide.PREPARATION_PREFIX} {line}" for line in section.preparation]
        lines += [f"{uat_guide.FILE_PREFIX} {path}" for path in section.files]
        lines += [f"{uat_guide.PROGRAM_PREFIX} {path}" for path in section.programs]
    return "\n".join(lines)


@dataclass(frozen=True)
class Entry:
    """A card in the ticket's list: its title, what it lacks, whether it is green already — DEV-1325: or removed from
    its guide by a later version (*removed* says which)."""

    item: str
    lacks: str
    done: bool = False
    removed: Optional[str] = None


def summary_text(customer: str, version: str, entries: list[Entry]) -> str:
    """The ticket's text: which installation and version, every card with what it lacks (a green one marked done), how
    to prepare it and when the ticket closes."""
    paragraphs = [HEADER.format(customer=customer, version=version)]
    for n, entry in enumerate(entries, 1):
        if entry.removed:
            paragraphs.append(CARD_REMOVED.format(n=n, item=entry.item, removed=entry.removed))
        elif entry.done:
            paragraphs.append(CARD_DONE.format(n=n, item=entry.item))
        else:
            paragraphs.append("\n".join(filter(None, [CARD.format(n=n, item=entry.item), entry.lacks])))
    paragraphs += [HOW, FOOTER]
    return "\n\n".join(paragraphs)


def with_card(entries: tuple[Entry, ...] | list[Entry], card: Entry) -> list[Entry]:
    """The list with *card* in it — in its place when it is listed already (it was green), else after the last."""
    if any(entry.item == card.item for entry in entries):
        return [card if entry.item == card.item else entry for entry in entries]
    return [*entries, card]


def title(customer: str, version: str) -> str:
    return TITLE.format(customer=customer, version=version)[:255]


@dataclass(frozen=True)
class Told:
    """What the ticket's text is told from — plain data, safe to hand to a thread."""

    customer: str
    version: str
    founder: str
    project: str
    entries: tuple[Entry, ...]

    def text(self, entries: Optional[list[Entry]] = None) -> str:
        return summary_text(self.customer, self.version, list(self.entries if entries is None else entries))


def rows_of(db: Session, issue_id: str) -> list[UatTicket]:
    return list(
        db.execute(
            select(UatTicket).where(UatTicket.plane_issue_id == issue_id).order_by(UatTicket.created_at, UatTicket.id)
        ).scalars()
    )


def told(db: Session, issue_id: str) -> Told:
    """The ticket's cards as the database has them now: a card is done once it was found green (its row followed) or
    its record is „Vyskúšané“ now — DEV-1325: or a later version removed it from its guide
    (:func:`uat_checks.removed_cards`), which its line says unless it is green."""
    rows = rows_of(db, issue_id)
    first = rows[0]
    customer = db.get(Customer, first.customer_id)
    project = db.get(Project, customer.project_id)
    version = db.get(Version, first.tried_version_id or first.version_id)
    green = {
        (check.version_id, check.item)
        for check in db.execute(
            select(UatCheck).where(
                UatCheck.customer_id == first.customer_id,
                UatCheck.item.in_([row.item for row in rows]),
                UatCheck.status == TESTED,
            )
        ).scalars()
    }
    by_version: dict[UUID, list[str]] = {}
    for row in rows:
        by_version.setdefault(row.version_id, []).append(row.item)
    removed = {
        (version_id, item): why
        for version_id, items in by_version.items()
        for item, why in uat_checks.removed_cards(db, first.customer_id, version_id, items).items()
    }
    founder = plane_tickets.person(db.get(User, first.filed_by) if first.filed_by else None)
    return Told(
        customer=customer.name,
        version=version.version_number,
        founder=founder,
        project=project.name,
        entries=tuple(
            _entry(row, (row.version_id, row.item) in green, removed.get((row.version_id, row.item))) for row in rows
        ),
    )


def _entry(row: UatTicket, green: bool, removed: Optional[str]) -> Entry:
    """A card's line — green says it passed even when a later version removed it since (DEV-1325)."""
    gone = None if green else removed
    return Entry(row.item, row.lacks or "", green or gone is not None or row.followed_at is not None, gone)


def retell(plane: PlaneGateway, issue_id: str, said: Told, entries: Optional[list[Entry]] = None) -> None:
    """The ticket's text told anew in Plane — the list of its cards as they stand (Plane, blocking)."""
    plane_tickets.retell(
        plane, issue_id, description=said.text(entries), founder=said.founder, source=SOURCE, project_name=said.project
    )


def open_ticket(db: Session, customer_id: UUID, tried_version_id: UUID) -> Optional[UatTicket]:
    """The first row of the open ticket „Chýba príprava v UAT“ of the version at the customer — ``None`` when there is
    none. A ticket put into a version is that version's (its brief is taken), so it takes no more cards."""
    rows = db.execute(
        select(UatTicket)
        .where(
            UatTicket.kind == TICKET_PREPARATION,
            UatTicket.customer_id == customer_id,
            UatTicket.tried_version_id == tried_version_id,
            UatTicket.followed_at.is_(None),
        )
        .order_by(UatTicket.created_at, UatTicket.id)
    ).scalars()
    return next((row for row in rows if version_tickets.of_issue(db, row.plane_issue_id) is None), None)


def settle(db: Session, issue_id: str) -> None:
    """A ticket gone from Plane, or closed there by a person: its cards are no longer listed in an open ticket — a card
    found without its preparation again files or joins another."""
    now = datetime.now(timezone.utc)
    for row in rows_of(db, issue_id):
        if row.followed_at is None:
            row.followed_at = now
    db.flush()


def link_card(
    db: Session,
    *,
    issue_id: str,
    identifier: str,
    customer_id: UUID,
    version_id: UUID,
    tried_version_id: UUID,
    item: str,
    lacks: str,
    filed_by: Optional[UUID],
) -> UatTicket:
    """A card's row in the ticket — or the card's row there already, listed again (it was green, now it lacks its
    preparation again)."""
    row = db.execute(
        select(UatTicket).where(UatTicket.plane_issue_id == issue_id, UatTicket.item == item)
    ).scalar_one_or_none()
    if row is None:
        row = UatTicket(
            customer_id=customer_id,
            version_id=version_id,
            item=item,
            plane_issue_id=issue_id,
            plane_identifier=identifier,
            filed_by=filed_by,
            kind=TICKET_PREPARATION,
            tried_version_id=tried_version_id,
            # The list keeps the order the cards came in — also of the cards of one transaction (the merge), whose
            # ``now()`` is one moment.
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
    row.version_id, row.lacks, row.followed_at = version_id, lacks, None
    db.flush()
    return row


def file(
    db: Session,
    plane: PlaneGateway,
    user: User,
    project: Project,
    *,
    customer: str,
    version: str,
    entries: list[Entry],
    work_kind: str,
) -> TicketRef:
    """File the ticket of the version at the customer, listing *entries*, in the name of *user* — the same way as every
    ticket the cockpit prepares (:func:`prepared_tickets.file`). Raises :class:`PlaneError`."""
    return prepared_tickets.file(
        db,
        plane,
        user,
        project,
        title=title(customer, version),
        description=summary_text(customer, version, entries),
        work_kind=work_kind,
        source=SOURCE,
    )


def card_ticket(db: Session, customer_id: UUID, version_id: UUID, item: str) -> Optional[UatTicket]:
    """The card's row in an open ticket „Chýba príprava v UAT“ — the newest, so a card merged into a summary names it
    while its old ticket is still being closed."""
    return (
        db.execute(
            select(UatTicket)
            .where(
                UatTicket.kind == TICKET_PREPARATION,
                UatTicket.customer_id == customer_id,
                UatTicket.version_id == version_id,
                UatTicket.item == item,
                UatTicket.followed_at.is_(None),
            )
            .order_by(UatTicket.created_at.desc(), UatTicket.id.desc())
        )
        .scalars()
        .first()
    )


def add(
    db: Session,
    run: SkusacRun,
    result: SkusacResult,
    section: uat_guide.Section,
    version: Version,
    *,
    work_kind: str,
    nobody: str,
) -> None:
    """The card *result* of *run* lacks its preparation: it is listed in the open ticket of the run's version at the
    customer — joined to it, or the ticket is filed when there is none, in the name of the Manažér who started the run
    (*nobody*: the sentence when the run has none). *version* is the card's own (DEV-995). The card's result names the
    ticket (``result.ticket``), or says why there is none (``result.ticket_error``)."""
    listed_already = card_ticket(db, run.customer_id, version.id, result.item)
    if listed_already is not None and unfixed_tickets.closed_by_prod(db, listed_already.plane_issue_id):
        # DEV-1291: a PROD deploy closed the ticket — it lists the card no more; the card joins or files another.
        settle(db, listed_already.plane_issue_id)
        listed_already = None
    if listed_already is not None:
        # DEV-1291: the card still lacks its preparation — a finished version that was to prepare it did not.
        unfixed_tickets.release(
            db,
            issue_id=listed_already.plane_issue_id,
            identifier=listed_already.plane_identifier,
            customer_id=run.customer_id,
            tried_version_id=run.version_id,
            item=result.item,
            kind=TICKET_PREPARATION,
            found_by=SKUSAC,
        )
        result.ticket = listed_already.plane_identifier
        return
    customer = db.get(Customer, run.customer_id)
    project = db.get(Project, customer.project_id)
    tried = db.get(Version, run.version_id)
    lacks = card_lacks(result.said, version.version_number, tried.version_number, section)
    plane = plane_tickets.gateway()
    listed = open_ticket(db, customer.id, tried.id)
    if listed is not None:
        try:
            if not version_tickets.closed_in_plane(plane, listed.plane_issue_id, {}):
                said = told(db, listed.plane_issue_id)
                retell(plane, listed.plane_issue_id, said, with_card(said.entries, Entry(result.item, lacks)))
                link_card(
                    db,
                    issue_id=listed.plane_issue_id,
                    identifier=listed.plane_identifier,
                    customer_id=customer.id,
                    version_id=version.id,
                    tried_version_id=tried.id,
                    item=result.item,
                    lacks=lacks,
                    filed_by=run.started_by,
                )
                result.ticket = listed.plane_identifier
                return
            settle(db, listed.plane_issue_id)
        except PlaneNotFound:
            settle(db, listed.plane_issue_id)
        except PlaneError as exc:
            result.ticket_error = JOIN_FAILED.format(identifier=listed.plane_identifier, why=exc)
            return
    user = db.get(User, run.started_by) if run.started_by is not None else None
    if user is None:
        result.ticket_error = nobody
        return
    try:
        ref = file(
            db,
            plane,
            user,
            project,
            customer=customer.name,
            version=tried.version_number,
            entries=[Entry(result.item, lacks)],
            work_kind=work_kind,
        )
    except PlaneError as exc:
        result.ticket_error = f"Tiket sa nepodarilo založiť: {exc}"
        return
    link_card(
        db,
        issue_id=ref.id,
        identifier=ref.identifier,
        customer_id=customer.id,
        version_id=version.id,
        tried_version_id=tried.id,
        item=result.item,
        lacks=lacks,
        filed_by=user.id,
    )
    result.ticket = ref.identifier
