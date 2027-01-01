"""What the manager tried in UAT, what does not work, and what an acceptance records about it (DEV-91).

12.10.2026 the Director, with the UAT test guide (DEV-90): tick off each change he tried, see at the acceptance how much
of the version he tested, and turn a change that does not work into a fast fix. The changes to try are the sections of
the version's test guide — for a version from before the guide, the changes of its release note. One rule, read by the
UAT panel, the acceptance prompt and the acceptance record alike (:func:`progress`).
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NamedTuple, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import LIVE, SkusacResult, SkusacRun
from backend.db.models.uat_check import BROKEN, POSTPONED, TESTED, UatCheck
from backend.db.models.uat_prod_move import UatProdMove
from backend.db.models.versions import Version
from backend.services import delivery_statement, uat_guide
from backend.services.people import person_name

STATUSES = (TESTED, BROKEN, POSTPONED)

UNKNOWN_ITEM = "Takú zmenu návod tejto verzie nemá — obnov stránku."
#: DEV-981 — who recorded a change Tester UAT tried: the record names it as a person's names the person.
SKUSAC = "Tester UAT"
#: DEV-690 — a change is postponed only with why: the acceptance names it, and whoever tries it later reads the reason.
POSTPONED_WITHOUT_WHY = "Napíš, prečo sa zmena teraz vyskúšať nedá."
#: DEV-690 — why a change waits: the app its card needs (``Predpoklad:``) does not run that version in the customer's
#: UAT.
WAITS_FOR = "čaká na {app} {version} v UAT — {now}"
WAITS_NOW_RUNS = "teraz tam beží {running}"
WAITS_NOT_THERE = "u zákazníka tam nebeží"
#: DEV-727 — a change tried at the moment of a deployment: in UAT the version already runs.
AT_DEPLOY_WAITS = (
    "skúša sa pri nasadení na PROD — kroky pred nasadením a po ňom sa v UAT, kde verzia už beží, urobiť nedajú; "
    "obrazovka PROD ich ponúkne pri nasadení"
)
#: DEV-749 — a change that can be tried only from a day on („Kedy: od 1. 1. 2027“).
WAITS_FROM = "skúša sa až od {day} — dovtedy sa urobiť nedá; NEX Studio Visual ju v ten deň ponúkne"
#: DEV-750 — a change an older version describes and a newer one changed: its card is not offered.
REPLACED = "nahradená zmenou „{title}“ verzie {version} — skúša sa tá"
#: DEV-1325 — why a card of an earlier version the customer's UAT carries is carried no more: the guide of that version,
#: as the code in UAT has it, has no such card — a later version removed it.
REMOVED = "Kartu vyradila verzia {by} z návodu verzie {version}."


class Replaced(str):
    """DEV-1098 — why a card a newer version replaced by its card is not tried (:data:`REPLACED`). Wherever a reason is
    read (Tester UAT leaves the card out by it), it is the sentence; :func:`progress` leaves the card out of the list
    (DEV-1124, :func:`is_replaced`)."""

    def __new__(cls, title: str, version: str) -> Replaced:
        return super().__new__(cls, REPLACED.format(title=title, version=version))


#: DEV-769 — what a UAT tester may not record: the Manažér decides what waits, and a record of somebody else stays.
TESTER_POSTPONES = "Odložiť skúšku smie len Manažér — tester zapíše „Vyskúšané“ alebo „Nefunguje“."
TESTER_OVER_POSTPONED = "Túto zmenu odložil Manažér — tester jeho rozhodnutie neprepíše."
TESTER_TAKES_BACK_FOREIGN = "Späť smie tester vziať len svoj vlastný záznam."
REPLACED_BY_NOTE = "nahradená: {why}"


class ReplacedByNote(str):
    """DEV-1124 — why a card the project's note of replacements (:data:`uat_guide.SUPPLEMENT_PATH`) replaced by a
    sentence is not tried (:data:`REPLACED_BY_NOTE`); no newer card is named, so nothing could ever make it green."""


class MovedToProd(str):
    """DEV-1331 — why a card the Manažér marked „Vyskúša sa v PROD“ waits (:mod:`backend.services.uat_prod_moves`): its
    value is :data:`AT_DEPLOY_WAITS`, so every reader of the waits takes it as a card tried at the deployment to PROD —
    apart from the UAT list and not counted by the acceptance (:func:`progress`), left out by Tester UAT, recorded at
    the deployment (the route of the UAT checks) — and it carries the Manažér's reason (``reason``)."""

    reason: str

    def __new__(cls, reason: str) -> MovedToProd:
        moved = super().__new__(cls, AT_DEPLOY_WAITS)
        moved.reason = reason
        return moved


def moved_to_prod(db: Session, customer_id: uuid.UUID, version_id: uuid.UUID) -> dict[str, UatProdMove]:
    """DEV-1331 — the cards of the version the Manažér marked „Vyskúša sa v PROD“ at the customer, by their title's key
    (:func:`title_key`)."""
    return {
        title_key(row.item): row
        for row in db.execute(
            select(UatProdMove).where(UatProdMove.customer_id == customer_id, UatProdMove.version_id == version_id)
        ).scalars()
    }


