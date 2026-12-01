"""A build that stands on another project of the cockpit (DEV-571) — the ticket for that project, the wait seen on both
sides, and the build going on once that project delivered.

Director 01.12.2026 — NEX Finance 0.1.0 stopped in Programovanie because the description of NEX DualBook's interface
lacked the fields of four of its endpoints: „Vznikol problém, že treba doplniť niečo di projektu NEX DualBook. Ako
budeme riešiť takéto prípady?“ On the proposal: „Áno súhlasím, presne takú predstavu som mal aj ja.“ The cockpit could
read the other project's documentation (DEV-413) and Poradca could propose a ticket for the build's own project
(DEV-119); nothing tied the two builds together.

The way, end to end:

* Poradca's answer to the Staviteľ's question carries ``<tiket-projektu projekt="<slug>">`` naming another project of
  the cockpit (:func:`for_other_project`). In the agreement the build stops on ``other_project`` with the ticket
  prepared (:func:`stop_for_the_other_project`); without it, „Založiť tiket“ under Poradca's answer founds the ticket
  and the build waits at once (:func:`after_poradca_ticket`).
* One click of the Manažér („Požiadať <projekt> o doplnenie“, :func:`found_ticket`) files it in the other project's
  module with the waiting build named in it. The other project's Plane tikety tab names the build that waits on the
  ticket (:func:`waited_by`); the strip Rozpracované names the project the build waits on (:func:`waits_on`).
* The Manažér puts the ticket into a version of that project as any other (DEV-492). Once that version is done,
  :func:`settle` says so in the waiting build; with the agreement the build goes on by itself, without it the
  Manažér presses „Pokračovať“ (:func:`resume`). The Staviteľ gets it as the answer to his question.
* The Manažér keeps the decision: answering the question himself ends the wait (:func:`drop`).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.db.models.project_wait import DELIVERED, DROPPED, OPEN, PROPOSED, RESUMED, WAITING, ProjectWait
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import action_labels

logger = logging.getLogger(__name__)

#: The reason the build is blocked while it stands on another project.
BLOCK_REASON = "other_project"
#: The button that founds the prepared ticket — „Požiadať <projekt> o doplnenie“: „Založiť“ is the verb of other buttons
#: of the cockpit (Poradca's „Založiť tiket“, „Založiť projekt“).
FILE_ACTION = "poziadat_projekt"
#: Its name when the project is not known (the plain list of names, :data:`action_labels.BASE`).
FILE_LABEL = action_labels.BASE[FILE_ACTION]
#: Its name for the project the build waits on.
FILE_LABEL_FOR = "Požiadať {project} o doplnenie"
#: The work kind and the way when Poradca named none — the Manažér decides the version on the Plane tikety tab anyway.
DEFAULT_WORK_KIND = "change"
DEFAULT_WAY = "version"
#: The payload key of the answer that resumes the build — :func:`resume_directive` reads it.
RESUME_KEY = "project_wait"

#: The agreement prepared the ticket — the round's word for the Manažér and the build's sentence.
PREPARED = (
    "Staviteľ potrebuje, aby projekt {project} niečo doplnil — Poradca pripravil tiket „{title}“. Stlač "
    + action_labels.press(FILE_ACTION)
    + ": tiket vznikne v projekte {project} a stavba počká, kým bude jeho verzia s týmto tiketom hotová; potom "
    "pokračuje sama."
)
#: The ticket is in the other project — the build's sentence while it waits.
WAITING_SENTENCE = (
    "Stavba čaká na projekt {project} — tiket {identifier} „{title}“. V projekte {project} ho na karte „Plane "
    "tikety“ zaraď do verzie alebo rýchlej opravy. {after}"
)
AFTER_BY_ITSELF = "Keď bude tá verzia hotová, Staviteľ pokračuje sám."
AFTER_BUTTON = "Keď bude tá verzia hotová, stlač " + action_labels.press("pokracovat") + "."
#: What the founded ticket adds below Poradca's text — the build that waits on it, for whoever works on the ticket.
TICKET_WAITER = (
    "Čaká na to: {project} {version} — {where}. Keď bude verzia projektu {target} s týmto tiketom hotová, "
    "NEX Studio Visual to oznámi stavbe {project} {version} a tá pokračuje."
)
TICKET_WAY = "Návrh: {way}. O verzii rozhoduje Manažér — tiket ju nezakladá ani nespúšťa."
#: The other project delivered.
DELIVERED_SENTENCE = (
    "Projekt {project} doplnil, na čo stavba čakala — verzia {version} je hotová (tiket {identifier}). "
)
DELIVERED_BY_ITSELF = "Staviteľ pokračuje v úlohe."
DELIVERED_BUTTON = "Stlač " + action_labels.press("pokracovat") + " a Staviteľ pokračuje v úlohe."
DELIVERED_REFUSED = "Stavba nepokračovala sama ({why}) — stlač " + action_labels.press("pokracovat") + "."
#: What the Staviteľ reads as the answer to his question.
RESUME_ANSWER = (
    "Projekt {project} doplnil, na čo si čakal: verzia {version} je hotová (tiket {identifier} „{title}“). Jeho "
    "dokumentácia je len na čítanie v `/opt/project-docs/{slug}/` — prečítaj si, čo pribudlo, a pokračuj v úlohe "
    "podľa zadania."
)
RESUME_DIRECTIVE = "Na tvoju otázku odpovedá NEX Studio Visual: {answer}"
#: Refusals — a sentence for the Manažér.
NOTHING_TO_FILE = "Stavba nečaká na tiket pre iný projekt — nie je čo založiť."
ALREADY_FILED = "Tiket {identifier} pre projekt {project} je už založený."
NOT_DELIVERED = "Projekt {project} ešte nedoplnil, na čo stavba čaká — tiket {identifier} {where}."
NOT_IN_A_VERSION = "nie je zaradený do žiadnej verzie"
IN_A_VERSION = "je vo verzii {version}, ktorá ešte nie je hotová"
NO_RESPONSIBLE = (
    "NEX Studio Visual nevie, kto za tiket zodpovedá — tvoje konto nemá zodpovedného v evidencii Plane. Založ tiket "
    "pod odpoveďou Poradcu tlačidlom „Založiť tiket“; tam zodpovedného vyberieš."
)
TARGET_GONE = "Projekt, na ktorý stavba čaká, v NEX Studio Visual už nie je."


class WaitRefused(ValueError):
    """The action does not fit the wait — a sentence for the Manažér."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _state(db: Session, version_id: uuid.UUID) -> Optional[PipelineState]:
    return db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()


