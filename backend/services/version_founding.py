"""DEV-1329 — the proposal of a new version from what the project has, and the one-click founding of what the person
confirmed.

The rule itself is :mod:`backend.services.version_proposal`; this module gathers its inputs — the picked tickets from
Plane (their type and work kind, whether the cockpit filed them from a test in UAT, whether one is a version's brief,
what they depend on), the upgrades the project is offered (DEV-1330) and the project's numbers — and founds: it
recomputes the proposal, refuses a changed field without a reason, refuses a Zadanie that would overwrite a different
one, takes the upgrades the person marked, founds by the path of the regular version or of the fast fix, puts the
tickets in and records the proposal, the choice and the reasons. Nothing is founded when an upgrade fails.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.version_proposal import VersionProposal
from backend.db.models.versions import Version
from backend.schemas.version import VersionCreate
from backend.services import delivery_statement, fast_fix, library_offers, library_upgrades, nexshared, plane_tickets
from backend.services import version as version_service
from backend.services import version_proposal as rule
from backend.services.plane_gateway import PlaneError, PlaneGateway

REASON_MISSING = "Zmenil si návrh bez dôvodu — napíš pri každej zmene, prečo: {fields}."
FAST_FIX_NUMBER = "Rýchla oprava dostane číslo {number} — určuje ho posledná hotová verzia, iné mať nemôže."
NO_FAST_FIX = "Rýchla oprava tu nie je možná — projekt nemá hotovú verziu, ktorú by opravila."
UPGRADE_FAILED = "Verzia sa nezaložila — povýšenie {label} na {target} sa nepodarilo: {why}"
UPGRADE_UNSAVED = (
    "Verzia sa nezaložila — povýšenie {label} na {target} sa zapísalo do súborov projektu, ale do gitu sa nepodarilo "
    "uložiť. Ulož alebo zahoď neuložené zmeny projektu a založ verziu znova."
)
NOT_OFFERED = "Povýšenie {package} projekt nemá ponúknuté — návrh sa medzitým zmenil, pozri ho znova."


class FoundingRefused(Exception):
    """Nothing was founded — ``status_code`` for the route, ``detail`` the sentence (or the clash of a Zadanie)."""

    def __init__(self, status_code: int, detail: object) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


# ── the inputs ────────────────────────────────────────────────────────────────────────────────────────────────────


def _waits_for(gateway: PlaneGateway, issue_id: str, open_by_id: dict, picked: set[str]) -> tuple[str, ...]:
    """The unfinished tickets *issue_id* depends on that are not picked with it („Závisí od“, Plane's „blocked by“).
    A note only — when Plane does not say, nothing is noted."""
    try:
        blockers = gateway.blocked_by(issue_id)
    except PlaneError:
        return ()
    waiting = []
    for blocker in blockers:
        if blocker in picked:
            continue
        ticket = open_by_id.get(blocker)
        if ticket is not None:
            waiting.append(ticket.identifier)
            continue
        try:
            issue = gateway.get_ticket(blocker)
        except PlaneError:
            continue
        _state, group = gateway.state_names().get(issue.get("state"), ("", ""))
        if group not in plane_tickets.CLOSED_GROUPS:
            waiting.append(plane_tickets.identifier(gateway, issue))
    return tuple(waiting)


def proposal_tickets(db: Session, gateway: PlaneGateway, project: Project, ticket_ids: list[str]) -> list[rule.Ticket]:
    """The picked tickets as the rule reads them — from the project's open tickets in Plane, in the order picked. A
    picked id that is no open ticket of the project is left to the founding, which refuses it with the sentence why."""
    if not ticket_ids:
        return []
    listed = plane_tickets.project_tickets(db, gateway, project, closed=False)
    open_by_id = {t.issue_id: t for t in listed.tickets}
    picked = set(ticket_ids)
    tickets = []
    for issue_id in dict.fromkeys(ticket_ids):
        t = open_by_id.get(issue_id)
        if t is None:
            continue
        tickets.append(
            rule.Ticket(
                issue_id=t.issue_id,
                identifier=t.identifier,
                ticket_type=t.ticket_type,
                work_kind=t.work_kind,
                uat=t.uat_origin,
                brief_of=t.brief_of,
                waits_for=_waits_for(gateway, t.issue_id, open_by_id, picked),
            )
        )
    return tickets


def _offer(offered: dict) -> rule.Offer:
    """An upgrade the project is offered (:func:`library_offers.offered`) as the rule reads it (DEV-1330)."""
    return rule.Offer(
        package=offered["package"],
        label=offered["label"],
        current=offered["current"],
        target=offered["target"],
        changes_behavior=bool(offered["summary"]["changes_behavior"]),
        manager=tuple(e["manager"] for e in reversed(offered["changelog"]) if e.get("manager")),
        undescribed=tuple(offered["summary"]["undescribed"]),
        # DEV-1367: what the app has to add, release by release — a marked upgrade asking for it is a regular version.
        app_adds=tuple(f"{a['text']} ({a['version']})" for a in offered["summary"].get("app_adds") or []),
    )


def project_numbers(db: Session, project: Project) -> tuple[list[str], Optional[str]]:
    """The project's version numbers and the number of its latest finished version (``None`` without one)."""
    numbers = list(db.execute(select(Version.version_number).where(Version.project_id == project.id)).scalars())
    try:
        latest = fast_fix.latest_finished_version(db, project.id).version_number
    except ValueError:
        latest = None
    return numbers, latest


@dataclass(frozen=True)
class Asked:
    """What the person marked: the tickets, the intent, the significant change and the upgrades — none is marked for
    him (DEV-1367)."""

    ticket_ids: list[str] = field(default_factory=list)
    intent: str = ""
    major: bool = False
    accepted: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Proposed:
    proposal: rule.Proposal
    tickets: list[rule.Ticket]
    offers: list[rule.Offer]
    #: Each offered package's changelog and summary as the screen shows them (DEV-1330).
    release_notes: dict[str, dict]


def propose(db: Session, project: Project, asked: Asked, gateway: Optional[PlaneGateway] = None) -> Proposed:
    """The proposal for what the person marked — the one the screen shows and the founding recomputes."""
    # Plane is asked only when a ticket was picked (DEV-1109): a version without tickets is proposed, Plane or not.
    tickets = (
        proposal_tickets(db, gateway or plane_tickets.gateway(), project, asked.ticket_ids) if asked.ticket_ids else []
    )
    offered = library_offers.offered(project)
    offers = [_offer(o) for o in offered]
    numbers, latest = project_numbers(db, project)
    proposal = rule.propose(
        tickets,
        offers=offers,
        numbers=numbers,
        latest_finished=latest,
        intent=asked.intent,
        major=asked.major,
        accepted=asked.accepted,
    )
    release_notes = {o["package"]: {"changelog": o["changelog"], "summary": o["summary"]} for o in offered}
    return Proposed(proposal, tickets, offers, release_notes)


# ── the founding ──────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Confirmed:
    """What the person confirms: what he marked, what he chose, why he changed what he changed, and for a regular
    version its name, target date and how its Zadanie may meet one on disk (ICCINT-71, DEV-40)."""

    asked: Asked
    chosen: rule.Choice
    reasons: dict[str, str] = field(default_factory=dict)
    name: Optional[str] = None
    target_date: Optional[object] = None
    replace_existing: bool = False
    based_on: Optional[str] = None


@dataclass
class Founded:
    version: Version
    changed: list[dict]
    upgraded: list[str]


def _check_choice(proposed: Proposed, confirmed: Confirmed) -> list[dict]:
    chosen = confirmed.chosen
    if chosen.kind not in rule.KINDS or chosen.work_kind not in (rule.FIX, rule.CHANGE, rule.GIFT):
        raise FoundingRefused(422, "Druh verzie alebo druh práce nie je jeden z tých, ktoré NEX Studio Visual pozná.")
    offered = {u.package for u in proposed.proposal.upgrades}
    for package in confirmed.asked.accepted:
        if package not in offered:
            raise FoundingRefused(409, NOT_OFFERED.format(package=package))
    if chosen.kind == rule.FAST_FIX:
        number = proposed.proposal.numbers.get(rule.FAST_FIX)
        if number is None:
            raise FoundingRefused(400, NO_FAST_FIX)
        if chosen.version_number != number.value:
            raise FoundingRefused(400, FAST_FIX_NUMBER.format(number=number.value))
    changed = rule.overrides(proposed.proposal, chosen, confirmed.reasons)
    missing = rule.missing_reasons(changed)
    if missing:
        raise FoundingRefused(400, REASON_MISSING.format(fields=", ".join(rule.FIELD_WORDS[f] for f in missing)))
    return changed


def _take_upgrades(db: Session, project: Project, proposed: Proposed) -> list[str]:
    """The upgrades the person marked, the template first; the first that fails stops the founding."""
    done = []
    for upgrade in proposed.proposal.upgrades:
        if not upgrade.accepted:
            continue
        try:
            committed = library_offers.accept(db, project, upgrade.package, upgrade.target)
        except library_offers.UpgradeRefused as exc:
            raise FoundingRefused(
                exc.status_code, UPGRADE_FAILED.format(label=upgrade.label, target=upgrade.target, why=exc)
            ) from exc
        if not committed:
            raise FoundingRefused(409, UPGRADE_UNSAVED.format(label=upgrade.label, target=upgrade.target))
        done.append(upgrade.package)
    return done


def found(db: Session, project: Project, user: User, confirmed: Confirmed, put_tickets) -> Founded:
    """Found the version the person confirmed. *put_tickets* ``(version, ticket_ids)`` puts the picked tickets in by
    the path of „Zaradiť do verzie“ (raises to refuse). Only flushes — the caller commits, or rolls back on a refusal.

    Raises:
        FoundingRefused: a changed field without its reason, a choice the rule does not allow, a Zadanie that would
            overwrite a different one, an upgrade that failed — nothing is founded.
    """
    # DEV-1329: the upgrades are taken from what GitHub says now — the page's proposal may rest on an older answer.
    with nexshared.fresh_releases():
        proposed = propose(db, project, confirmed.asked)
    changed = _check_choice(proposed, confirmed)
    chosen = confirmed.chosen
    intent = confirmed.asked.intent.strip()
    regular = chosen.kind == rule.REGULAR
    if regular and intent:
        clash = version_service.zadanie_clash(
            db,
            project.id,
            chosen.version_number,
            intent,
            replace_existing=confirmed.replace_existing,
            based_on=confirmed.based_on,
        )
        if clash is not None:
            raise FoundingRefused(409, clash)
    if regular:
        version = version_service.create(
            db,
            project.id,
            VersionCreate(
                version_number=chosen.version_number,
                name=confirmed.name or None,
                description=intent or None,
                target_date=confirmed.target_date,
                work_kind=chosen.work_kind,
            ),
            user.id,
        )
    else:
        version = fast_fix.create_patch_version(db, project_id=project.id, user_id=user.id, work_kind=chosen.work_kind)
    # The version row is checked and flushed first (a taken number moves no file); Plane hears of the tickets only
    # after the upgrades went through (DEV-1109: no ticket says it is in a version that is not there).
    upgraded = _take_upgrades(db, project, proposed)
    put_tickets(version, confirmed.asked.ticket_ids)
    if regular:
        # DEV-440: without the person's words the cockpit writes the Zadanie of the libraries that rose since the
        # previous finished version — taken now or before; what the person wrote is never replaced.
        brief = intent or _upgrade_brief(db, project, version)
        if brief:
            version_service.write_zadanie(
                db, version.id, brief, replace_existing=confirmed.replace_existing, based_on=confirmed.based_on
            )
    db.add(
        VersionProposal(
            version_id=version.id,
            proposed=proposed.proposal.as_dict(),
            chosen={
                "kind": chosen.kind,
                "version_number": chosen.version_number,
                "work_kind": chosen.work_kind,
                "upgrades": sorted(u.package for u in proposed.proposal.upgrades if u.accepted),
            },
            overrides=changed,
            created_by=user.id,
        )
    )
    db.flush()
    return Founded(version, changed, upgraded)


def _upgrade_brief(db: Session, project: Project, version: Version) -> Optional[str]:
    """DEV-440 — a version that only upgrades gets its Zadanie written from the change notes, as the page wrote it;
    never over a Zadanie already prepared in the version's folder (ICCINT-90)."""
    if not project.source_path:
        return None
    prepared, _path = version_service.peek_zadanie(db, project.id, version.version_number)
    if prepared.strip():
        return None
    found_upgrades = library_upgrades.upgrades(Path(project.source_path), delivery_statement.base_plan(db, version))
    return library_upgrades.founding_brief(found_upgrades)


def recorded(db: Session, version_id) -> Optional[VersionProposal]:
    """The proposal recorded when the version was founded, or ``None`` (founded before DEV-1329 or another way)."""
    return db.execute(select(VersionProposal).where(VersionProposal.version_id == version_id)).scalar_one_or_none()