def is_replaced(reason: Optional[str]) -> bool:
    """DEV-1124 — the reason says a newer version replaced the card — by its card (:class:`Replaced`) or by a sentence
    of the project's note (:class:`ReplacedByNote`)."""
    return isinstance(reason, (Replaced, ReplacedByNote))


#: DEV-1130 — „Akceptovať“ only when every card to try in UAT is „Vyskúšané“ (one the same for all, green at another
#: customer, counts — DEV-634; a card tried at the deployment to PROD does not count — DEV-1124). 30.12.2026 NEX Finance
#: 1.0.0 at MÁGERSTAV was accepted with three cards „Nefunguje“. The Director: „Verzia bude pripravená na PROD ak je
#: všetko zelené.“
NOT_ALL_GREEN = "Akceptovať sa dá, až keď sú v UAT všetky karty vyskúšané — zostáva {left} z {total}: {what}."
#: DEV-595 — 02.12.2026 checks of Orthodox Typikon 1.1.1 were recorded at SKIT o.z. before 1.1.1 reached its UAT; what
#: was tried was 1.1.0. ``running`` is „ (beží tam 1.1.0)“, or empty without a UAT installation.
NOT_ON_UAT = (
    "Verzia {version} v UAT u zákazníka {customer} nebeží{running} — skúška sa zapisuje len pre verziu, ktorá tam je "
    "nasadená."
)


@dataclass
class Check:
    item: str
    status: str
    note: Optional[str]
    checked_by: Optional[str]
    updated_at: datetime
    #: DEV-550 — was it clear without an explanation; ``None`` when not asked.
    clear: Optional[bool] = None
    #: DEV-634 — a change the same at every customer, recorded at another customer of the version (its name).
    from_customer: Optional[str] = None
    #: DEV-839 — the account that recorded it; ``checked_by`` is the person's name, which is not the user name.
    checked_by_id: Optional[uuid.UUID] = None
    #: DEV-981 — recorded by Tester UAT: its result, the words on the screen that show it, and whether a screenshot is
    #: kept (``GET /skusac/results/{id}/screenshot``).
    skusac_result_id: Optional[uuid.UUID] = None
    quote: Optional[str] = None
    has_screenshot: bool = False
    #: The ticket „Nefunguje v UAT“ Tester filed for the change, or why it could not.
    ticket: Optional[str] = None
    ticket_error: Optional[str] = None


@dataclass
class Progress:
    """The changes of a version and what the manager recorded for each, in the guide's order."""

    items: list[str] = field(default_factory=list)
    checks: dict[str, Check] = field(default_factory=dict)
    #: DEV-690 — the changes without a record that wait for the app their card needs, and why.
    waiting: dict[str, str] = field(default_factory=dict)
    #: DEV-995 — a card carried into a newer version: what was recorded for it before that version came to UAT. The
    #: card waits to be tried again; the record is its history, not its result.
    previous: dict[str, Check] = field(default_factory=dict)
    #: DEV-1124 — the cards tried at the deployment to PROD („Kedy: pri nasadení“, DEV-727), apart from ``items``: the
    #: UAT page shows them at the end of its list in grey, and „everything green“ in UAT does not count them. Their
    #: records are among ``checks`` — the PROD page reads them there.
    at_deploy: list[str] = field(default_factory=list)
    #: DEV-1331 — of ``at_deploy``, the cards the Manažér marked „Vyskúša sa v PROD“, with why (:class:`MovedToProd`).
    moved: dict[str, str] = field(default_factory=dict)

    @property
    def tested(self) -> int:
        return sum(1 for i in self.items if i in self.checks and self.checks[i].status == TESTED)

    @property
    def untested(self) -> list[str]:
        """The changes still to try — neither recorded nor waiting (DEV-690)."""
        return [i for i in self.items if i not in self.checks and i not in self.waiting]

    @property
    def postponed(self) -> list[str]:
        """DEV-690 — the changes the Manažér could not try now, the note says why."""
        return [i for i in self.items if i in self.checks and self.checks[i].status == POSTPONED]

    @property
    def broken(self) -> list[str]:
        return [i for i in self.items if i in self.checks and self.checks[i].status == BROKEN]

    @property
    def elsewhere(self) -> list[str]:
        """DEV-634 — the changes the same at every customer, recorded at another customer."""
        return [i for i in self.items if i in self.checks and self.checks[i].from_customer]

    @property
    def unclear(self) -> list[str]:
        """DEV-550 — the changes that work but were not clear to the person."""
        return [i for i in self.items if i in self.checks and self.checks[i].clear is False]


def today() -> date:
    """The day a change's „Kedy: od …“ is compared with — one place for the tests to move."""
    return datetime.now(UTC).date()


def _said(day: date) -> str:
    return f"{day.day}. {day.month}. {day.year}"


def title_key(title: str) -> str:
    """A card's title as two guides that name the same card agree on it — spaces and letter case aside."""
    return " ".join(title.split()).casefold()


def _same_title(a: str, b: str) -> bool:
    return title_key(a) == title_key(b)