def stands_on(state: Optional[PipelineState]) -> bool:
    """Whether the build stands on another project right now."""
    return state is not None and state.status == "blocked" and state.block_reason == BLOCK_REASON


def target_of(db: Session, version_id: uuid.UUID, slug: Optional[str]) -> Optional[Project]:
    """The other project of the cockpit ``slug`` names — never the build's own, never an archived one."""
    if not slug:
        return None
    version = db.get(Version, version_id)
    project = db.execute(select(Project).where(Project.slug == slug.strip().casefold())).scalar_one_or_none()
    if version is None or project is None or project.id == version.project_id or project.status == "archived":
        return None
    return project


def for_other_project(db: Session, version_id: uuid.UUID, content: str) -> Optional[tuple[Any, Project]]:
    """The ticket Poradca's answer proposes for ANOTHER project of the cockpit, with that project — else ``None``."""
    from backend.services.poradca.handoff import ticket_proposal

    proposal = ticket_proposal(content)
    if proposal is None or proposal.kind != "project" or not proposal.project_slug:
        return None
    target = target_of(db, version_id, proposal.project_slug)
    return (proposal, target) if target is not None else None


def open_wait(db: Session, version_id: uuid.UUID) -> Optional[ProjectWait]:
    """The wait the build stands on — only while it does (a build that moved on has none, whatever its row says)."""
    if not stands_on(_state(db, version_id)):
        return None
    return db.execute(
        select(ProjectWait).where(ProjectWait.version_id == version_id, ProjectWait.status.in_(OPEN))
    ).scalar_one_or_none()


def _target(db: Session, wait: ProjectWait) -> Project:
    target = db.get(Project, wait.target_project_id)
    if target is None:
        raise WaitRefused(TARGET_GONE)
    return target


