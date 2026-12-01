"""Nápady — new ideas talked over with Poradca before any project exists (DEV-318, ``docs/specs/ideas.md``).

An idea is a row of ``ideas`` and its one Poradca conversation (``poradca_conversations.idea_id``), which has no
project until the idea's outcome gives it one. What the list shows as the idea's state is derived here and nowhere
else: an outcome → ``founded`` / ``added``; an answer whose brief the person can act on → ``brief_ready``;
otherwise ``open``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import authz
from backend.db.models.foundation import User
from backend.db.models.idea import OUTCOME_ADDED, OUTCOME_FOUNDED, Idea
from backend.db.models.idea_assignments import IdeaAssignment
from backend.db.models.poradca import AUTHOR_PORADCA, DONE, PoradcaConversation, PoradcaMessage
from backend.db.models.projects import Project
from backend.services import metrics, plane_responsible, plane_tickets
from backend.services import version as version_service
from backend.services.plane_gateway import PlaneError, PlaneGateway
from backend.services.poradca import handoff, references, runner

STATE_OPEN = "open"
STATE_BRIEF_READY = "brief_ready"
STATE_FOUNDED = OUTCOME_FOUNDED
STATE_ADDED = OUTCOME_ADDED

#: Why a concluded idea cannot be thrown away — its conversation is the project's now.


#: The version a project founded from an idea gets its brief in — the one the cockpit founds with every new project.
FIRST_VERSION = "0.1.0"

NO_BRIEF = "V rozhovore ešte nie je zadanie — Projektant ho napíše, keď je všetko jasné."
REWRITTEN = "Toto zadanie Projektant neskôr prepísal — použi to posledné, pod jeho poslednou odpoveďou."
NOT_A_NEW_PROJECT = "Posledné zadanie dopĺňa existujúci projekt — tlačidlo pod ním ho pridá do jeho Zásobníka."
NOT_AN_ADDITION = "Posledné zadanie je na nový projekt — tlačidlo pod ním otvorí formulár Nový projekt."
NO_WORK_KIND = (
    "V zadaní chýba, kto prvú verziu platí (zákazník, alebo je to dar ICC) — povedz to Projektantovi "
    "a on zadanie doplní."
)
NOT_NEW = (
    f"Projekt už nemá nezačatú verziu {FIRST_VERSION} — zadanie z rozhovoru s Projektantom patrí len do projektu, "
    "ktorý si z neho práve založil."
)

NOT_FOUNDED = "Z rozhovoru nevznikol projekt — tiket projektu v DEV sa zakladá len pre projekt založený z Projektanta."
NO_RESPONSIBLE = (
    "Konto {username} nemá zodpovedného v Plane. Manažér ho nastaví v Nastaveniach, karta Používatelia, časť "
    "„Zodpovedný v Plane“; potom v rozhovore stlač „Založiť tiket projektu v DEV“."
)
NO_RESPONSIBLE_ADDITION = (
    "Konto {username} nemá zodpovedného v Plane. Manažér ho nastaví v Nastaveniach, karta Používatelia, časť "
    "„Zodpovedný v Plane“; potom stlač „Pridať do projektu“ znova."
)
#: DEV-455: an addition becomes a ticket, and a ticket about work on a project names who pays it (DEV-118).
ADDITION_WITHOUT_KIND = (
    "Zadanie doplnenia nemá druh práce (oprava, dar alebo požiadavka) — požiadaj Poradcu, nech ho doplní, a stlač "
    "„Pridať do projektu“ znova."
)


#: DEV-580 — a talk about a change of an existing project ends only in that project.
CHANGE_OF_ANOTHER_PROJECT = (
    "Zadanie je pre projekt {brief}, no rozhovor je o zmene projektu {project}. Povedz Projektantovi, ktorý projekt "
    "meníš, alebo projekt rozhovoru zmeň v jeho hlavičke."
)
CHANGE_IS_NO_NEW_PROJECT = (
    "Rozhovor je o zmene projektu {project} — nový projekt z neho nezaložíš. Ak ide o nový projekt, vyber v hlavičke "
    "rozhovoru „Nový projekt“."
)
PROJECT_AFTER_THE_END = "Rozhovor už skončil — projekt, o ktorom je, sa už nemení."


class IdeaGone(LookupError):
    """No such idea for this person (or it was thrown away)."""


class OutcomeRefused(ValueError):
    """The idea cannot end this way now — a sentence for the person."""


def create(
    db: Session, *, author: User, title: str, project: Optional[Project] = None
) -> tuple[Idea, PoradcaConversation]:
    """A new idea and its conversation — no version; ``project`` is the existing one it changes (DEV-580), ``None``
    a new project. The conversation itself has no project until the outcome gives it one."""
    idea = Idea(author_id=author.id, project_id=project.id if project is not None else None)
    db.add(idea)
    db.flush()
    conversation = runner.new_conversation(db, idea_id=idea.id, author=author, version_id=None, title=title)
    return idea, conversation


def get_for(db: Session, user: User, idea_id: UUID) -> tuple[Idea, PoradcaConversation]:
    """The idea and its conversation — the author's, or any for the admin account; thrown away ones do not exist."""
    idea = db.get(Idea, idea_id)
    if idea is None or idea.deleted_at is not None or not (idea.author_id == user.id or authz.is_admin(user)):
        raise IdeaGone(idea_id)
    conversation = conversation_of(db, idea)
    if conversation is None:
        raise IdeaGone(idea_id)
    return idea, conversation


