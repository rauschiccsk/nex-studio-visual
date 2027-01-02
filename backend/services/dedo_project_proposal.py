"""Zadanie od Deda pre prácu, ktorá sa ešte nezačala (ICCINT-152).

Dvojička k :mod:`backend.services.dedo_message`, ktorá to isté robí pre BEŽIACU stavbu. Rozdiel je
jediný a je to celý dôvod existencie tohto modulu: tu stavba neexistuje, takže sa návrh pripína na
projekt. Všetko ostatné je zámerne rovnaké — Dedo píše, Manažér rozhoduje, doručenie je jeho klik.

⚠️ **Návrh sám nikdy nič nespustí.** Táto služba text uloží a archivuje; verziu zakladá až obsluha na
strane Manažéra, pod JEHO účtom, cez tú istú cestu, akú by klikol sám.
"""

from __future__ import annotations

import uuid
from typing import Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.dedo_proposal import (
    PROJECT_PROPOSAL_ACTIONS,
    PROPOSED,
    REJECTED,
    SENT,
    SUPERSEDED,
    DedoProjectProposal,
)
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import dedo_message, plane_followups, plane_tickets, version_tickets
from backend.services.plane_gateway import PlaneError, PlaneGateway

#: Ľudské zdôvodnenie odmietnutia, keď Manažér koná nad návrhom, ktorý už neplatí. Kľúč je stav, do
#: ktorého sa medzičasom dostal — text musí povedať, ČO sa stalo, nie že „to nejde".
GONE_REASON = {
    SENT: "Tento návrh už bol odoslaný — vznikla z neho verzia.",
    REJECTED: "Tento návrh bol medzitým zamietnutý.",
    SUPERSEDED: "Dedo medzitým napísal novší návrh; tento už neplatí.",
}


class ProposalError(ValueError):
    """Návrh sa nedá zapísať alebo sa oň nedá oprieť — 409 na okraji."""


class ProposalNotFound(LookupError):
    """Taký návrh v tomto projekte nie je — 404 na okraji."""


def open_for_project(db: Session, project_id: uuid.UUID) -> Optional[DedoProjectProposal]:
    """Návrh, ktorý čaká na Manažéra; ``None``, keď žiadny.

    Otvorený je najviac jeden a drží to jedinečný index v databáze, nie poradie príkazov tu.
    """
    return db.execute(
        select(DedoProjectProposal).where(
            DedoProjectProposal.project_id == project_id,
            DedoProjectProposal.status == PROPOSED,
        )
    ).scalar_one_or_none()