def _carrier(db: Session, wait: ProjectWait) -> Optional[tuple[Version, Optional[PipelineState]]]:
    """The version of the other project the ticket is in, with its build — ``None`` until the Manažér puts it in one."""
    if not wait.plane_issue_id:
        return None
    row = db.execute(
        select(Version, PipelineState)
        .join(VersionTicket, VersionTicket.version_id == Version.id)
        .outerjoin(PipelineState, PipelineState.version_id == Version.id)
        .where(VersionTicket.plane_issue_id == wait.plane_issue_id)
    ).first()
    return (row[0], row[1]) if row is not None else None


def _by_itself(db: Session, version_id: uuid.UUID) -> bool:
    from backend.services import agreement

    return agreement.wanted(db, version_id)


def _record(db: Session, state: PipelineState, content: str, **payload: Any) -> PipelineMessage:
    from backend.services import orchestrator

    return orchestrator._record_message(
        db,
        version_id=state.version_id,
        stage=state.current_stage,
        author="system",
        recipient="manazer",
        kind="notification",
        content=content,
        payload={"phase": state.current_stage, RESUME_KEY: True, **payload},
    )


def _waiting_sentence(db: Session, state: PipelineState, wait: ProjectWait, target: Project) -> str:
    after = AFTER_BY_ITSELF if _by_itself(db, state.version_id) else AFTER_BUTTON
    return WAITING_SENTENCE.format(project=target.name, identifier=wait.plane_identifier, title=wait.title, after=after)


def _where(db: Session, state: PipelineState) -> str:
    """Where the build stands, for whoever works on the ticket: the phase, and the task in Programovanie."""
    from backend.services import orchestrator
    from backend.services.build_reminders import PHASE_NAMES

    phase = PHASE_NAMES.get(state.current_stage, state.current_stage)
    task = orchestrator.current_build_task(db, state.version_id) if state.current_stage == "programovanie" else None
    if task is None:
        return f"fáza {phase}"
    return f"fáza {phase}, úloha {orchestrator._task_full_number(db, task)} „{task.title}“"


def ticket_text(db: Session, state: PipelineState, target: Project, description: str, way: Optional[str]) -> str:
    """The founded ticket's text: Poradca's, the build that waits on it, and the proposed way."""
    from backend.services.poradca.tickets import WAY_WORDS

    version = db.get(Version, state.version_id)
    own = db.get(Project, version.project_id) if version is not None else None
    waiter = TICKET_WAITER.format(
        project=own.name if own is not None else "",
        version=version.version_number if version is not None else "",
        where=_where(db, state),
        target=target.name,
    )
    way_words = WAY_WORDS.get(way or DEFAULT_WAY, WAY_WORDS[DEFAULT_WAY])
    return f"{description.strip()}\n\n{waiter}\n\n{TICKET_WAY.format(way=way_words)}"


# ── the agreement prepares it ────────────────────────────────────────────────────────────────────────────────────────


def stop_for_the_other_project(
    db: Session, state: PipelineState, subject_seq: Optional[int], answer: Any, proposal: Any, target: Project
) -> str:
    """Poradca's answer in the agreement names a ticket for another project: the build stops on it with the ticket
    prepared for the Manažér's click. Returns the sentence the round closes with."""
    wait = ProjectWait(
        version_id=state.version_id,
        target_project_id=target.id,
        subject_seq=subject_seq,
        poradca_message_id=getattr(answer, "id", None),
        title=proposal.title[:255],
        description=proposal.description or "",
        work_kind=proposal.work_kind,
        way=proposal.way,
        status=PROPOSED,
    )
    db.add(wait)
    state.block_reason = BLOCK_REASON
    sentence = PREPARED.format(project=target.name, title=wait.title)
    state.next_action = sentence
    db.flush()
    return sentence


# ── the Manažér founds it ────────────────────────────────────────────────────────────────────────────────────────────


def _responsible(db: Session, gateway: Any, user: Any, target: Project) -> str:
    from backend.core.authz import project_owner_id
    from backend.db.models.foundation import User
    from backend.services import plane_responsible

    people = plane_responsible.responsible_people(gateway)
    found = plane_responsible.responsible_of(user, people)
    if found is None:
        found = plane_responsible.responsible_of(db.get(User, project_owner_id(target)), people)
    if found is None:
        raise WaitRefused(NO_RESPONSIBLE)
    return found


