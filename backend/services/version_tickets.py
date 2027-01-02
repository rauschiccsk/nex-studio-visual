"""The Plane tickets a version solves (DEV-455) — put in on the Plane tikety tab, given to the Príprava, closed after
PROD.

Director 21.11.2026: „Zásobník by sme mali teraz už úplne zrušiť a ponechať len jediný zdroj - PLANE tikety.
… zjednoduší spracovanie požiadaviek do novej verzie a hlavne zjednoduší uzatváranie tiketov. Budeme presne
vedieť, ktoré tikety boli riešené v jednotlivých verziach.“ And: „Uzatvárať jednoznačne tie tikety, ktoré boli
riešené v danej verzii. Súvisiace tikety sú len informatívne ak ich neriešime.“

The link is the cockpit's own (the Manažér's click), never read from a text. The version keeps the ticket's text as
it was put in, so the Príprava has it when Plane does not answer. The ticket's state follows, each move with a comment
for people; a move Plane does not take is a sentence (a warning), never an undone link.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import plane_followups, plane_tickets, version_labels
from backend.services.plane_gateway import PlaneError, PlaneGateway, PlaneNotFound, PlaneThrottled

#: A version that is finished takes no more tickets.
FINISHED_STATUSES = ("done", "released", "cancelled")

#: Where the ticket goes when it moves, and what its comment says.
MOVES = {
    "assigned": ("In Progress", "Tiket je zaradený do verzie {version} projektu {project}. Zaradil: {who}."),
    "removed": ("Todo", "Tiket je vyradený z verzie {version} projektu {project}. Vyradil: {who}."),
    "deployed": ("Done", "Verzia {version}, ktorá tiket rieši, je nasadená na PROD u zákazníka {customer}."),
    # DEV-622: the version's build reached Hotovo — the ticket waits for the UAT check and PROD, nobody works on it.
    "built": (
        "In Review",
        "Verzia {version}, ktorá tiket rieši, je postavená a overená — čaká na skúšku v UAT a nasadenie do PROD.",
    ),
    # DEV-621: an older version that never went to PROD on its own — the deployed one contains it.
    "contained": (
        "Done",
        "Verzia {older}, ktorá tiket rieši, je súčasťou verzie {version}, ktorá je nasadená na PROD u zákazníka "
        "{customer}.",
    ),
    # DEV-492: the version was cancelled before it did anything — the ticket waits for the next one.
    "cancelled": (
        "Todo",
        "Verzia {version} projektu {project}, do ktorej bol tiket zaradený, je zrušená skôr, než niečo urobila — tiket "
        "čaká na ďalšiu verziu. Zrušil: {who}.",
    ),
}


class TicketRefused(ValueError):
    """The ticket cannot go into (or out of) the version — the sentence says why."""


def assign_refusal(db: Session, version: Version) -> Optional[str]:
    """Why a ticket can no longer be put into ``version`` — ``None`` when it can (DEV-361, DEV-455).

    The Staviteľ takes the version's tickets into the Špecifikácia, and only in Príprava: in its opening brief or with
    its next round. A fast fix takes them before it starts — they are its brief (DEV-492). A version past Príprava has
    an approved Špecifikácia, a running fast fix has its brief, a finished version builds no more — a ticket put in
    there would be closed at PROD without anyone building it.
    """
    if version.status in FINISHED_STATUSES:
        return f"Verzia {version.version_number} je hotová — tiket by sa do nej už nedostal."
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version.id)).scalar_one_or_none()
    if state is None:
        return None
    if state.flow_type == "fast_fix":
        return (
            f"Rýchla oprava {version.version_number} už beží — tiket by sa do nej nedostal. "
            "Zaraď ho do inej verzie alebo do novej rýchlej opravy."
        )
    if state.current_stage != "priprava":
        return (
            f"Verzia {version.version_number} má schválenú Špecifikáciu — tiket by sa do nej už nedostal. "
            "Zaraď ho do ďalšej verzie."
        )
    return None


def open_versions(db: Session, project_id) -> list[Version]:
    """The project's versions a ticket may still go into, oldest first — what the tab offers."""
    versions = db.execute(
        select(Version).where(Version.project_id == project_id).order_by(Version.created_at)
    ).scalars()
    return [v for v in versions if assign_refusal(db, v) is None]