def conversation_of(db: Session, idea: Idea) -> Optional[PoradcaConversation]:
    return db.execute(
        select(PoradcaConversation).where(
            PoradcaConversation.idea_id == idea.id, PoradcaConversation.deleted_at.is_(None)
        )
    ).scalar_one_or_none()


def visible(db: Session, user: User) -> list[tuple[Idea, PoradcaConversation]]:
    """The ideas the person sees — their own, all for the admin account — the most recently talked first."""
    query = (
        select(Idea, PoradcaConversation)
        .join(PoradcaConversation, PoradcaConversation.idea_id == Idea.id)
        .where(Idea.deleted_at.is_(None), PoradcaConversation.deleted_at.is_(None))
        .order_by(PoradcaConversation.updated_at.desc())
    )
    if not authz.is_admin(user):
        query = query.where(Idea.author_id == user.id)
    return [(idea, conversation) for idea, conversation in db.execute(query).all()]


def _answers(db: Session, conversation_id: UUID) -> list[PoradcaMessage]:
    return list(
        db.execute(
            select(PoradcaMessage)
            .where(PoradcaMessage.conversation_id == conversation_id, PoradcaMessage.author == AUTHOR_PORADCA)
            .order_by(PoradcaMessage.seq.asc())
        ).scalars()
    )


def offers_outcome(message: PoradcaMessage) -> bool:
    """A finished answer whose brief the person can act on — not one that is still asking them (DEV-264), nor one
    whose brief or other passed-on text is not Slovak (DEV-356)."""
    if message.author != AUTHOR_PORADCA or message.status != DONE or handoff.withheld(message.content):
        return False
    return handoff.project_brief(message.content) is not None or handoff.project_addition(message.content) is not None


def latest_brief(db: Session, conversation_id: UUID) -> Optional[PoradcaMessage]:
    """The last answer with a brief — what the outcome buttons take (an older brief was rewritten by a newer one)."""
    briefs = [m for m in _answers(db, conversation_id) if offers_outcome(m)]
    return briefs[-1] if briefs else None


def state(db: Session, idea: Idea, conversation: PoradcaConversation) -> str:
    if idea.outcome in (STATE_FOUNDED, STATE_ADDED):
        return idea.outcome
    return STATE_BRIEF_READY if latest_brief(db, conversation.id) is not None else STATE_OPEN


def cost(db: Session, conversation_id: UUID) -> Optional[float]:
    """What the idea's answers cost, by the price list of Náklady; ``None`` before any priced answer."""
    prices = [metrics.usage_cost(db, m.usage, m.created_at) for m in _answers(db, conversation_id) if m.usage]
    known = [p for p in prices if p is not None]
    return round(sum(known), 2) if known else None