def found_ticket(db: Session, state: PipelineState, user: Any) -> ProjectWait:
    """„Požiadať <projekt> o doplnenie“ — the prepared ticket goes to the other project's module and the build waits on
    it. Raises :class:`WaitRefused` (nothing written) or ``PlaneError`` (Plane did not take it)."""
    from backend.db.models.poradca import PoradcaMessage
    from backend.services import plane_responsible, plane_tickets

    wait = open_wait(db, state.version_id)
    if wait is None:
        raise WaitRefused(NOTHING_TO_FILE)
    target = _target(db, wait)
    if wait.status != PROPOSED:
        raise WaitRefused(ALREADY_FILED.format(identifier=wait.plane_identifier, project=target.name))
    gateway = plane_tickets.gateway()
    responsible = _responsible(db, gateway, user, target)
    ref = plane_tickets.file_ticket(
        db,
        gateway,
        project=target,
        user=user,
        source="poradca",
        title=wait.title,
        description=ticket_text(db, state, target, wait.description, wait.way),
        labels=(
            f"{plane_responsible.TICKET_TYPE_GROUP}: {'Bug' if wait.work_kind == 'fix' else 'Task'}",
            f"{plane_responsible.RESPONSIBLE_GROUP}: {responsible}",
        ),
        doer=responsible,
        work_kind=wait.work_kind or DEFAULT_WORK_KIND,
    )
    wait.plane_issue_id, wait.plane_identifier, wait.plane_url = ref.id, ref.identifier, ref.url
    wait.status = WAITING
    # Poradca's answer shows the ticket founded from it — „Založiť tiket“ under it returns this one, never a second.
    answer = db.get(PoradcaMessage, wait.poradca_message_id) if wait.poradca_message_id else None
    if answer is not None and not answer.plane_issue_id:
        answer.plane_issue_id, answer.plane_identifier, answer.plane_url = ref.id, ref.identifier, ref.url
    sentence = _waiting_sentence(db, state, wait, target)
    state.next_action = sentence
    db.flush()
    _record(db, state, action_labels.say(db, state, sentence), ticket=ref.identifier)
    return wait


def would_wait(db: Session, version_id: Optional[uuid.UUID]) -> Optional[PipelineState]:
    """The build that would wait on a ticket founded for another project now — it stands on its question (or on a
    ticket prepared and not founded yet); ``None`` otherwise."""
    if version_id is None:
        return None
    state = _state(db, version_id)
    if state is None or state.status != "blocked":
        return None
    if state.block_reason == "agent_question":
        return state
    wait = open_wait(db, version_id)
    return state if wait is not None and wait.status == PROPOSED else None


def after_poradca_ticket(
    db: Session, state: PipelineState, target: Project, answer: Any, proposal: Any, ref: Any
) -> ProjectWait:
    """„Založiť tiket“ under Poradca's answer founded a ticket for another project while the build stands on its
    question: the build waits on it now, as after :func:`found_ticket`."""
    from backend.services import agreement

    wait = open_wait(db, state.version_id)
    if wait is None:
        asked = agreement._latest_from_agent(db, state.version_id, "question")
        wait = ProjectWait(version_id=state.version_id, subject_seq=int(asked.seq) if asked is not None else None)
        db.add(wait)
    wait.target_project_id = target.id
    wait.poradca_message_id = getattr(answer, "id", None)
    wait.title = proposal.title[:255]
    wait.description = proposal.description or ""
    wait.work_kind, wait.way = proposal.work_kind, proposal.way
    wait.plane_issue_id, wait.plane_identifier, wait.plane_url = ref.id, ref.identifier, ref.url
    wait.status = WAITING
    state.block_reason = BLOCK_REASON
    db.flush()
    sentence = _waiting_sentence(db, state, wait, target)
    state.next_action = sentence
    db.flush()
    _record(db, state, action_labels.say(db, state, sentence), ticket=ref.identifier)
    return wait