def replaced_in(db: Session, version: Version, repo: Path) -> dict[str, str]:
    """DEV-750 — the cards of *version* a newer finished version of the project replaces („Nahrádza: <nadpis>
    (<verzia>)“ in its guide), or the project's note of replacements (:data:`uat_guide.SUPPLEMENT_PATH`, as the project
    has it now) names; with why. 14.12.2026 NEX DualBook: cards of 0.1.0–0.4.0 described „Správa“, „Zmeniť“ and three
    themes, which 0.3.0–0.5.0 had changed — the Manažér would have written them down as not working."""
    from backend.db.models.pipeline import PipelineState
    from backend.services.deploy import VERIFIED_STAGE
    from backend.services.version import number_order_key

    mine = number_order_key(version.version_number)
    newer = [
        v
        for v in db.execute(
            select(Version)
            .join(PipelineState, PipelineState.version_id == Version.id)
            .where(Version.project_id == version.project_id, PipelineState.current_stage == VERIFIED_STAGE)
        ).scalars()
        if number_order_key(v.version_number) > mine
    ]
    out: dict[str, str] = {}
    for other in sorted(newer, key=lambda v: number_order_key(v.version_number)):
        sha, _source = delivery_statement.delivered_commit(db, other, repo)
        found = uat_guide.for_commit(repo, other.version_number, sha, earlier=other.graduated_from)
        if found.source != uat_guide.GUIDE:
            continue
        for section in found.guide.sections:
            for title, old in section.replaced:
                if old == version.version_number:
                    out.setdefault(title, Replaced(section.title, other.version_number))
    note = uat_guide.read_at(repo, "HEAD", uat_guide.SUPPLEMENT_PATH)
    for section in uat_guide.parse(note or "").sections:
        for title, old in section.replaced:
            if old == version.version_number:
                out.setdefault(title, ReplacedByNote(REPLACED_BY_NOTE.format(why=section.title)))
    return out


def scope_for(
    db: Session, version: Version, repo: Path
) -> tuple[list[str], set[str], dict[str, tuple[str, str]], dict[str, str]]:
    """The changes to try — the guide's sections, else the release note's changes, of the commit that was verified —
    (DEV-634) those the guide calls the same at every customer and (DEV-690) what app in what version each change
    needs in the customer's UAT, from one reading of the guide. A version without a guide has none the same for all:
    everything is tried at each. DEV-727 — and the changes that wait, with why: tried at the moment of a deployment,
    (DEV-749) tried only from a day on, (DEV-750) replaced by a newer version."""
    sha, _source = delivery_statement.delivered_commit(db, version, repo)
    found = uat_guide.for_commit(repo, version.version_number, sha, earlier=version.graduated_from)  # DEV-1336
    if found.source != uat_guide.GUIDE:
        return list(found.changes), set(), {}, {}
    sections = found.guide.sections
    waits: dict[str, str] = {s.title: AT_DEPLOY_WAITS for s in sections if s.at_deploy}
    for s in sections:
        if s.title not in waits and s.available_from is not None and today() < s.available_from:
            waits[s.title] = WAITS_FROM.format(day=_said(s.available_from))
    replaced = replaced_in(db, version, repo)
    for s in sections:
        why = next((reason for title, reason in replaced.items() if _same_title(title, s.title)), None)
        if why is not None:
            waits[s.title] = why
    return (
        [s.title for s in sections],
        {s.title for s in sections if s.same_for_all is True},
        {s.title: s.prerequisite for s in sections if s.prerequisite is not None},
        waits,
    )


def waiting_for(db: Session, customer_id: uuid.UUID, requires: Mapping[str, tuple[str, str]]) -> dict[str, str]:
    """DEV-690 — the changes whose card needs another app of the cockpit in a version the customer's UAT does not run
    yet, and why. An app the cockpit does not know by that name is not waited for: the cockpit cannot tell, and the
    Manažér postpones the change himself when it cannot be tried."""
    if not requires:
        return {}
    from backend.services import deploy, deploy_readiness  # deploy reads the UAT checks — asked only here
    from backend.services.version import number_order_key

    customer = db.get(Customer, customer_id)
    if customer is None:
        return {}
    projects = {p.name.casefold(): p for p in db.execute(select(Project)).scalars()}
    out: dict[str, str] = {}
    for item, (app, least) in requires.items():
        project = projects.get(app.casefold())
        if project is None:
            continue
        theirs = deploy_readiness.same_customer(db, project, customer)
        running = deploy.current_version(db, theirs.id, "uat") if theirs is not None else None
        if running is not None and number_order_key(running) >= number_order_key(least):
            continue
        now = WAITS_NOW_RUNS.format(running=running) if running else WAITS_NOT_THERE
        out[item] = WAITS_FOR.format(app=project.name, version=least, now=now)
    return out


def _person(user: Optional[User]) -> Optional[str]:
    return person_name(user)


#: The evidence of a record by Tester UAT, without the screenshot's bytes — only whether there is one.
_EVIDENCE = (
    SkusacResult.quote,
    SkusacResult.screenshot.isnot(None).label("has_screenshot"),
    SkusacResult.ticket,
    SkusacResult.ticket_error,
)