def outcome_project(db: Session, idea: Idea) -> Optional[Project]:
    return db.get(Project, idea.outcome_project_id) if idea.outcome_project_id else None


def changed_project(db: Session, idea: Idea) -> Optional[Project]:
    """DEV-580 — the existing project the talk changes; ``None`` for a new project."""
    return db.get(Project, idea.project_id) if idea.project_id else None


def _change_refusal(changed: Optional[Project], content: str) -> Optional[str]:
    """DEV-580 — why a brief cannot end a talk about a change of ``changed``: it founds a new project, or it is for
    another one. ``None`` when it can, or when the talk is about a new project."""
    if changed is None:
        return None
    if handoff.project_brief(content) is not None:
        return CHANGE_IS_NO_NEW_PROJECT.format(project=changed.name)
    addition = handoff.project_addition(content)
    if addition is not None and addition.project_slug != changed.slug:
        return CHANGE_OF_ANOTHER_PROJECT.format(brief=addition.project_slug, project=changed.name)
    return None


def outcome_refusal(db: Session, idea: Idea, conversation: PoradcaConversation) -> Optional[str]:
    """DEV-580 — what the screen says under the latest brief instead of offering its button: the brief does not fit
    the project the open talk changes. ``None`` when it fits, when there is no brief, or when the talk has ended."""
    if idea.outcome is not None:
        return None
    latest = latest_brief(db, conversation.id)
    return _change_refusal(changed_project(db, idea), latest.content) if latest is not None else None


def set_project(db: Session, idea: Idea, project: Optional[Project]) -> Idea:
    """DEV-580 — the Manažér names (or changes) the project the open talk is about; ``None`` — a new project.
    Projektant gets it with the next question.

    Raises:
        OutcomeRefused: the talk has ended — it stays where it ended.
    """
    idea = _locked(db, idea)
    if idea.outcome is not None:
        raise OutcomeRefused(PROJECT_AFTER_THE_END)
    idea.project_id = project.id if project is not None else None
    db.flush()
    return idea


def _locked(db: Session, idea: Idea) -> Idea:
    """The idea's row, locked — a second click waits and then finds the outcome the first one wrote."""
    return db.execute(
        select(Idea).where(Idea.id == idea.id).with_for_update().execution_options(populate_existing=True)
    ).scalar_one()


def _brief_message(db: Session, conversation: PoradcaConversation, message_id: UUID) -> PoradcaMessage:
    latest = latest_brief(db, conversation.id)
    if latest is None:
        raise OutcomeRefused(NO_BRIEF)
    if latest.id != message_id:
        raise OutcomeRefused(REWRITTEN)
    return latest


def _ended_elsewhere(idea: Idea) -> OutcomeRefused:
    return OutcomeRefused("Rozhovor už skončil — pozri, kam, v zozname Projektanta.")


def _conclude(
    idea: Idea,
    conversation: PoradcaConversation,
    outcome: str,
    project: Project,
    message: PoradcaMessage,
    *,
    talk_moves: bool = True,
) -> None:
    idea.outcome = outcome
    idea.outcome_project_id = project.id
    idea.outcome_message_id = message.id
    idea.concluded_at = datetime.now(timezone.utc)
    # The talk moves to the project and goes on there, with the project's rules from its next question (DEV-30) —
    # unless the author may not open that project: then it stays with him in Nápady (DEV-350).
    if talk_moves:
        conversation.project_id = project.id