def project_ticket(
    plane: PlaneGateway,
    module_id: Optional[str],
    project_name: str,
    issue_id: str,
    listed: Optional[Callable[[], list[dict]]] = None,
) -> tuple[dict, str]:
    """The project's ticket as Plane has it now, and its text as the agent gets it — one way for a ticket the Manažér
    puts into a version and for one of Dedo's brief (DEV-736: the brief's tickets came with no text, so the Staviteľ
    got only their names; 11.12.2026 NEX Inbox 2.2.0 — „obsah tiketu DEV-612 nemám“). *listed* — the module's tickets
    read once for several (DEV-1384).

    Raises ValueError (not a live ticket of the project's module) or :class:`PlaneError` (Plane did not answer)."""
    issue = plane_tickets.find_project_ticket(plane, module_id, project_name, issue_id, listed)
    return issue, plane_tickets.ticket_text(issue)


def of_issue(db: Session, issue_id: str) -> Optional[VersionTicket]:
    return db.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == issue_id)).scalar_one_or_none()


def prod_closed(db: Session, project_id) -> set[str]:
    """DEV-1294 — the project's tickets a PROD deploy closed (``closed_at``): one a person returned to work is offered
    for a new version again (:func:`_reopened`)."""
    return set(
        db.execute(
            select(VersionTicket.plane_issue_id)
            .join(Version, Version.id == VersionTicket.version_id)
            .where(Version.project_id == project_id, VersionTicket.closed_at.is_not(None))
        ).scalars()
    )


def versions_of_project(db: Session, project_id) -> dict[str, str]:
    """``{issue id: "vX"}`` — the version each ticket of the project went into (DEV-455)."""
    rows = db.execute(
        select(VersionTicket.plane_issue_id, Version.version_number)
        .join(Version, Version.id == VersionTicket.version_id)
        .where(Version.project_id == project_id)
    ).all()
    return {issue_id: f"v{number}" for issue_id, number in rows}


def for_version(db: Session, version_id, *, not_yet_delivered: bool = False) -> list[VersionTicket]:
    """The tickets the version solves, in the order they were put in — with ``not_yet_delivered`` only those no round
    of Príprava has carried to the Staviteľ yet."""
    query = select(VersionTicket).where(VersionTicket.version_id == version_id)
    if not_yet_delivered:
        query = query.where(VersionTicket.delivered_at.is_(None))
    return list(db.execute(query.order_by(VersionTicket.created_at, VersionTicket.plane_identifier)).scalars())


def mark_delivered(db: Session, tickets: list[VersionTicket]) -> None:
    now = datetime.now(timezone.utc)
    for ticket in tickets:
        if ticket.delivered_at is None:
            ticket.delivered_at = now
    if tickets:
        db.flush()


def _move(plane: PlaneGateway, issue_id: str, event: str, **words: str) -> None:
    state, sentence = MOVES[event]
    plane.comment(issue_id, sentence.format(**words))
    plane.set_state(issue_id, state)


def steps(event: str, *, carry: Optional[str] = None, off: bool = False, **words: str) -> list[dict]:
    """DEV-1384 — the move of ``event`` as the steps :mod:`backend.services.plane_followups` does and keeps: its
    comment (:data:`MOVES`), then its column with the version's label (``carry``) or without any (``off``)."""
    state, sentence = MOVES[event]
    return [
        plane_followups.comment(sentence.format(**words)),
        plane_followups.update(state=state, carry=carry, off=off),
    ]


def assigned_steps(version: Version, project_name: str, who: str) -> list[dict]:
    """The steps of a ticket put into *version*: In Progress with the comment, and the version's label (DEV-935)."""
    return steps(
        "assigned",
        carry=version_labels.label_of(project_name, version.version_number),
        version=f"v{version.version_number}",
        project=project_name,
        who=who,
    )