def _check(
    row: UatCheck,
    user: Optional[User],
    quote: Optional[str],
    shot: Optional[bool],
    ticket: Optional[str],
    ticket_error: Optional[str],
    **more,
) -> Check:
    """The evidence comes from the result the record points at (:data:`_EVIDENCE`) — none for a person's record."""
    return Check(
        item=row.item,
        status=row.status,
        note=row.note,
        checked_by=SKUSAC if row.skusac_result_id is not None else _person(user),
        checked_by_id=row.checked_by,
        updated_at=row.updated_at,
        clear=row.clear,
        skusac_result_id=row.skusac_result_id,
        quote=quote,
        has_screenshot=bool(shot),
        ticket=ticket,
        ticket_error=ticket_error,
        **more,
    )


def progress(
    db: Session,
    customer_id: uuid.UUID,
    version: Version,
    changes: list[str],
    same_for_all: Collection[str] = (),
    requires: Mapping[str, tuple[str, str]] | None = None,
    at_deploy: Collection[str] | Mapping[str, str] = (),
    carried_since: Optional[datetime] = None,
) -> Progress:
    """What was tried at the customer. DEV-634 — a change ``same_for_all`` not recorded here takes the record of
    another customer of the same version: „Nefunguje“ anywhere before „Vyskúšané“, then the newest. DEV-690 — a change
    without a record whose card needs an app the customer's UAT does not run yet waits (:func:`waiting_for`).

    DEV-995 — *carried_since*: the version is an earlier one the customer's UAT carries under a newer version, which
    came there at that moment (:func:`carried_since`). Only its cards that were not green by then are carried into the
    newer version — the others are done and leave; a record a carried card got before that moment is its history
    (``previous``) and the card waits to be tried again, since the newer version may have changed it.

    DEV-1124 — a card a newer version replaced (its reason in *at_deploy* is :func:`is_replaced`) leaves the list
    entirely: it is never tried, so it neither waits nor counts. 30.12.2026 NEX DualBook 0.8.3 at ICC s.r.o.: 25 such
    cards stood yellow „Teraz sa nedá“; the Director: „Ak neskúšajú a ani sa nedá potom aký zmyseľ je v tom, že dávame
    ich do zoznamu?“ — on the proposal: „Súhlasím“. That changes DEV-1098, where such a card waited until the card that
    replaced it was green. A card tried at the deployment to PROD goes to ``at_deploy``, apart from ``items``."""
    why = at_deploy if isinstance(at_deploy, Mapping) else {item: AT_DEPLOY_WAITS for item in at_deploy}
    changes = [i for i in changes if not is_replaced(why.get(i))]
    rows = db.execute(
        select(UatCheck, User, *_EVIDENCE)
        .outerjoin(User, User.id == UatCheck.checked_by)
        .outerjoin(SkusacResult, SkusacResult.id == UatCheck.skusac_result_id)
        .where(UatCheck.customer_id == customer_id, UatCheck.version_id == version.id)
    ).all()
    checks = {row.item: _check(row, user, *evidence) for row, user, *evidence in rows}
    own = {k: v for k, v in checks.items() if k in changes}
    # DEV-690: a change postponed here was not tried — a record of it at another customer counts, as for one not here.
    firm = {k: v for k, v in own.items() if v.status != POSTPONED}
    elsewhere = _elsewhere(db, customer_id, version, changes, same_for_all, firm)
    recorded = {**own, **elsewhere}
    previous: dict[str, Check] = {}
    if carried_since is not None:
        changes = [i for i in changes if not (i in recorded and _green_before(recorded[i], carried_since))]
        previous = {i: c for i, c in recorded.items() if i in changes and _ensure_aware(c.updated_at) < carried_since}
        recorded = {i: c for i, c in recorded.items() if i in changes and i not in previous}
    # DEV-727 / DEV-1124: a change tried at a deployment is tried at the deployment to PROD — apart from the UAT list,
    # never counted as not tried in UAT; a plain collection *at_deploy* is such changes.
    at_prod = [i for i in changes if why.get(i) == AT_DEPLOY_WAITS]
    moved = {i: why[i].reason for i in at_prod if isinstance(why.get(i), MovedToProd)}
    items = [i for i in changes if i not in at_prod]
    needs = {item: need for item, need in (requires or {}).items() if item in items and item not in recorded}
    waiting = waiting_for(db, customer_id, needs)
    # DEV-749: one tried only from a day on waits for the day; *at_deploy* then carries why (``scope_for``).
    waiting.update({item: reason for item, reason in why.items() if item in items and item not in recorded})
    return Progress(items=items, checks=recorded, waiting=waiting, previous=previous, at_deploy=at_prod, moved=moved)


def _ensure_aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _green_before(check: Check, moment: datetime) -> bool:
    """DEV-995 — the card was tried and works since before *moment* — it is done and not carried."""
    return check.status == TESTED and _ensure_aware(check.updated_at) < moment


