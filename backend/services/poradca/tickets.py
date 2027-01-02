"""A ticket in Plane from a Poradca answer — Poradca proposes, a person's click founds it (DEV-119).

Director 14.10.2026: „Chcel by som aby poradca vedel zakladať do plane tiket na dve veci, buď nejaký problém s NSV,
ten tiket potom budeš riešiť ty, alebo pre konkrétny projekt, ktorý robí a čo pojde do nasledujúcej verzie, alebo do
rýchlej opravy.“ The same pattern as the Zásobník: Poradca changes nothing, the answer carries a block
(:func:`handoff.ticket_proposal`) and a person founds the ticket after a preview he may edit.

* A problem of the cockpit (``nsv``) goes to the module NEX Studio Visual of the DEV register; Andros Dedo works on it
  and is responsible. The cockpit adds what Dedo needs to start: the project, the version, where its build stands
  and the way back to the conversation.
* Work on the project (``project``) goes to the project's module with its work kind and a proposal — the next
  version or a fast fix. Only a proposal: the ticket creates and starts no version (DEV-29).
* DEV-571: work on ANOTHER project of the cockpit (``projekt="<slug>"``) goes to that project's module. When the build
  of this conversation stands on its question, the ticket names the build and the build waits on it
  (:mod:`backend.services.project_wait`) — until that project's version with the ticket is done.

Before founding, the preview names similar open tickets of the module, so the same thing is not filed twice; a second
click returns the ticket the first one founded.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.poradca import AUTHOR_PORADCA, DONE, PoradcaConversation, PoradcaMessage
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import action_labels, plane_responsible, plane_tickets, project_wait
from backend.services.plane_gateway import PlaneGateway
from backend.services.poradca.handoff import (
    HandoffRefused,
    TicketProposal,
    ticket_proposal,
    withheld,
)

#: The DEV module of the cockpit itself; who solves its problems is the setting ``cockpit_doer`` (DEV-1331).
COCKPIT_MODULE = "NEX Studio Visual"
#: The proposal a project ticket carries — the Director decides; the ticket starts nothing.
WAY_WORDS = {"version": "do ďalšej verzie", "fast_fix": "do rýchlej opravy"}
WAY_MISSING = "Vyber, či tiket navrhuješ do ďalšej verzie, alebo do rýchlej opravy."
SIMILAR_MAX = 5
_WORD = re.compile(r"\w{4,}")


@dataclass(frozen=True)
class SimilarTicket:
    identifier: str
    title: str
    state: str
    url: str


@dataclass(frozen=True)
class Draft:
    kind: str
    title: str
    description: str
    ticket_type: str
    work_kind: Optional[str]
    way: Optional[str]
    responsible_options: list[str]
    responsible: Optional[str]
    context: list[str] = field(default_factory=list)
    similar: list[SimilarTicket] = field(default_factory=list)
    plane_identifier: Optional[str] = None
    plane_url: Optional[str] = None
    #: DEV-571 — the other project of the cockpit the ticket goes to; ``None`` for the conversation's own project.
    target_project: Optional[str] = None


#: DEV-571 — a ticket for a project the cockpit does not lead (or archived).
UNKNOWN_PROJECT = "Projekt „{slug}“ NEX Studio Visual nevedie — tiket preň sa založiť nedá."
#: DEV-571 — the line the preview adds when the build will wait on the ticket.
BUILD_WILL_WAIT = (
    "Stavba {project} {version} bude čakať, kým bude verzia projektu {target} s týmto tiketom hotová; potom pokračuje."
)


def proposal_of(message: PoradcaMessage) -> TicketProposal:
    """The ticket the answer proposes — else the sentence why there is none."""
    if message.author != AUTHOR_PORADCA or message.status != DONE:
        raise HandoffRefused("Tiket sa dá založiť len z hotovej odpovede Poradcu.")
    why = withheld(message.content)
    if why:
        raise HandoffRefused(why)
    proposal = ticket_proposal(message.content)
    if proposal is None:
        raise HandoffRefused("V tejto odpovedi nie je návrh tiketu.")
    return proposal


#: DEV-318 — a new idea has no project: only a problem of the cockpit can be filed from it.
IDEA_HAS_NO_PROJECT = (
    "Rozhovor s Projektantom ešte nemá projekt — tiket na prácu v projekte sa dá založiť až v projekte. "
    "Z Projektanta ide len tiket na NEX Studio Visual."
)


def _conversation_and_project(
    db: Session, message: PoradcaMessage, *, project_needed: bool
) -> tuple[PoradcaConversation, Optional[Project]]:
    conversation = db.get(PoradcaConversation, message.conversation_id)
    if conversation is not None and conversation.project_id is None and conversation.idea_id is not None:
        if project_needed:
            raise HandoffRefused(IDEA_HAS_NO_PROJECT)
        return conversation, None
    project = db.get(Project, conversation.project_id) if conversation else None
    if project is None:
        raise HandoffRefused("Projekt rozhovoru už neexistuje.")
    return conversation, project


def _target_project(db: Session, project: Project, proposal: TicketProposal) -> Project:
    """DEV-571 — the project the ticket goes to: another project of the cockpit Poradca named, else the own one."""
    slug = proposal.project_slug
    if not slug or slug == project.slug:
        return project
    target = db.execute(select(Project).where(Project.slug == slug)).scalar_one_or_none()
    if target is None or target.status == "archived":
        raise HandoffRefused(UNKNOWN_PROJECT.format(slug=slug))
    return target


def _conversation_version(message: PoradcaMessage, conversation: Optional[PoradcaConversation]):
    return message.version_id or (conversation.version_id if conversation is not None else None)


def waiting_build(db: Session, message: PoradcaMessage) -> Optional[uuid.UUID]:
    """DEV-571 — the version of the build a ticket founded from ``message`` would leave waiting, for the route that
    founds it; ``None`` when none would."""
    proposal = ticket_proposal(message.content)
    if proposal is None or proposal.kind != "project" or not proposal.project_slug:
        return None
    conversation = db.get(PoradcaConversation, message.conversation_id)
    version_id = _conversation_version(message, conversation)
    return version_id if project_wait.would_wait(db, version_id) is not None else None


def context_lines(
    db: Session, message: PoradcaMessage, conversation: PoradcaConversation, project: Optional[Project]
) -> list[str]:
    """What Andros Dedo needs to start on a problem of the cockpit — read now, never taken from the browser."""
    if project is None:  # DEV-318 — met in a new idea, before any project exists
        where = (
            settings.app_public_url.rstrip("/") + f"/projektant/{conversation.idea_id}"
            if settings.app_public_url
            else ""
        )
        return [
            f"Rozhovor s Projektantom: „{conversation.title}“ (projekt zatiaľ neexistuje)",
            f"Rozhovor v NEX Studio Visual: {where}" if where else "Rozhovor v NEX Studio Visual: v Projektantovi",
        ]
    lines = [f"Projekt: {project.name}"]
    version_id = message.version_id or conversation.version_id
    version = db.get(Version, version_id) if version_id else None
    if version is None:
        lines.append("Verzia: rozhovor je o celom projekte")
    else:
        lines.append(f"Verzia: v{version.version_number}")
        state = db.execute(select(PipelineState).where(PipelineState.version_id == version.id)).scalar_one_or_none()
        if state is None:
            lines.append("Stavba: ešte nezačala")
        else:
            reason = f", dôvod zastavenia {state.block_reason}" if state.block_reason else ""
            lines.append(f"Stavba: fáza {state.current_stage}, stav {state.status}{reason}")
            # DEV-376: the sentence with its buttons named as the Manažér sees them.
            sentence = action_labels.state_sentence(db, state)
            if sentence:
                lines.append(f"Čo ďalej podľa NEX Studio Visual: {sentence}")
    if settings.app_public_url:
        lines.append(f"Rozhovor Poradcu: {settings.app_public_url.rstrip('/')}/poradca?c={conversation.id}")
    else:
        lines.append(f"Rozhovor Poradcu: „{conversation.title}“")
    return lines


#: DEV-388 — Slovak endings the search sets aside, longest first (on words without diacritics): „šablóne“, „šablóna“ and
#: „šablónach“ are one word to it. 15.11.2026 Poradca asked „meno v šablóne projektov“ and missed DEV-372 „šablóna
#: projektov“; the preview of „Založiť tiket“ runs the same search.
_ENDINGS = ("ami", "ach", "ych", "ymi", "eho", "emu", "ovi", "om", "ov", "ou", "ej", "ia", "ie", "iu", "im") + tuple(
    "aeiouy"
)
#: A stem keeps at least this many letters — „meno“ is „men“, never „me“.
_STEM_MIN = 3


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).casefold()


def _stem(word: str) -> str:
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= _STEM_MIN:
            return word[: -len(ending)]
    return word


def _words(text: str) -> set[str]:
    """The stems of a title's words — compared, so a word meets itself in any of its Slovak forms (DEV-388)."""
    return {_stem(word) for word in _WORD.findall(_plain(text))}