def moved_failed(identifier: str) -> Callable[[str], str]:
    """The sentence when Plane did not move the ticket for another reason than its load — the link is saved."""
    return lambda why: f"Zmena je uložená, ale tiket {identifier} v Plane sa neposunul: {why}"


def assign(
    db: Session, plane: PlaneGateway, project: Project, version: Version, issue_id: str, user: User
) -> tuple[VersionTicket, Optional[str]]:
    """Put the project's ticket into the version — ``(link, warning)``; a second click returns the same link.

    Raises:
        TicketRefused: the version takes no more tickets, or the ticket is solved elsewhere.
        ValueError: the ticket is not in the project's module.
        PlaneError: Plane did not answer when the ticket was read.
    """
    link, new = _link(db, plane, project, version, issue_id, user)
    return link, (_announce(db, plane, project, version, link, user) if new else None)


def assign_all(
    db: Session, plane: PlaneGateway, project: Project, version: Version, issue_ids: list[str], user: User
) -> list[tuple[VersionTicket, Optional[str]]]:
    """DEV-1109 — the tickets the Manažér picked on „Nová verzia“ go into the version founded there, by the path of
    :func:`assign` — ``[(link, warning)]`` in the order picked, each ticket once.

    Director 30.12.2026: „Pri zakladaní novej verzie, je nepohodlné skákať z Verzie do Plane tiketov zaradiť tam
    tikety a potom naspäť do Verzie.“ Every ticket is linked before any moves in Plane: a refused one raises before
    Plane heard of the others, so the caller rolls the founding back whole and no ticket says it is in a version that
    is not there.

    Raises: as :func:`assign`.
    """
    # DEV-1384: the module's tickets are read once for all the picked ones, not once for each.
    read: list[list[dict]] = []

    def listed() -> list[dict]:
        if not read:
            read.append(plane_tickets.module_issues(plane, project.plane_module_id, project.name))
        return read[0]

    linked = [_link(db, plane, project, version, issue_id, user, listed) for issue_id in dict.fromkeys(issue_ids)]
    return [(link, _announce(db, plane, project, version, link, user) if new else None) for link, new in linked]


def _link(
    db: Session,
    plane: PlaneGateway,
    project: Project,
    version: Version,
    issue_id: str,
    user: User,
    listed: Optional[Callable[[], list[dict]]] = None,
) -> tuple[VersionTicket, bool]:
    """The link of the ticket to the version, checked and saved — ``(link, new)``; Plane is only read here."""
    if version.project_id != project.id:
        raise TicketRefused(f"Verzia {version.version_number} patrí inému projektu.")
    db.execute(select(Project.id).where(Project.id == project.id).with_for_update())
    existing = of_issue(db, issue_id)
    if existing is not None and existing.version_id == version.id:
        return existing, False
    if existing is not None and not _reopened(plane, existing):
        taken = db.get(Version, existing.version_id)
        raise TicketRefused(
            f"Tiket {existing.plane_identifier} už rieši verzia v{taken.version_number if taken else '?'}."
        )
    fix = plane_tickets.fix_of_ticket(db, project.id, issue_id)
    if fix is not None:
        raise TicketRefused(f"Z tohto tiketu už je spustená rýchla oprava v{fix.version_number}.")
    refusal = assign_refusal(db, version)
    if refusal:
        raise TicketRefused(refusal)
    issue, text = project_ticket(plane, project.plane_module_id, project.name, issue_id, listed)
    if existing is not None:
        # DEV-1294: reopened after the PROD deploy that closed it — that version did not solve it, the new one does.
        db.delete(existing)
        db.flush()
    link = VersionTicket(
        version_id=version.id,
        plane_issue_id=issue["id"],
        plane_identifier=plane_tickets.identifier(plane, issue),
        plane_url=plane.ticket_url(issue),
        title=(issue.get("name") or "Tiket z Plane")[:500],
        text=text,
        added_by=user.id,
    )
    db.add(link)
    db.flush()
    return link, True