def carried_since(db: Session, customer_id: uuid.UUID, project: Project, version_number: str) -> Optional[datetime]:
    """DEV-995 — when the version on the customer's UAT came there, for an earlier version it carries (whose not green
    cards are carried into it); ``None`` for the version on UAT itself and for one its UAT does not carry. 29.12.2026
    the Director: „…ak ja nasadím verziu napríklad 1.6.0 tak ma už nezaujímajú nedokončené karty z verzie 1.2.0 … Ak po
    automatickom testovaní zostanú nejaké nezelené karty, tie treba prenášať do ďaľšej verzie. Vždy ukazáť len karty
    poslednej nasadenej verzie.“"""
    from backend.services import deploy

    carried = deploy.uat_versions_to_test(db, project, customer_id)
    if version_number not in carried[:-1]:
        return None
    return deploy.arrived_at(db, customer_id, "uat")


class Scope(NamedTuple):
    """What of a version the customer's UAT tries (:func:`carried_scope`), in the order :func:`progress` takes it:
    ``progress(db, customer_id, version, *scope)``."""

    changes: list[str]
    same_for_all: set[str]
    requires: dict[str, tuple[str, str]]
    waits: dict[str, str]
    since: Optional[datetime]


def carried_scope(db: Session, customer_id: uuid.UUID, project: Project, version: Version, repo: Path) -> Scope:
    """DEV-1325 — the cards of *version* the customer's UAT tries — the version on UAT or an earlier one it carries:
    its scope (:func:`scope_for`), when its cards were carried (:func:`carried_since`), and without the cards a later
    version removed from its guide (:func:`removed_from_guide`). One rule for Tester UAT, the UAT page and the
    acceptance."""
    changes, same_for_all, requires, waits = scope_for(db, version, repo)
    since = carried_since(db, customer_id, project, version.version_number)
    removed = removed_from_guide(db, customer_id, project, version, repo, changes) if since is not None else {}
    # DEV-1331 — a card the Manažér marked „Vyskúša sa v PROD“ waits for the deployment, as one its guide marks so.
    moved = moved_to_prod(db, customer_id, version.id)
    for title in changes:
        move = moved.get(title_key(title))
        if move is not None and not is_replaced(waits.get(title)):
            waits[title] = MovedToProd(move.reason)
    return Scope([c for c in changes if c not in removed], same_for_all, requires, waits, since)


def removed_from_guide(
    db: Session, customer_id: uuid.UUID, project: Project, version: Version, repo: Path, cards: Collection[str]
) -> dict[str, str]:
    """DEV-1325 — which of *cards* of *version*, an earlier version the customer's UAT carries, a later version removed
    from its guide, each with the sentence that names that version (:data:`REMOVED`): *version*'s guide as the code in
    UAT has it (the delivered commit of the version on UAT) has no card of that title, though its own commit has.
    Nothing for a version the UAT does not carry, nor when the code in UAT has no guide of *version* — the card then
    keeps its earlier text (DEV-1307). 01.01.2027 NEX HelpDesk 1.3.0 at ICC s.r.o. removed a card from the guide of
    1.1.0, the cockpit carried it on, and the acceptance stayed greyed; the Director, on not carrying it: „súhlasím“."""
    from backend.services import deploy

    numbers = deploy.uat_versions_to_test(db, project, customer_id)
    if version.version_number not in numbers[:-1]:
        return {}
    later = numbers[numbers.index(version.version_number) + 1 :]
    versions = {
        v.version_number: v
        for v in db.execute(
            select(Version).where(Version.project_id == project.id, Version.version_number.in_(later))
        ).scalars()
    }

    def lacking(number: str, asked: Collection[str]) -> Optional[set[str]]:
        """Of *asked*, the cards *version*'s guide lacks in *number*'s delivered code; ``None`` without that guide."""
        other = versions.get(number) if number != version.version_number else version
        sha, _source = delivery_statement.delivered_commit(db, other, repo) if other is not None else (None, None)
        found = uat_guide.for_commit(repo, version.version_number, sha, earlier=version.graduated_from)
        if found.source != uat_guide.GUIDE:
            return None
        titles = [s.title for s in found.guide.sections]
        return {card for card in asked if not any(_same_title(card, title) for title in titles)}

    gone = lacking(numbers[-1], cards)
    if not gone:
        return {}
    # Only a card of its own guide was ever carried; a version without a guide had none (its release note's changes).
    not_its_own = lacking(version.version_number, gone)
    gone = gone - not_its_own if not_its_own is not None else set()
    # The version that removed a card is the first of the later ones since which the code has it no more.
    seen: dict[str, Optional[set[str]]] = {}
    out: dict[str, str] = {}
    for card in (c for c in cards if c in gone):
        by = numbers[-1]
        for number in reversed(later[:-1]):
            if number not in seen:
                seen[number] = lacking(number, gone)
            if card not in (seen[number] or ()):
                break
            by = number
        out[card] = REMOVED.format(by=by, version=version.version_number)
    return out