def for_decision(db: Session, project_id: uuid.UUID, proposal_id: uuid.UUID) -> DedoProjectProposal:
    """Návrh, o ktorom Manažér KLIKOL — hľadá sa podľa identifikátora, nie ako „ten otvorený".

    ⚠️ Rozdiel nie je kozmetický. Keby sa klik vyhodnocoval proti „čo je otvorené teraz", Dedov novší
    návrh podaný medzi zobrazením a kliknutím by sa odoslal namiesto toho, ktorý mal Manažér pred
    očami — a on by sa to nedozvedel.
    """
    row = db.execute(
        select(DedoProjectProposal).where(
            DedoProjectProposal.id == proposal_id,
            DedoProjectProposal.project_id == project_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ProposalNotFound(f"Návrh {proposal_id} v tomto projekte nie je")
    if row.status != PROPOSED:
        raise ProposalError(GONE_REASON.get(row.status, "Tento návrh už neplatí."))
    return row


def record(
    db: Session,
    *,
    project_id: uuid.UUID,
    content: str,
    proposed_action: str,
    proposed_version_number: Optional[str] = None,
    tickets: Sequence[dict] = (),
) -> DedoProjectProposal:
    """Zapíš Dedov návrh. Starší otvorený návrh sa archivuje ako ``superseded``.

    Archivuje sa, nie zamieta: Dedo, ktorý znovu premeral a napísal presnejšie zadanie, je bežný
    prípad — a záznam nesmie tvrdiť, že Manažér rozhodol o niečom, čo nikdy nevidel.
    """
    text = (content or "").strip()
    if not text:
        raise ProposalError("Návrh bez textu nie je návrh")
    if proposed_action == "fast_fix":
        raise ProposalError(dedo_message.FAST_FIX_IS_A_TICKET)
    if proposed_action not in PROJECT_PROPOSAL_ACTIONS:
        raise ProposalError(f"Neznáme sloveso {proposed_action!r}; poznám: {', '.join(PROJECT_PROPOSAL_ACTIONS)}")
    if db.get(Project, project_id) is None:
        raise ProposalNotFound(f"Projekt {project_id} neexistuje")

    predosly = open_for_project(db, project_id)
    if predosly is not None:
        predosly.status = SUPERSEDED
        db.flush()

    row = DedoProjectProposal(
        project_id=project_id,
        content=text,
        proposed_action=proposed_action,
        proposed_version_number=(proposed_version_number or "").strip() or None,
        tickets=list(tickets),
        status=PROPOSED,
    )
    db.add(row)
    db.flush()
    return row


def founding_number(db: Session, proposal: DedoProjectProposal) -> Optional[str]:
    """The number a ``new_version`` brief founds its version with unless the Manažér changes it (DEV-149) — Dedo's
    proposed number, else the first version that has not started yet (DEV-206: the brief fills it), else the cockpit's
    suggestion. ``None`` for a fast fix: its number follows the fix rule."""
    if proposal.proposed_action != "new_version":
        return None
    from backend.services import version as version_service

    if proposal.proposed_version_number:
        return proposal.proposed_version_number
    unstarted = version_service.unstarted_versions(db, proposal.project_id)
    if unstarted:
        return unstarted[0].version_number
    return version_service.suggest_next_version_number(db, proposal.project_id)


def unstarted_numbers(db: Session, proposal: DedoProjectProposal) -> list[str]:
    """DEV-206 — the numbers a ``new_version`` brief fills rather than founds, so the screen says which it does."""
    if proposal.proposed_action != "new_version":
        return []
    from backend.services import version as version_service

    return [v.version_number for v in version_service.unstarted_versions(db, proposal.project_id)]


def mark_sent(
    db: Session,
    proposal: DedoProjectProposal,
    *,
    user_id: uuid.UUID,
    version_id: uuid.UUID,
) -> None:
    """Manažér návrh poslal ďalej — a toto je verzia, ktorá z neho vznikla."""
    proposal.status = SENT
    proposal.resolved_by = user_id
    proposal.version_id = version_id
    db.flush()


def mark_rejected(db: Session, proposal: DedoProjectProposal, *, user_id: uuid.UUID) -> None:
    """Manažér návrh zamietol. Nevzniká z neho nič a Dedo sa o tom dozvie z toho, že zmizol."""
    proposal.status = REJECTED
    proposal.resolved_by = user_id
    db.flush()


# ── DEV-623: the brief carries the DEV tickets it was written from ────────────────────────────────────────────────


def brief_tickets(db: Session, plane: PlaneGateway, project_id: uuid.UUID, identifiers: Sequence[str]) -> list[dict]:
    """The DEV tickets of Dedo's brief as Plane has them — each a ticket of the project's module that no version and
    no fast fix solves yet; else :class:`ProposalError` with the sentence — Plane's own when it did not answer, or
    the ticket is not there. Their text is read at the founding (:func:`brief_ticket_texts`), the freshest one."""
    project = db.get(Project, project_id)
    if project is None:
        raise ProposalNotFound(f"Projekt {project_id} neexistuje")
    found: list[dict] = []
    for identifier in dict.fromkeys(i.strip().upper() for i in identifiers if i.strip()):
        try:
            issue, _comments = plane.ticket_by_identifier(identifier)
            ticket = plane_tickets.find_project_ticket(plane, project.plane_module_id, project.name, issue["id"])
            ref = {
                "issue_id": ticket["id"],
                "identifier": plane_tickets.identifier(plane, ticket),
                "url": plane.ticket_url(ticket),
                "title": (ticket.get("name") or "Tiket z Plane")[:500],
            }
        except (ValueError, PlaneError) as exc:
            raise ProposalError(f"Tiket {identifier}: {exc}") from exc
        taken = version_tickets.of_issue(db, ref["issue_id"])
        if taken is not None:
            version = db.get(Version, taken.version_id)
            raise ProposalError(
                f"Tiket {ref['identifier']} už rieši verzia v{version.version_number if version else '?'} — "
                "zadanie s ním by ho riešilo druhý raz."
            )
        fix = plane_tickets.fix_of_ticket(db, project_id, ref["issue_id"])
        if fix is not None:
            raise ProposalError(f"Z tiketu {ref['identifier']} už je spustená rýchla oprava v{fix.version_number}.")
        found.append(ref)
    return found


def brief_ticket_texts(plane_factory, module_id: Optional[str], project_name: str, tickets: Sequence[dict]) -> dict:
    """DEV-736 — the text of each ticket of the brief, read from Plane at the founding the same way as for a ticket the
    Manažér puts in (:func:`version_tickets.project_ticket`): ``{issue_id: text}``. Plane is asked only when the brief
    has tickets. Raises :class:`ProposalError` with the sentence when a ticket cannot be read — the version is then not
    founded at all, never without the content the Staviteľ works from. Blocking (Plane)."""
    if not tickets:
        return {}
    plane = plane_factory()
    texts: dict[str, str] = {}
    for ref in tickets:
        try:
            _issue, texts[ref["issue_id"]] = version_tickets.project_ticket(
                plane, module_id, project_name, ref["issue_id"]
            )
        except (ValueError, PlaneError) as exc:
            raise ProposalError(
                f"Tiket {ref['identifier']} sa z Plane nedá prečítať: {exc} Verzia sa nezaložila — Staviteľ by "
                "nedostal jeho obsah. Zadanie ostáva, založenie môžeš zopakovať."
            ) from exc
    return texts


def put_tickets_in(
    db: Session, proposal: DedoProjectProposal, version: Version, user: User, texts: dict
) -> tuple[list, list[str]]:
    """The brief's tickets go into the version founded from it, each with its text read at the founding (*texts*,
    :func:`brief_ticket_texts`) — ``(the links made, sentences of those that could not go in)``. Database only; Plane
    follows apart (:func:`follow_put_in`). A ticket the Manažér put into another version meanwhile stays there — the
    sentence says so and the version is founded all the same."""
    made: list[VersionTicket] = []
    warnings: list[str] = []
    for ref in proposal.tickets or []:
        taken = version_tickets.of_issue(db, ref["issue_id"])
        if taken is not None and taken.version_id == version.id:
            continue
        if taken is not None:
            other = db.get(Version, taken.version_id)
            warnings.append(
                f"Tiket {ref['identifier']} sa do verzie {version.version_number} nezaradil: medzitým ho rieši verzia "
                f"v{other.version_number if other else '?'}."
            )
            continue
        link = VersionTicket(
            version_id=version.id,
            plane_issue_id=ref["issue_id"],
            plane_identifier=ref["identifier"],
            plane_url=ref.get("url"),
            title=ref["title"],
            text=texts[ref["issue_id"]],
            added_by=user.id,
        )
        db.add(link)
        made.append(link)
    if made:
        db.flush()
    return made, warnings


def follow_put_in(
    plane_factory,
    tickets: Sequence[tuple[str, str]],
    *,
    version: str,
    project: str,
    who: str,
    label: str,
    held: frozenset[str] = frozenset(),
) -> tuple[list[str], list[tuple[str, str, list[dict]]]]:
    """Each ticket ``(issue_id, identifier)`` just put into the version moves to In Progress with the comment the
    Plane tikety tab writes and carries the version's ``label`` (DEV-935) — ``(the sentences of those Plane did not
    take, the steps Plane refused for its load)``; the link stays. DEV-1384: the caller keeps what Plane refused for
    its load and the Plane-follow loop finishes it; *held* — the tickets with steps kept already. Blocking (Plane)."""
    if not tickets:
        return [], []
    try:
        plane = plane_factory()
    except PlaneError as exc:
        return [f"Tikety verzie {version} sa v Plane neposunuli: {exc}"], []
    warnings: list[str] = []
    left: list[tuple[str, str, list[dict]]] = []
    for issue_id, identifier in tickets:
        moves = version_tickets.steps("assigned", carry=label, version=version, project=project, who=who)
        if issue_id in held:
            left.append((issue_id, identifier, moves))
            continue
        out = plane_followups.run(plane, issue_id, identifier, moves, moved=version_tickets.moved_failed(identifier))
        warnings += out.said
        if out.left:
            left.append((issue_id, identifier, out.left))
    return warnings, left