def _reopened(plane: PlaneGateway, link: VersionTicket) -> bool:
    """DEV-1294 — did a person return the ticket to work after the PROD deploy that closed it (``closed_at``)? Then the
    version did not solve it and the ticket may go into a new one. 31.12.2026 NEX Inbox: the PROD deploy of 2.5.2
    closed DEV-747 as solved by 2.5.0, which had not touched it; back in Todo, the cockpit still refused it („už rieši
    verzia v2.5.0“). A ticket Plane did not close at the deploy (no ``closed_at``) is not reopened — it waits for the
    next PROD deploy."""
    return link.closed_at is not None and not _closed_in_plane(plane, link.plane_issue_id, {})


def _announce(
    db: Session, plane: PlaneGateway, project: Project, version: Version, link: VersionTicket, user: User
) -> Optional[str]:
    """The linked ticket moves in Plane with its comment and carries the version's label (DEV-935) — the warning, if
    any. What Plane refuses for its load is finished later and said to nobody (DEV-1384)."""
    said = plane_followups.follow(
        db,
        plane,
        link.plane_issue_id,
        link.plane_identifier,
        assigned_steps(version, project.name, plane_tickets.person(user)),
        moved=moved_failed(link.plane_identifier),
    )
    return " ".join(said) or None


def removal_refusal(link: VersionTicket, version: Version, *, in_prod: bool) -> Optional[str]:
    """Why the ticket can no longer leave ``version`` — ``None`` while it can (DEV-933).

    The line is the version's PROD deploy (``in_prod``: a successful one at any customer, :func:`prod_versions`), which
    closes its tickets (:func:`close_deployed`) — or the PROD deploy of a newer version that contains it (DEV-621,
    ``closed_at``). A ticket Plane did not close stays open for the next PROD deploy, yet the version solved it. Until
    then the Manažér may take out a ticket the version does not solve — in Príprava, past it, in a built version: the
    Staviteľ works from the approved Špecifikácia, not from the list of tickets. 25.12.2026 the Príprava of NEX Inbox
    2.5.0 asked whether DEV-747 belongs to the version, the Manažér said to a separate one, and the cockpit refused to
    take it out because the Staviteľ already had it — its PROD deploy would have closed a ticket it never solved.
    """
    if in_prod or link.closed_at is not None:
        return (
            f"Verzia {version.version_number} je už nasadená na PROD — tiket {link.plane_identifier} sa z nej "
            "vyradiť nedá."
        )
    return None


def prod_versions(db: Session, project_id) -> set[str]:
    """The numbers of the project's versions deployed to PROD successfully, at any customer."""
    return set(
        db.execute(
            select(DeployEvent.version_number).where(
                DeployEvent.project_id == project_id,
                DeployEvent.environment == "prod",
                DeployEvent.event_type == "deploy",
                DeployEvent.status == "ok",
            )
        ).scalars()
    )


def removable(db: Session, project_id) -> dict[str, object]:
    """``{issue id: version id}`` — the tickets of the project the Manažér may still take out, and of which version
    (DEV-933): what the tab offers is what :func:`remove` takes."""
    in_prod = prod_versions(db, project_id)
    rows = db.execute(
        select(VersionTicket, Version)
        .join(Version, Version.id == VersionTicket.version_id)
        .where(Version.project_id == project_id)
    ).all()
    return {
        link.plane_issue_id: version.id
        for link, version in rows
        if removal_refusal(link, version, in_prod=version.version_number in in_prod) is None
    }