# ── the other project delivers ───────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Delivered:
    version_id: uuid.UUID
    #: The build goes on by itself (the agreement) — else the Manažér presses „Pokračovať“.
    by_itself: bool
    #: What the waiting build was told.
    message: PipelineMessage


def settle(db: Session) -> list[Delivered]:
    """Every open wait once: the ones whose build moved on are closed, the ones whose ticket's version is done are
    delivered (said in the waiting build). Called by the cockpit's watcher loop; the caller commits and goes on."""
    out: list[Delivered] = []
    for wait in db.execute(select(ProjectWait).where(ProjectWait.status.in_(OPEN))).scalars().all():
        state = _state(db, wait.version_id)
        if not stands_on(state):
            wait.status = DROPPED
            continue
        if wait.status != WAITING:
            continue
        carrier = _carrier(db, wait)
        if carrier is None:
            continue
        version, carrier_state = carrier
        if carrier_state is None or carrier_state.current_stage != "done":
            continue
        target = db.get(Project, wait.target_project_id)
        wait.status, wait.delivered_version_id, wait.delivered_at = DELIVERED, version.id, _now()
        by_itself = _by_itself(db, wait.version_id)
        sentence = DELIVERED_SENTENCE.format(
            project=target.name if target is not None else "",
            version=version.version_number,
            identifier=wait.plane_identifier,
        ) + (DELIVERED_BY_ITSELF if by_itself else DELIVERED_BUTTON)
        state.next_action = sentence
        db.flush()
        told = _record(db, state, action_labels.say(db, state, sentence), ticket=wait.plane_identifier, delivered=True)
        out.append(Delivered(wait.version_id, by_itself, told))
    return out


def refused_to_go_on(db: Session, version_id: uuid.UUID, why: str) -> None:
    """The build did not go on by itself — the Manažér gets the button and the reason."""
    state = _state(db, version_id)
    if state is None:
        return
    sentence = DELIVERED_REFUSED.format(why=why)
    state.next_action = sentence
    db.flush()
    _record(db, state, action_labels.say(db, state, sentence))


def resume(db: Session, state: PipelineState, author: str) -> ProjectWait:
    """„Pokračovať“ once the other project delivered: the Staviteľ gets it as the answer to his question (the caller
    starts his turn). Raises :class:`WaitRefused` before that, with where the ticket stands."""
    from backend.services import orchestrator

    wait = open_wait(db, state.version_id)
    if wait is None:
        raise WaitRefused(NOTHING_TO_FILE)
    target = _target(db, wait)
    if wait.status != DELIVERED:
        carrier = _carrier(db, wait)
        where = NOT_IN_A_VERSION if carrier is None else IN_A_VERSION.format(version=carrier[0].version_number)
        raise WaitRefused(
            NOT_DELIVERED.format(project=target.name, identifier=wait.plane_identifier or wait.title, where=where)
        )
    delivered = db.get(Version, wait.delivered_version_id) if wait.delivered_version_id else None
    orchestrator._record_message(
        db,
        version_id=state.version_id,
        stage=state.current_stage,
        author=author,
        recipient=state.current_actor,
        kind="answer",
        content=RESUME_ANSWER.format(
            project=target.name,
            version=delivered.version_number if delivered is not None else "",
            identifier=wait.plane_identifier,
            title=wait.title,
            slug=target.slug,
        ),
        payload={"phase": state.current_stage, RESUME_KEY: str(wait.id)},
    )
    wait.status, wait.resumed_at = RESUMED, _now()
    return wait