def found(db: Session, idea: Idea, conversation: PoradcaConversation, *, message_id: UUID, project: Project) -> Idea:
    """The person founded ``project`` from the brief (the form Nový projekt, prefilled from it): the brief becomes the
    Zadanie of its 0.1.0, as a Dedo's brief does (``customer-requirements.md`` and the version's description), and the
    talk moves to the project. A second click returns what the first one did.

    Raises:
        OutcomeRefused: no brief, a rewritten one, an addition, no work kind, a project that is not new, or a talk
            about a change of an existing project (DEV-580).
        version_service.ZadanieWouldBeOverwritten: the version already has another Zadanie on disk (ICCINT-71).
    """
    idea = _locked(db, idea)
    if idea.outcome == OUTCOME_FOUNDED and idea.outcome_project_id == project.id:
        return idea
    if idea.outcome is not None:
        raise _ended_elsewhere(idea)
    message = _brief_message(db, conversation, message_id)
    refusal = _change_refusal(changed_project(db, idea), message.content)
    if refusal is not None:
        raise OutcomeRefused(refusal)
    brief = handoff.project_brief(message.content)
    if brief is None:
        raise OutcomeRefused(NOT_A_NEW_PROJECT)
    if brief.work_kind is None:
        raise OutcomeRefused(NO_WORK_KIND)
    version = version_service.unstarted_version(db, project.id, FIRST_VERSION)
    if version is None:
        raise OutcomeRefused(NOT_NEW)
    version.description = brief.brief
    db.flush()
    version_service.write_zadanie(db, version.id, brief.brief)
    _conclude(idea, conversation, OUTCOME_FOUNDED, project, message)
    db.flush()
    return idea


def founding_references(db: Session, idea: Idea) -> list[references.Reference]:
    """DEV-511 — the documents from the internet the brief the project was founded from lists (``<podklady>``);
    ``[]`` for an idea that founded nothing or a brief without the list."""
    message = db.get(PoradcaMessage, idea.outcome_message_id) if idea.outcome_message_id else None
    brief = handoff.project_brief(message.content) if message is not None else None
    return references.of_brief(brief.brief)[0] if brief is not None else []


def addition_references(db: Session, idea: Idea) -> list[references.Reference]:
    """DEV-581 — the documents from the internet the answer whose brief was added to an existing project lists
    (``<podklady>``); ``[]`` for an idea that was not added or an answer without the list. 01.12.2026 the brief for NEX
    Inbox listed the VERTECO interface, its error dictionary and its developer documentation, and „Pridať do projektu“
    would have left them outside the project — only the founding downloaded (DEV-511)."""
    message = db.get(PoradcaMessage, idea.outcome_message_id) if idea.outcome_message_id else None
    if idea.outcome != OUTCOME_ADDED or message is None:
        return []
    return references.of_answer(message.content)[0]


def file_project_ticket(
    db: Session, plane: PlaneGateway, user: User, idea: Idea, conversation: PoradcaConversation, project: Project
) -> None:
    """The founded project's ticket in the DEV register, with the brief — once. The cockpit founds the project's
    module with it (``plane_tickets.module_for``). A failure leaves the idea founded and the ticket for a second try
    (the button „Založiť tiket projektu v DEV“, DEV-360); the idea's row stays locked meanwhile, so a second click
    waits and then finds the ticket.

    Raises:
        PlaneError: Plane refused, or the account has no person of the „Zodpovedný“ group of the DEV register.
    """
    idea = _locked(db, idea)
    if idea.plane_issue_id:
        return
    message = db.get(PoradcaMessage, idea.outcome_message_id) if idea.outcome_message_id else None
    brief = handoff.project_brief(message.content) if message is not None else None
    if brief is None or brief.work_kind is None:
        raise PlaneError("Zadanie, z ktorého projekt vznikol, sa nenašlo — tiket sa nedá založiť.")
    responsible = plane_responsible.responsible_of(user, plane_responsible.responsible_people(plane))
    if responsible is None:
        raise PlaneError(NO_RESPONSIBLE.format(username=user.username))
    ref = plane_tickets.file_ticket(
        db,
        plane,
        project=project,
        user=user,
        source="ideas",
        title=f"{project.name} ({project.slug}): zadanie prvej verzie {FIRST_VERSION}",
        description=(
            f"{brief.brief}\n\nZadanie vzniklo v Projektantovi NEX Studio Visual („{conversation.title}“) a je "
            f"zapísané vo verzii {FIRST_VERSION} projektu."
        ),
        labels=(
            f"{plane_responsible.TICKET_TYPE_GROUP}: Task",
            f"{plane_responsible.RESPONSIBLE_GROUP}: {responsible}",
        ),
        doer=responsible,
        work_kind=brief.work_kind,
    )
    idea.plane_issue_id, idea.plane_identifier, idea.plane_url = ref.id, ref.identifier, ref.url
    db.flush()