def remove(
    db: Session, plane: PlaneGateway, project: Project, version: Version, issue_id: str, user: User
) -> Optional[str]:
    """Take a ticket the version does not solve out of it — until the version is deployed to PROD (DEV-933); the
    warning, if any.

    Raises:
        TicketRefused: the ticket is not in the version, or the version is already deployed to PROD.
    """
    link = of_issue(db, issue_id)
    if link is None or link.version_id != version.id:
        raise TicketRefused(f"Tiket vo verzii {version.version_number} nie je.")
    refusal = removal_refusal(link, version, in_prod=version.version_number in prod_versions(db, project.id))
    if refusal:
        raise TicketRefused(refusal)
    db.delete(link)
    db.flush()
    # DEV-935: off the ticket; the version's label goes away with its last ticket. DEV-1384: what Plane refuses for its
    # load is finished later and said to nobody.
    label = version_labels.label_of(project.name, version.version_number)
    moves = steps(
        "removed", off=True, version=f"v{version.version_number}", project=project.name, who=plane_tickets.person(user)
    )
    if not version_labels.has_open_tickets(db, project.id, version.version_number):
        moves.append(plane_followups.delete_label(label, project.id, version.version_number))
    said = plane_followups.follow(
        db, plane, link.plane_issue_id, link.plane_identifier, moves, moved=moved_failed(link.plane_identifier)
    )
    return " ".join(said) or None


def cancel_failed(identifier: str, why: str) -> str:
    """DEV-492 — the sentence when a ticket of a cancelled version did not go back to Todo."""
    return f"Verzia je zrušená, ale tiket {identifier} sa v Plane nevrátil do Todo: {why}"


@dataclass(frozen=True)
class Deployed:
    """A ticket of a version just deployed to PROD — plain data, safe to hand to a thread."""

    link_id: object
    issue_id: str
    identifier: str
    #: DEV-621 — the older version that solved the ticket („v1.11.0“) when the deployed version contains it.
    within: Optional[str] = None


@dataclass(frozen=True)
class Older:
    """DEV-621 — an older finished version of the project whose tickets are still open, with the commit a deploy of it
    would build (``None`` when it has none) — plain data, safe to hand to a thread."""

    number: str
    commit: Optional[str]
    tickets: tuple[Deployed, ...]


def older_open(db: Session, version: Version, commit_of: Callable[[Session, object], tuple]) -> list[Older]:
    """The project's other finished versions whose tickets no PROD deploy has closed yet — the candidates a PROD
    deploy of ``version`` may contain (DEV-621). ``commit_of`` is ``orchestrator.deployable_commit``."""
    rows = db.execute(
        select(VersionTicket, Version)
        .join(Version, Version.id == VersionTicket.version_id)
        .where(
            Version.project_id == version.project_id,
            Version.id != version.id,
            Version.status.in_(("done", "released")),
            VersionTicket.closed_at.is_(None),
        )
        .order_by(Version.created_at, VersionTicket.plane_identifier)
    ).all()
    grouped: dict[object, tuple[Version, list[Deployed]]] = {}
    for link, older in rows:
        grouped.setdefault(older.id, (older, []))[1].append(
            Deployed(link.id, link.plane_issue_id, link.plane_identifier)
        )
    return [
        Older(older.version_number, commit_of(db, older.id)[0], tuple(tickets)) for older, tickets in grouped.values()
    ]


def contained(repo: Path, commit: str, older: list[Older]) -> list[Deployed]:
    """The tickets of the ``older`` versions the deployed ``commit`` contains — git decides (the older version's
    commit is its ancestor), never the order of the numbers; a version git cannot tell about keeps its tickets open.
    Blocking (git)."""
    from backend.services.orchestrator import is_ancestor

    return [
        replace(ticket, within=f"v{o.number}")
        for o in older
        if o.commit and is_ancestor(str(repo), o.commit, commit)
        for ticket in o.tickets
    ]


def deployed_tickets(db: Session, version_id) -> list[Deployed]:
    """The version's tickets not closed yet — a second PROD deploy closes nothing again."""
    rows = db.execute(
        select(VersionTicket).where(VersionTicket.version_id == version_id, VersionTicket.closed_at.is_(None))
    ).scalars()
    return [Deployed(r.id, r.plane_issue_id, r.plane_identifier) for r in rows]