def removed_cards(db: Session, customer_id: uuid.UUID, version_id: uuid.UUID, cards: Collection[str]) -> dict[str, str]:
    """DEV-1325 — :func:`removed_from_guide` for the tickets of UAT, which know the customer and the card's version by
    id: a removed card is done in its ticket."""
    from backend.services import claude_agent

    customer = db.get(Customer, customer_id)
    version = db.get(Version, version_id)
    if customer is None or version is None or version.project_id != customer.project_id:
        return {}
    project = db.get(Project, customer.project_id)
    return removed_from_guide(db, customer_id, project, version, claude_agent.PROJECTS_ROOT / project.slug, cards)


def _elsewhere(
    db: Session,
    customer_id: uuid.UUID,
    version: Version,
    changes: list[str],
    same_for_all: Collection[str],
    own: dict[str, Check],
) -> dict[str, Check]:
    """DEV-634 — the records other customers of the version have for the changes the same at every customer that this
    customer has none of."""
    wanted = [item for item in changes if item in same_for_all and item not in own]
    if not wanted:
        return {}
    rows = db.execute(
        select(UatCheck, User, Customer.name, *_EVIDENCE)
        .join(Customer, Customer.id == UatCheck.customer_id)
        .outerjoin(User, User.id == UatCheck.checked_by)
        .outerjoin(SkusacResult, SkusacResult.id == UatCheck.skusac_result_id)
        .where(
            UatCheck.version_id == version.id,
            UatCheck.customer_id != customer_id,
            UatCheck.item.in_(wanted),
            # DEV-690: a change postponed at another customer was not tried there either.
            UatCheck.status != POSTPONED,
        )
        .order_by(UatCheck.updated_at)
    ).all()
    found: dict[str, Check] = {}
    for row, user, name, *evidence in rows:
        before = found.get(row.item)
        if before is not None and before.status == BROKEN and row.status != BROKEN:
            continue
        found[row.item] = _check(row, user, *evidence, from_customer=name)
    return found


def tester_refusal(
    db: Session,
    customer_id: uuid.UUID,
    version: Version,
    item: str,
    status: Optional[str],
    user_id: uuid.UUID,
) -> Optional[str]:
    """DEV-769 — why a UAT tester may not record ``status`` for ``item``, or ``None`` when it may.

    A tester records „Vyskúšané“ and „Nefunguje“ — also over the Manažér's, so a change fixed after his „Nefunguje“
    can be found working again. Postponing is the Manažér's decision, so a tester neither postpones nor overwrites a
    postponed change (one postponed since a newer version carried it, DEV-1097 — :func:`postponed_stands`), and takes
    back only its own record."""
    if status == POSTPONED:
        return TESTER_POSTPONES
    row = db.execute(
        select(UatCheck).where(
            UatCheck.customer_id == customer_id, UatCheck.version_id == version.id, UatCheck.item == item
        )
    ).scalar_one_or_none()
    if row is not None and postponed_stands(db, customer_id, version, row):
        return TESTER_OVER_POSTPONED
    if status is None and row is not None and row.checked_by != user_id:
        return TESTER_TAKES_BACK_FOREIGN
    return None


def record(
    db: Session,
    customer_id: uuid.UUID,
    version: Version,
    changes: list[str],
    item: str,
    status: Optional[str],
    note: Optional[str],
    user_id: Optional[uuid.UUID],
    clear: Optional[bool] = None,
) -> None:
    """Record what the manager found for one change; ``status=None`` takes the record back. Raises
    :class:`ValueError` for a change the version's guide does not have or an unknown status. ``clear`` (DEV-550) is
    kept only for a change that works — a broken one is not asked."""
    if item not in changes:
        raise ValueError(UNKNOWN_ITEM)
    if status is not None and status not in STATUSES:
        raise ValueError(f"Neznámy stav {status!r}.")
    if status == POSTPONED and not (note or "").strip():
        raise ValueError(POSTPONED_WITHOUT_WHY)
    row = db.execute(
        select(UatCheck).where(
            UatCheck.customer_id == customer_id, UatCheck.version_id == version.id, UatCheck.item == item
        )
    ).scalar_one_or_none()
    if status is None:
        if row is not None:
            db.delete(row)
            db.flush()
        return
    text = (note or "").strip() or None
    clear = clear if status == TESTED else None
    if row is None:
        db.add(
            UatCheck(
                customer_id=customer_id,
                version_id=version.id,
                item=item,
                status=status,
                note=text,
                checked_by=user_id,
                clear=clear,
            )
        )
    else:
        row.status, row.note, row.checked_by, row.clear = status, text, user_id, clear
        row.skusac_result_id = None
    db.flush()