def founded_project(db: Session, idea: Idea) -> Project:
    """The project founded from the idea — the one its ticket belongs to.

    Raises:
        OutcomeRefused: The idea founded no project.
    """
    project = outcome_project(db, idea) if idea.outcome == OUTCOME_FOUNDED else None
    if project is None:
        raise OutcomeRefused(NOT_FOUNDED)
    return project


def addition_target(db: Session, conversation: PoradcaConversation, message_id: UUID) -> str:
    """The slug of the project the latest brief is for — the route checks the person's access to it."""
    addition = handoff.project_addition(_brief_message(db, conversation, message_id).content)
    if addition is None:
        raise OutcomeRefused(NOT_AN_ADDITION)
    return addition.project_slug


def add(
    db: Session,
    plane: PlaneGateway,
    user: User,
    idea: Idea,
    conversation: PoradcaConversation,
    *,
    message_id: UUID,
    project: Project,
    talk_moves: bool = True,
) -> Idea:
    """The brief becomes a ticket of ``project`` in Plane — which version solves it, its manager decides on the Plane
    tikety tab (DEV-455; until then a requirement of the Zásobník) — and the talk moves to the project when its author
    may open it; otherwise it stays with him in Nápady (DEV-350). A second click returns what the first one did. The
    ticket is filed first: when Plane refuses, nothing changes and the person tries again.

    Raises:
        OutcomeRefused: no brief, a rewritten one, a new project's brief, a brief for another project (than it names,
            or than the talk changes — DEV-580), or one without its work kind.
        PlaneError: Plane refused, or the account has no person of the „Zodpovedný“ group of the DEV register.
    """
    idea = _locked(db, idea)
    if idea.outcome == OUTCOME_ADDED and idea.outcome_project_id == project.id:
        return idea
    if idea.outcome is not None:
        raise _ended_elsewhere(idea)
    message = _brief_message(db, conversation, message_id)
    addition = handoff.project_addition(message.content)
    if addition is None:
        raise OutcomeRefused(NOT_AN_ADDITION)
    if addition.project_slug != project.slug:
        raise OutcomeRefused(f"Zadanie je pre projekt {addition.project_slug}, nie pre {project.slug}.")
    refusal = _change_refusal(changed_project(db, idea), message.content)
    if refusal is not None:
        raise OutcomeRefused(refusal)
    if addition.work_kind is None:
        raise OutcomeRefused(ADDITION_WITHOUT_KIND)
    responsible = plane_responsible.responsible_of(user, plane_responsible.responsible_people(plane))
    if responsible is None:
        raise PlaneError(NO_RESPONSIBLE_ADDITION.format(username=user.username))
    ref = plane_tickets.file_ticket(
        db,
        plane,
        project=project,
        user=user,
        source="ideas",
        title=addition.title,
        description=f"{addition.brief}\n\nZadanie vzniklo v Projektantovi NEX Studio Visual („{conversation.title}“).",
        labels=(
            f"{plane_responsible.TICKET_TYPE_GROUP}: Task",
            f"{plane_responsible.RESPONSIBLE_GROUP}: {responsible}",
        ),
        doer=responsible,
        work_kind=addition.work_kind,
    )
    _conclude(idea, conversation, OUTCOME_ADDED, project, message, talk_moves=talk_moves)
    idea.plane_issue_id, idea.plane_identifier, idea.plane_url = ref.id, ref.identifier, ref.url
    db.flush()
    return idea