def resume_directive(db: Session, version_id: uuid.UUID) -> Optional[str]:
    """The framed answer for the turn :func:`resume` starts — read from the newest message of the build, which it is
    at that moment; ``None`` for any other ``pokracovat``."""
    newest = db.execute(
        select(PipelineMessage)
        .where(PipelineMessage.version_id == version_id)
        .order_by(PipelineMessage.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    if newest is None or newest.kind != "answer" or not (newest.payload or {}).get(RESUME_KEY):
        return None
    return RESUME_DIRECTIVE.format(answer=newest.content)


def drop(db: Session, version_id: uuid.UUID) -> None:
    """The Manažér answered the question himself — the build no longer waits on the other project."""
    for wait in db.execute(
        select(ProjectWait).where(ProjectWait.version_id == version_id, ProjectWait.status.in_(OPEN))
    ).scalars():
        wait.status = DROPPED


# ── what the screens show ────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class WaitView:
    status: str
    project_name: str
    project_slug: str
    title: str
    identifier: Optional[str]
    url: Optional[str]
    #: The version of the other project the ticket is in; ``None`` until the Manažér puts it in one.
    in_version: Optional[str]
    #: That version is done.
    delivered_version: Optional[str]
    #: The build goes on by itself once delivered (the agreement).
    by_itself: bool


def view(db: Session, version_id: uuid.UUID) -> Optional[WaitView]:
    """What the waiting build's screen shows — ``None`` when it does not wait."""
    wait = open_wait(db, version_id)
    if wait is None:
        return None
    target = db.get(Project, wait.target_project_id)
    carrier = _carrier(db, wait)
    delivered = db.get(Version, wait.delivered_version_id) if wait.delivered_version_id else None
    return WaitView(
        status=wait.status,
        project_name=target.name if target is not None else "",
        project_slug=target.slug if target is not None else "",
        title=wait.title,
        identifier=wait.plane_identifier,
        url=wait.plane_url,
        in_version=carrier[0].version_number if carrier is not None else None,
        delivered_version=delivered.version_number if delivered is not None else None,
        by_itself=_by_itself(db, version_id),
    )


def offered(found: Optional[WaitView], actions: list[str]) -> list[str]:
    """The board's buttons while the build waits: the ticket before it is founded, „Pokračovať“ once delivered."""
    keep = set(actions)
    if found is None or found.status != PROPOSED:
        keep.discard(FILE_ACTION)
    if found is None or found.status != DELIVERED:
        keep.discard("pokracovat")
    return sorted(keep)


def button_label(db: Session, version_id: uuid.UUID) -> str:
    wait = open_wait(db, version_id)
    target = db.get(Project, wait.target_project_id) if wait is not None else None
    return FILE_LABEL_FOR.format(project=target.name) if target is not None else FILE_LABEL


def waited_by(db: Session, issue_ids: list[str]) -> dict[str, str]:
    """For the other project's Plane tikety tab: the build that waits on each ticket („NEX Finance 0.1.0“)."""
    if not issue_ids:
        return {}
    rows = db.execute(
        select(ProjectWait.plane_issue_id, Project.name, Version.version_number)
        .join(Version, Version.id == ProjectWait.version_id)
        .join(Project, Project.id == Version.project_id)
        .join(PipelineState, PipelineState.version_id == ProjectWait.version_id)
        .where(
            ProjectWait.plane_issue_id.in_(issue_ids),
            ProjectWait.status.in_((WAITING, DELIVERED)),
            PipelineState.status == "blocked",
            PipelineState.block_reason == BLOCK_REASON,
        )
    ).all()
    return {issue_id: f"{name} {number}" for issue_id, name, number in rows}


def waits_on(db: Session, version_id: uuid.UUID) -> Optional[str]:
    """For the strip Rozpracované: the project the build waits on while there is nothing for the person to press."""
    wait = open_wait(db, version_id)
    if wait is None or wait.status != WAITING:
        return None
    target = db.get(Project, wait.target_project_id)
    return target.name if target is not None else None


def announce_from_worker(version_id: uuid.UUID, before: set[uuid.UUID]) -> None:
    """:func:`announce` from a route that runs in a worker thread of the server; outside one (a script, a direct call
    in a test) the screens read it on their next load."""
    import anyio

    try:
        anyio.from_thread.run(announce, version_id, before)
    except RuntimeError:
        logger.info("version %s: the wait is written; its screens read it on their next load", version_id)


async def announce(version_id: uuid.UUID, before: set[uuid.UUID]) -> None:
    """The waiting build's new state and messages to its open screens — for a change made outside its own actions."""
    from backend.db.session import SessionLocal
    from backend.services import pipeline_publish
    from backend.services.pipeline_ws import registry

    with SessionLocal() as db:
        state = _state(db, version_id)
        if state is None:
            return
        await registry.broadcast(
            version_id, {"type": "state_changed", "state": action_labels.read_state(db, state).model_dump(mode="json")}
        )
        await pipeline_publish.announce(db, version_id, before)