def record_skusac(db: Session, customer_id: uuid.UUID, version: Version, result: SkusacResult) -> bool:
    """DEV-981 — record what Tester UAT found for a card where a person's record goes, with its result as the evidence;
    ``False`` when it may not: only „Vyskúšané“ and „Nefunguje“ are records, and a change the Manažér postponed stays
    postponed — Tester, like a tester, does not overwrite his decision.

    DEV-1065 — a result for a person or unfinished takes away Tester's own older „Nefunguje“ of the card: the newer run
    did not find the app broken, so the red mark from an earlier run (one that could not open the app, say) goes. His
    „Vyskúšané“ stays, and so does a person's record.

    DEV-1085 — a card a person marked „Vyskúšané“ stays so (:func:`a_persons_green`): a run that tried it anyway — one
    started before the person recorded it — does not overwrite it.

    DEV-1097 — a carried card postponed before the newer version came is tried again (:func:`postponed_stands`), and
    the result goes in the place of that history."""
    row = db.execute(
        select(UatCheck).where(
            UatCheck.customer_id == customer_id, UatCheck.version_id == version.id, UatCheck.item == result.item
        )
    ).scalar_one_or_none()
    if result.outcome not in (TESTED, BROKEN):
        if row is not None and row.status == BROKEN and row.skusac_result_id is not None and row.checked_by is None:
            db.delete(row)
            db.flush()
        return False
    if row is not None and (postponed_stands(db, customer_id, version, row) or _a_persons_green_row(row)):
        return False
    if row is None:
        row = UatCheck(customer_id=customer_id, version_id=version.id, item=result.item)
        db.add(row)
    row.status, row.note, row.checked_by, row.clear = result.outcome, result.said, None, None
    row.skusac_result_id = result.id
    db.flush()
    return True


def postponed_stands(db: Session, customer_id: uuid.UUID, version: Version, row: UatCheck) -> bool:
    """DEV-1097 — the Manažér's postponement of the card still stands: one of the version on UAT always, one of a card
    an earlier version carries into it only when made since that version came (:func:`carried_since`). An older one is
    the carried card's history, like its other earlier records (:func:`progress`, ``previous``): the card is tried
    again, and a result goes in its place. 30.12.2026, NEX Finance 0.7.1 at MÁGERSTAV: a card of 0.2.0 postponed on
    9.12. was tried and found working, the record dropped the result and the card stayed „Neotestovaná“."""
    if row.status != POSTPONED:
        return False
    project = db.get(Project, version.project_id)
    since = carried_since(db, customer_id, project, version.version_number) if project is not None else None
    return since is None or _ensure_aware(row.updated_at) >= since


def a_persons_green(check: Check) -> bool:
    """DEV-1085 — a card a person tried and marked „Vyskúšané“ (here, or at another customer for a change the same for
    all): a run of Tester UAT leaves it as the person left it and does not try it again, as it leaves a postponed one.
    A card that is not green — a person's „Nefunguje“ too — is tried, so that a fix is checked. 29.12.2026 the Director
    agreed („Súhlasím“) that a run again skips the cards a person marked „Vyskúšané“, so who checked one stays seen."""
    return check.status == TESTED and check.skusac_result_id is None


def _a_persons_green_row(row: UatCheck) -> bool:
    """:func:`a_persons_green` on the stored record."""
    return row.status == TESTED and row.skusac_result_id is None


def still_to_try(cards: Sequence[str], done: Collection[str], status: str) -> list[str]:
    """DEV-1092 — the cards a run still tries: a live run's (queued or running) without its result yet, in its order.
    One rule for the strip, which counts by it, and the UAT page, which reads it from the run's answer (``left``)."""
    return [card for card in cards if card not in done] if status in LIVE else []


def live_run_still_tries(db: Session, customer_id: uuid.UUID, version_id: uuid.UUID) -> set[str]:
    """DEV-1092 — what the customer's live run of the version still tries (:func:`still_to_try`); none — nothing."""
    run = (
        db.execute(
            select(SkusacRun)
            .where(SkusacRun.customer_id == customer_id, SkusacRun.version_id == version_id, SkusacRun.status.in_(LIVE))
            .order_by(SkusacRun.created_at.desc())
        )
        .scalars()
        .first()
    )
    if run is None:
        return set()
    done = set(db.execute(select(SkusacResult.item).where(SkusacResult.run_id == run.id)).scalars())
    return set(still_to_try(list(run.cards or []), done, run.status))


def combine(per_version: list[tuple[str, Progress]]) -> Progress:
    """DEV-276 — what was tried across several versions as one :class:`Progress`, each change named with its version
    („1.4.0: Založenie skupiny…“); a single version stays exactly as it is. The same rule as the acceptance question
    on screen (``combineProgress`` in ``frontend/src/lib/uatTesting.ts``), so the record says what the Manažér saw."""
    if len(per_version) == 1:
        return per_version[0][1]
    items: list[str] = []
    checks: dict[str, Check] = {}
    waiting: dict[str, str] = {}
    previous: dict[str, Check] = {}
    at_deploy: list[str] = []
    moved: dict[str, str] = {}
    for number, found in per_version:
        for item in found.items:
            named = f"{number}: {item}"
            items.append(named)
            if item in found.checks:
                checks[named] = replace(found.checks[item], item=named)
            if item in found.waiting:
                waiting[named] = found.waiting[item]
            if item in found.previous:
                previous[named] = replace(found.previous[item], item=named)
        at_deploy.extend(f"{number}: {item}" for item in found.at_deploy)
        moved.update({f"{number}: {item}": why for item, why in found.moved.items()})
    return Progress(items=items, checks=checks, waiting=waiting, previous=previous, at_deploy=at_deploy, moved=moved)