def similar_tickets(
    plane: PlaneGateway, module: Optional[dict], title: str, *, closed_too: bool = False
) -> list[SimilarTicket]:
    """Tickets of the module whose titles share the title's words (two, or all of a shorter title) — open ones, and with
    ``closed_too`` also the done and the cancelled (DEV-374: Poradca asks before it proposes or reminds a ticket)."""
    wanted = _words(title)
    if module is None or not wanted:
        return []
    issues = plane.module_tickets(module["id"])
    states = plane.state_names()  # DEV-1384: after the tickets — a column they name and the kept ones lack is read anew
    found: list[tuple[int, int, SimilarTicket]] = []
    for issue in issues:
        state, group = states.get(issue.get("state"), ("", ""))
        common = wanted & _words(issue.get("name", ""))
        if (group in plane_tickets.CLOSED_GROUPS and not closed_too) or len(common) < min(2, len(wanted)):
            continue
        ticket = SimilarTicket(
            plane_tickets.identifier(plane, issue), issue.get("name", ""), state, plane.ticket_url(issue)
        )
        found.append((len(common), int(issue.get("sequence_id") or 0), ticket))
    # More words in common first; among equals the newer ticket — the order Plane lists them in decides nothing
    # (DEV-388: „meno v šablóne projektov“ matched thirteen tickets on two words and DEV-372, the newest, came last).
    found.sort(key=lambda row: (-row[0], -row[1]))
    return [ticket for _, _, ticket in found[:SIMILAR_MAX]]