#: DEV-1344 — why a round stopped before Plane said anything against it: its time ran out.
OUT_OF_TIME = "Plane nestihol všetko v jednom kole."


@dataclass
class Closing:
    """What one round of :func:`close_deployed` did — plain data, safe to hand back from a thread (DEV-1344)."""

    #: The link ids of the tickets now Done (or found Done in Plane), and their identifiers.
    closed: list[object] = field(default_factory=list)
    closed_names: list[str] = field(default_factory=list)
    #: The tickets still open, in the order they were to be closed.
    left: list[Deployed] = field(default_factory=list)
    #: The last reason Plane gave — ``None`` when it gave none.
    why: Optional[str] = None
    #: The round stopped on Plane's load (429) or its time — the rest is for the next round, no failure of its own.
    busy: bool = False


def close_deployed(
    plane_factory,
    tickets: list[Deployed],
    *,
    version: str,
    customer: str,
    older: tuple[Older, ...] | list[Older] = (),
    repo: Optional[Path] = None,
    commit: Optional[str] = None,
    until: Optional[float] = None,
    check_first: bool = False,
) -> Closing:
    """Move every ticket of a version deployed to PROD to Done, and (DEV-621) the tickets of the ``older`` versions its
    ``commit`` in ``repo`` contains. A contained ticket already closed in Plane (by hand, or a version that went to PROD
    before the cockpit closed tickets) is only recorded, without a comment. Blocking (git, Plane).

    DEV-1344 — the round stops at Plane's first 429 and when ``until`` (``time.monotonic()``) passes: every further
    request would only be refused and keep Plane loaded. 01.01.2027 the PROD deploy of NEX DualBook 1.0.0 asked about
    52 tickets, all refused. What is left is finished by :mod:`backend.services.prod_plane`, with ``check_first``: a
    ticket of the version itself already closed in Plane (a round cut off after Plane took it) is only recorded too."""
    tickets = list(tickets) + (contained(repo, commit, list(older)) if older and repo and commit else [])
    if not tickets:
        return Closing()
    try:
        plane = plane_factory()
    except PlaneError as exc:
        return Closing(left=tickets, why=str(exc), busy=isinstance(exc, PlaneThrottled))
    done = Closing()
    groups: dict[str, tuple[str, str]] = {}
    for n, ticket in enumerate(tickets):
        if until is not None and time.monotonic() >= until:
            done.left.extend(tickets[n:])
            done.why, done.busy = done.why or OUT_OF_TIME, True
            break
        try:
            if ticket.within is None and not (check_first and _closed_in_plane(plane, ticket.issue_id, groups)):
                _move(plane, ticket.issue_id, "deployed", version=version, customer=customer)
            elif ticket.within is not None and not _closed_in_plane(plane, ticket.issue_id, groups):
                _move(plane, ticket.issue_id, "contained", older=ticket.within, version=version, customer=customer)
        except PlaneThrottled as exc:
            done.left.extend(tickets[n:])
            done.why, done.busy = str(exc), True
            break
        except PlaneError as exc:
            done.left.append(ticket)
            done.why = str(exc)
        else:
            done.closed.append(ticket.link_id)
            done.closed_names.append(ticket.identifier)
    return done


def _closed_in_plane(plane: PlaneGateway, issue_id: str, groups: dict[str, tuple[str, str]]) -> bool:
    """Is the ticket in a closed column (its group ``completed`` or ``cancelled``, whatever the column is called)?
    ``groups`` keeps the register's columns for the whole round."""
    state = plane.get_ticket(issue_id).get("state")
    if state not in groups:
        # DEV-1384: after the ticket — a column it names and the kept ones lack is read anew.
        groups.update(plane.state_names())
    return groups.get(state, ("", ""))[1] in ("completed", "cancelled")


def closed_in_plane(plane: PlaneGateway, issue_id: str, groups: dict[str, tuple[str, str]]) -> bool:
    """Is the ticket in a closed column — for another service following tickets its own way (DEV-624)."""
    return _closed_in_plane(plane, issue_id, groups)