def acceptance_detail(found: Progress) -> str:
    """The sentence the acceptance event keeps about what was tested — readable in the deploy history."""
    if not found.items:
        return "UAT akceptované — PROD otvorené. Verzia nemá zoznam zmien na skúšku."
    parts = [f"UAT akceptované — PROD otvorené. Otestované {found.tested} z {len(found.items)}."]
    if found.elsewhere:
        parts.append(f"Z toho overené u iného zákazníka (rovnaké pre všetkých): {len(found.elsewhere)}.")
    if found.waiting:
        parts.append("Čaká: " + _with_why(found.waiting) + ".")
    if found.postponed:
        parts.append("Odložené: " + _with_why({i: found.checks[i].note or "" for i in found.postponed}) + ".")
    if found.untested:
        parts.append("Neotestované: " + _listed(found.untested) + ".")
    if found.broken:
        parts.append("Nefunguje: " + _listed(found.broken) + ".")
    if found.unclear:
        parts.append("Nebolo jasné: " + _listed(found.unclear) + ".")
    guide = [item for item in found.at_deploy if item not in found.moved]
    if guide:
        parts.append("Pri nasadení na PROD sa vyskúša: " + _listed(guide) + ".")
    if found.moved:
        parts.append("Vyskúša sa v PROD: " + _with_why(found.moved) + ".")
    return " ".join(parts)


def acceptance_refusal(found: Optional[Progress]) -> Optional[str]:
    """DEV-1130 — why the version cannot be accepted yet (:data:`NOT_ALL_GREEN`): a card to try in UAT that is not
    „Vyskúšané“ — not working, postponed, waiting for its day or for another app, or not tried; ``None`` when every one
    is (or there is none to try). The acceptance route refuses by it and the „Akceptovať“ buttons are greyed with it."""
    if found is None or not found.items:
        return None
    parts = [
        (label, count)
        for label, count in (
            ("nefunguje", len(found.broken)),
            ("odložené", len(found.postponed)),
            ("teraz sa nedá", sum(1 for i in found.items if i in found.waiting and i not in found.checks)),
            ("neotestované", len(found.untested)),
        )
        if count
    ]
    left = sum(count for _label, count in parts)
    if not left:
        return None
    what = ", ".join(f"{label} {count}" for label, count in parts)
    return NOT_ALL_GREEN.format(left=left, total=len(found.items), what=what)


def acceptance_progress(db: Session, customer: Customer, project: Project, version_number: str) -> Optional[Progress]:
    """What the acceptance of *version_number* at *customer* covers: every version the customer's UAT carries and has
    not accepted when it ends with this one (DEV-276), else this version alone — as the UAT page shows it: a card the
    live run of Tester UAT still tries is not tried yet (DEV-1092), and a card a later version removed from its guide is
    not there (DEV-1325, :func:`carried_scope`). One reading for the acceptance record, its refusal (DEV-1130), the
    „Akceptovať“ buttons and the strip; ``None`` when the version is not there."""
    found = acceptance_parts(db, customer, project, version_number)
    return combine(found) if found else None


def acceptance_parts(
    db: Session, customer: Customer, project: Project, version_number: str
) -> list[tuple[str, Progress]]:
    """:func:`acceptance_progress` version by version, before :func:`combine` names each card with its version — the
    oldest carried first, the version asked last. DEV-1331 — the sorting of the cards after Tester UAT reads each card
    with the version whose guide it is in (:mod:`backend.services.uat_card_decisions`)."""
    from backend.services import claude_agent, deploy  # deploy reads the UAT checks — asked only here

    # DEV-1336 — asked by the number a graduated version carried before (DEV-449), it is the graduated version's.
    version_number = deploy._current_number(db, project.id, version_number)
    to_try = deploy.uat_versions_to_test(db, project, customer.id)
    numbers = to_try if to_try and to_try[-1] == version_number else [version_number]
    versions = {
        v.version_number: v
        for v in db.execute(
            select(Version).where(Version.project_id == project.id, Version.version_number.in_(numbers))
        ).scalars()
    }
    repo = claude_agent.PROJECTS_ROOT / project.slug
    found: list[tuple[str, Progress]] = []
    for number in numbers:
        version = versions.get(number)
        if version is None:
            continue
        one = progress(db, customer.id, version, *carried_scope(db, customer.id, project, version, repo))
        left = live_run_still_tries(db, customer.id, version.id)
        if left:
            one = replace(one, checks={k: v for k, v in one.checks.items() if k not in left})
        found.append((number, one))
    return found


def _with_why(changes: Mapping[str, str]) -> str:
    """DEV-690 — changes with why, in one sentence: „Skúšobný e-mail (Poštový server nie je nastavený)“."""
    return "; ".join(f"{change.rstrip('.')} ({why.strip().rstrip('.')})" for change, why in changes.items())


def _listed(changes: list[str]) -> str:
    """Changes in one sentence — a release note's change ends with its own period, the sentence adds one (DEV-276)."""
    return "; ".join(change.rstrip(".") for change in changes)