def cockpit_similar(plane: PlaneGateway, title: str) -> list[SimilarTicket]:
    """DEV-374 — the cockpit's own tickets (module NEX Studio Visual) that resemble ``title``, open and closed: what
    Poradca checks before it proposes or reminds a ticket of the cockpit — the same search as the preview's."""
    return similar_tickets(plane, plane.find_module(None, COCKPIT_MODULE), title, closed_too=True)


def draft(db: Session, plane: PlaneGateway, message: PoradcaMessage, user: Optional[User]) -> Draft:
    """What „Založiť tiket" offers — or the ticket that exists, without asking Plane anything."""
    if message.plane_issue_id:
        proposal = ticket_proposal(message.content)
        return Draft(
            kind=proposal.kind if proposal else "project",
            title=proposal.title if proposal else "",
            description="",
            ticket_type="Task",
            work_kind=None,
            way=None,
            responsible_options=[],
            responsible=None,
            plane_identifier=message.plane_identifier,
            plane_url=message.plane_url,
        )
    proposal = proposal_of(message)
    conversation, project = _conversation_and_project(db, message, project_needed=proposal.kind != "nsv")
    if proposal.kind == "nsv":
        module = plane.find_module(None, COCKPIT_MODULE)
        return Draft(
            kind="nsv",
            title=proposal.title,
            description=proposal.description,
            ticket_type="Bug",
            work_kind=None,
            way=None,
            responsible_options=[settings.cockpit_doer],
            responsible=settings.cockpit_doer,
            context=context_lines(db, message, conversation, project),
            similar=similar_tickets(plane, module, proposal.title),
        )
    target = _target_project(db, project, proposal)
    module = plane.find_module(target.plane_module_id, target.name)
    people = plane_responsible.responsible_people(plane)
    context: list[str] = []
    if target.id != project.id:
        waiting = project_wait.would_wait(db, _conversation_version(message, conversation))
        version = db.get(Version, waiting.version_id) if waiting is not None else None
        if version is not None:
            context.append(
                BUILD_WILL_WAIT.format(project=project.name, version=version.version_number, target=target.name)
            )
    return Draft(
        kind="project",
        title=proposal.title,
        description=proposal.description,
        ticket_type="Bug" if proposal.work_kind == "fix" else "Task",
        work_kind=proposal.work_kind,
        way=proposal.way,
        responsible_options=people,
        responsible=plane_responsible.responsible_of(user, people),
        context=context,
        similar=similar_tickets(plane, module, proposal.title),
        target_project=target.name if target.id != project.id else None,
    )