def back_to_ideas(db: Session, project_id: UUID) -> list[str]:
    """A project is deleted: every idea that ended in it goes back to Nápady, open, with its whole talk. The names of
    the ideas that went back — the delete tells the Manažér.

    DEV-342: founding moves the idea's talk to the project (``_conclude``) and a deleted project takes its
    conversations with it (``ON DELETE CASCADE``) — 10.11.2026 deleting Liturgikon, which Nazar founded too early,
    would have wiped the 22 messages of his idea „Orthodox Typikon“ and left the idea founded in nothing. Director:
    „nápady nesmieme mazať“. So this undoes ``_conclude`` before the delete: as if the project had never been founded
    — also the ticket it filed (a new founding files a new one) and a removal from the list (the talk would have no
    place to be seen). A talk that belongs to an idea is never deleted with a project."""
    ideas = db.execute(select(Idea).where(Idea.outcome_project_id == project_id).with_for_update()).scalars().all()
    for idea in ideas:
        idea.outcome = None
        idea.outcome_project_id = None
        idea.outcome_message_id = None
        idea.concluded_at = None
        idea.plane_issue_id = idea.plane_identifier = idea.plane_url = None
        idea.deleted_at = None
    talks = (
        db.execute(
            select(PoradcaConversation).where(
                PoradcaConversation.project_id == project_id, PoradcaConversation.idea_id.is_not(None)
            )
        )
        .scalars()
        .all()
    )
    for talk in talks:
        talk.project_id = None
        talk.version_id = None
    db.flush()
    return sorted({talk.title for talk in talks} | {_title_of(db, idea) for idea in ideas} - {""})


def _title_of(db: Session, idea: Idea) -> str:
    talk = db.execute(select(PoradcaConversation).where(PoradcaConversation.idea_id == idea.id)).scalars().first()
    return talk.title if talk is not None and talk.title else ""


async def throw_away(db: Session, idea: Idea, conversation: PoradcaConversation) -> None:
    """The author deletes the idea from Nápady. One that ended nowhere is thrown away whole — its talk is wiped as a
    deleted conversation's is, the cost stays. One that ended in a project only leaves the list: its talk stays in the
    project's Poradca, the history of how the project came about (DEV-331, Director 09.11.2026: „Súhlasím“).

    Raises:
        runner.PoradcaBusy: an answer is still running.
    """
    if idea.outcome is None:
        await runner.delete_conversation(db, conversation)
    idea.deleted_at = datetime.now(timezone.utc)


# ── DEV-542 — the admin account moves an idea to another account ──────────────────────────────────────────────────────

MOVE_ONLY_ADMIN = "Rozhovor s Projektantom presúva len účet admin."
MOVE_SAME = "Rozhovor už patrí tomuto kontu."
MOVE_NO_ACCOUNT = "Konto, na ktoré sa má rozhovor presunúť, neexistuje alebo je vypnuté."


class MoveRefused(Exception):
    """Why the idea cannot be moved — the Slovak sentence the person reads."""


def move(db: Session, idea: Idea, conversation: PoradcaConversation, *, to_user_id: UUID, by: User) -> IdeaAssignment:
    """Move *idea* and its talk with Poradca to the account *to_user_id* and keep the move. The idea keeps its state and
    outcome. 28.11.2026 the Director's ideas were scattered among the accounts he ran builds under: „nápady tiež sú
    porozhadzované medzi užívateľmi a nápady sa nedajú presúvať“."""
    if not authz.is_admin(by):
        raise MoveRefused(MOVE_ONLY_ADMIN)
    target = db.get(User, to_user_id)
    if target is None or not target.is_active:
        raise MoveRefused(MOVE_NO_ACCOUNT)
    idea = _locked(db, idea)
    if idea.author_id == target.id:
        raise MoveRefused(MOVE_SAME)
    move = IdeaAssignment(idea_id=idea.id, from_user_id=idea.author_id, to_user_id=target.id, assigned_by=by.id)
    idea.author_id = target.id
    conversation.author_id = target.id
    db.add(move)
    db.flush()
    return move


def moves(db: Session, idea: Idea) -> list[IdeaAssignment]:
    """The idea's moves, the oldest first."""
    return list(
        db.execute(
            select(IdeaAssignment).where(IdeaAssignment.idea_id == idea.id).order_by(IdeaAssignment.created_at)
        ).scalars()
    )