def mark_closed(db: Session, link_ids: list[object]) -> None:
    now = datetime.now(timezone.utc)
    for link_id in link_ids:
        link = db.get(VersionTicket, link_id)
        if link is not None and link.closed_at is None:
            link.closed_at = now
    if link_ids:
        db.flush()


# ── DEV-622: a built version's tickets go to In Review ───────────────────────────────────────────────────────────


def mark_built(db: Session, version_id) -> None:
    """The version's build reached Hotovo — its open tickets are due to go to In Review. Written in the same step as
    Hotovo; Plane is told later and apart (:func:`follow_reviews_once`): a build never waits for it or fails on it."""
    now = datetime.now(timezone.utc)
    links = [link for link in for_version(db, version_id) if link.closed_at is None and link.built_at is None]
    for link in links:
        link.built_at = now
    if links:
        db.flush()


@dataclass(frozen=True)
class Built:
    """A ticket of a built version Plane has not been told about yet — plain data, safe to hand to a thread."""

    link_id: object
    issue_id: str
    identifier: str
    version: str


def review_due(db: Session) -> list[Built]:
    """The tickets of built versions still to be moved to In Review — not closed by a PROD deploy meanwhile."""
    rows = db.execute(
        select(VersionTicket, Version.version_number)
        .join(Version, Version.id == VersionTicket.version_id)
        .where(
            VersionTicket.built_at.is_not(None),
            VersionTicket.review_followed_at.is_(None),
            VersionTicket.closed_at.is_(None),
        )
        .order_by(VersionTicket.built_at, VersionTicket.plane_identifier)
    ).all()
    return [Built(link.id, link.plane_issue_id, link.plane_identifier, f"v{number}") for link, number in rows]


def follow_built(plane_factory, due: list[Built]) -> tuple[list[object], list[str]]:
    """Move each ticket of a built version to In Review with a comment — ``(followed link ids, sentences of those that
    did not follow)``. A ticket closed in Plane meanwhile is not moved, one gone from Plane is not asked again; both
    count as followed. Any other failure leaves the ticket due for the next pass. Blocking (Plane)."""
    if not due:
        return [], []
    try:
        plane = plane_factory()
    except PlaneError as exc:
        return [], [f"Tikety postavených verzií sa do In Review neposunuli: {exc}"]
    followed: list[object] = []
    warnings: list[str] = []
    groups: dict[str, tuple[str, str]] = {}
    for ticket in due:
        try:
            if not _closed_in_plane(plane, ticket.issue_id, groups):
                _move(plane, ticket.issue_id, "built", version=ticket.version)
        except PlaneNotFound:
            warnings.append(f"Tiket {ticket.identifier} verzie {ticket.version} v Plane už nie je.")
            followed.append(ticket.link_id)
        except PlaneError as exc:
            warnings.append(f"Tiket {ticket.identifier} sa po stavbe verzie {ticket.version} neposunul: {exc}")
        else:
            followed.append(ticket.link_id)
    return followed, warnings


def mark_followed(db: Session, link_ids: list[object]) -> None:
    now = datetime.now(timezone.utc)
    for link_id in link_ids:
        link = db.get(VersionTicket, link_id)
        if link is not None and link.review_followed_at is None:
            link.review_followed_at = now
    if link_ids:
        db.flush()


async def follow_reviews_once(db: Session) -> list[str]:
    """One pass of the review follow: Plane is asked off the event loop; what followed is committed — the sentences of
    those that did not (they stay due)."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking

    due = review_due(db)
    if not due:
        return []
    try:
        followed, warnings = await run_blocking(follow_built, plane_tickets.gateway, due, cap=120)
    except BlockingWorkTimedOut:
        return ["Tikety postavených verzií sa do 2 minút do In Review neposunuli — Plane neodpovedal."]
    mark_followed(db, followed)
    db.commit()
    return warnings