def found(
    db: Session,
    plane: PlaneGateway,
    message_id,
    user: Optional[User],
    *,
    title: str,
    description: str,
    ticket_type: str,
    work_kind: Optional[str],
    way: Optional[str],
    responsible: Optional[str],
) -> tuple[PoradcaMessage, bool]:
    """Found the proposed ticket once; returns ``(message, founded_now)``.

    The answer's row stays locked while Plane is asked, so a second click waits and then finds the ticket.
    """
    message = db.execute(
        select(PoradcaMessage)
        .where(PoradcaMessage.id == message_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if message is None:
        raise HandoffRefused("Správa sa nenašla.")
    if message.plane_issue_id:
        return message, False
    proposal = proposal_of(message)
    conversation, project = _conversation_and_project(db, message, project_needed=proposal.kind != "nsv")
    labels = (f"{plane_responsible.TICKET_TYPE_GROUP}: {ticket_type}",)
    if proposal.kind == "nsv":
        context = "\n".join(f"- {line}" for line in context_lines(db, message, conversation, project))
        ref = plane_tickets.file_ticket(
            db,
            plane,
            project=project,
            user=user,
            source="poradca",
            title=title,
            description=f"{description.strip()}\n\nKontext z NEX Studio Visual:\n{context}",
            labels=(*labels, f"{plane_responsible.RESPONSIBLE_GROUP}: {settings.cockpit_doer}"),
            doer=settings.cockpit_doer,
            module_name=COCKPIT_MODULE,
        )
    else:
        if work_kind not in plane_tickets.WORK_KIND_LABELS:
            raise ValueError(plane_tickets.WORK_KIND_MISSING)
        if way not in WAY_WORDS:
            raise ValueError(WAY_MISSING)
        if responsible not in plane_responsible.responsible_people(plane):
            raise ValueError(f"„{responsible}“ v skupine „{plane_responsible.RESPONSIBLE_GROUP}“ evidencie DEV nie je.")
        # DEV-571: a ticket for another project of the cockpit — and the build that stands on it waits on it.
        target = _target_project(db, project, proposal)
        waiting = (
            project_wait.would_wait(db, _conversation_version(message, conversation))
            if target.id != project.id
            else None
        )
        ref = plane_tickets.file_ticket(
            db,
            plane,
            project=target,
            user=user,
            source="poradca",
            title=title,
            description=(
                project_wait.ticket_text(db, waiting, target, description, way)
                if waiting is not None
                else f"{description.strip()}\n\nNávrh: {WAY_WORDS[way]}. O verzii rozhoduje Manažér — tiket ju "
                "nezakladá ani nespúšťa."
            ),
            labels=(*labels, f"{plane_responsible.RESPONSIBLE_GROUP}: {responsible}"),
            doer=responsible,
            work_kind=work_kind,
        )
        if waiting is not None:
            project_wait.after_poradca_ticket(db, waiting, target, message, proposal, ref)
    message.plane_issue_id, message.plane_identifier, message.plane_url = ref.id, ref.identifier, ref.url
    db.flush()
    return message, True
