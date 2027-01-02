"""DEV-1329 — the cockpit proposes the new version: its kind, number, work kind and the upgrades it takes, each with
the reason in a sentence. The ONE place of the rule — the screen, the founding and the number the cockpit suggests ask
here.

Director 01.01.2027, after the Dedo proposed a fast fix without the upgrade for NEX Legal Watch: „Plánujeme robiť z
NSV komerčný produkt. Ty si len so mnou, u ostatných užívateľov nebudeš aby si im pošepkal čo presne majú nastaviť. …
Musíme otočiť pohľad. Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna alebo rýchla oprava.“

The rule (Director's decisions in DEV-1331 on 01.01.2027: the major number only by an explicit choice, the number from
the highest one):

* **Kind** — a fast fix (``fast_fix``) only when every ticket picked fixes code already delivered (a Bug, or a ticket
  the cockpit filed from a test in UAT) and no upgrade the person marked asks the app for work of its own — every
  release it goes through says „Aplikácia doplní: nič“; a release that does not say counts as one that asks
  (DEV-1367). Whether an upgrade changes the app's behaviour decides nothing. A fast fix starts from its tickets only,
  so there is at least one, no written intent beside them and a finished version it fixes. Otherwise a regular version
  (``version``) — when in doubt, the higher tier.
* **Number** — a fast fix: the next patch of the latest finished version; a regular version: the next minor after the
  HIGHEST number of the project (not the most recently created); the next major only when the person marks a
  significant change — never inferred.
* **Work kind** — ``fix`` (never billed) when every ticket fixes delivered code, else ``change``; ``gift`` is never
  proposed, the person may choose it with a reason.
* **Upgrades** — the person marks them as he marks the tickets; none is marked for him (DEV-1367). Each offered
  upgrade says what it brings for the Manažér (DEV-1330) and what the app has to add.
* **Notes** — a ticket that is another version's brief is no work for the version; a ticket that depends on an
  unfinished ticket left out says so.

Director 02.01.2027, after the proposal had made a regular version of every version with an upgrade: „Pri novej
verzie ja označím čo všetko budem chcieť zaradiť do novej verzie systém analyzuje pridadené tikety a povýšenia a na
základe toho sa rozhodne aká má byť verzia.“ (DEV-1367 — until then an upgrade that changed the app's behaviour made
the version regular, a rule the Dedo wrote into DEV-1329 from the one case of NEX Legal Watch 0.3.0; on 31.12.2026 16
of 20 versions were fast fixes, many with upgrades.)

Pure: no database, no Plane, no network — the caller gathers the inputs (:mod:`backend.services.version_founding`).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Iterable, Optional

REGULAR = "version"
FAST_FIX = "fast_fix"
KINDS = (REGULAR, FAST_FIX)
FIX, CHANGE, GIFT = "fix", "change", "gift"
#: The fields of the proposal a person may change — each change needs a reason. The upgrades are no field: he marks
#: them as he marks the tickets (DEV-1367).
FIELDS = ("kind", "version_number", "work_kind")
#: What a ticket filed by the cockpit from a test in UAT reports (``uat_tickets.kind``).
UAT_BROKEN, UAT_PREPARATION = "broken", "preparation"
FIRST_NUMBER = "0.1.0"

KIND_WORDS = {REGULAR: "Riadna verzia", FAST_FIX: "Rýchla oprava"}
WORK_KIND_WORDS = {FIX: "oprava chyby", CHANGE: "zmena alebo nová práca", GIFT: "dar"}
#: ``upgrades`` — a field changed in the proposals recorded before DEV-1367.
FIELD_WORDS = {"kind": "Druh", "version_number": "Číslo", "work_kind": "Druh práce", "upgrades": "Povýšenia"}
#: What each kind means for the person — the path the version goes (``orchestrator.FAST_FIX_STAGE_ORDER`` /
#: ``STAGE_ORDER``); the card says it beside the kind (DEV-1367).
KIND_MEANINGS = {
    FAST_FIX: "Rýchla oprava robí len označené tikety a povýšenia krátkou cestou: Príprava, Programovanie a zameraná "
    "kontrola Audítora — bez špecifikácie na schválenie, Návrhu a Vizuálu.",
    REGULAR: "Riadna verzia ide celou cestou: špecifikácia na schválenie, Návrh, Vizuál, Programovanie a úplné "
    "overenie Audítorom.",
}

# Optional leading ``v`` + a strict ``major.minor.patch`` core. A pre-release / build suffix (``-rc1`` / ``+meta``) is
# tolerated for parsing but dropped from a bumped result.
_SEMVER = re.compile(r"^(?P<prefix>v?)(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)")


def parse_semver(version_number: str) -> Optional[tuple[str, int, int, int]]:
    """``(prefix, major, minor, patch)`` for a ``[v]X.Y.Z[...]`` string, or ``None`` if unparseable."""
    m = _SEMVER.match(version_number.strip())
    if m is None:
        return None
    return m.group("prefix"), int(m.group("major")), int(m.group("minor")), int(m.group("patch"))


def bump_patch(version_number: str) -> str:
    """The next PATCH version for ``version_number`` (``vX.Y.Z → vX.Y.Z+1``) — the number of a fast fix.

    Preserves an optional leading ``v`` and drops any pre-release / build suffix.

    Raises:
        ValueError: If ``version_number`` is not a parseable ``[v]X.Y.Z`` semver.
    """
    parsed = parse_semver(version_number)
    if parsed is None:
        raise ValueError(f"Číslo verzie {version_number!r} nemá tvar X.Y.Z — rýchla oprava ho nevie zvýšiť.")
    prefix, major, minor, patch = parsed
    return f"{prefix}{major}.{minor}.{patch + 1}"


def highest(numbers: Iterable[str]) -> Optional[str]:
    """The highest of the project's version numbers, compared as numbers (``1.10.0`` above ``1.9.0``); ``None``
    without one that reads as ``X.Y.Z``."""
    parsed = [(parse_semver(n)[1:], n) for n in numbers if parse_semver(n) is not None]
    return max(parsed)[1] if parsed else None


def next_regular_number(numbers: Iterable[str], *, major: bool = False) -> str:
    """The number of a new regular version: the next minor after the HIGHEST number (``0.2.4`` → ``0.3.0``), the next
    major with *major* (``0.3.1`` → ``1.0.0``), ``0.1.0`` for the first version. A number already taken is skipped by
    its patch, so a founding never collides on ``UNIQUE(project_id, version_number)``.

    DEV-149 (the minor never rolls to the major at ``.10``: 19.10.2026 NEX Inbox 1.9.0 went to 2.0.0); DEV-1329 (from
    the highest number: until 01.01.2027 it bumped the most recently created version — a fast fix 0.2.4 founded after
    0.3.0 would have proposed 0.3.0 again)."""
    taken = {n.lstrip("vV") for n in numbers}
    top = highest(taken)
    if top is None:
        candidate = "1.0.0" if major else FIRST_NUMBER
    else:
        _, maj, minor, _patch = parse_semver(top)
        candidate = f"{maj + 1}.0.0" if major else f"{maj}.{minor + 1}.0"
    while candidate in taken:
        candidate = bump_patch(candidate)
    return candidate


# ── inputs ────────────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Ticket:
    """A ticket the person picked, as the rule needs it."""

    issue_id: str
    identifier: str
    #: ``Bug`` / ``Task`` — the ticket's „Typ“ label.
    ticket_type: Optional[str] = None
    #: ``fix`` / ``change`` / ``gift`` — the ticket's „Druh práce“ label (DEV-118).
    work_kind: Optional[str] = None
    #: :data:`UAT_BROKEN` / :data:`UAT_PREPARATION` — the cockpit filed it from a test in UAT; ``None`` otherwise.
    uat: Optional[str] = None
    #: The version whose brief the ticket is — it is no work for a new version.
    brief_of: Optional[str] = None
    #: The identifiers of the unfinished tickets it depends on that are not picked with it („Závisí od“).
    waits_for: tuple[str, ...] = ()


@dataclass(frozen=True)
class Offer:
    """An upgrade of a library the project is behind on (DEV-1330)."""

    package: str
    label: str
    current: str
    target: str
    #: Any release in the range changes the app's behaviour — or does not say (``nexshared.upgrade_summary``). Shown,
    #: it decides nothing (DEV-1367).
    changes_behavior: bool
    #: „Pre Manažéra“ of each release that has it, oldest first.
    manager: tuple[str, ...] = ()
    #: The releases that say nothing for the Manažér — nor what the app adds.
    undescribed: tuple[str, ...] = ()
    #: „Aplikácia doplní“ of each release that asks the app for something, with its version, oldest first (DEV-1367).
    app_adds: tuple[str, ...] = ()

    @property
    def demands_app_work(self) -> bool:
        """The app has work of its own to take it: a release asks for it, or does not say (the higher tier)."""
        return bool(self.app_adds or self.undescribed)


# ── the proposal ──────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Proposed:
    value: object
    reason: str


@dataclass(frozen=True)
class UpgradeProposal:
    package: str
    label: str
    current: str
    target: str
    changes_behavior: bool
    #: The person marked it for the version (DEV-1367: nothing is marked for him).
    accepted: bool
    reason: str
    #: Taking it is work in the app (:attr:`Offer.demands_app_work`) — a regular version when marked.
    demands_app_work: bool


@dataclass(frozen=True)
class Note:
    identifier: str
    text: str


@dataclass(frozen=True)
class Proposal:
    kind: Proposed
    version_number: Proposed
    work_kind: Proposed
    upgrades: list[UpgradeProposal]
    notes: list[Note]
    #: The number each kind would get, with its reason — the screen switches it with the kind; ``None``: no fast fix is
    #: possible.
    numbers: dict[str, Optional[Proposed]] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def fixes_delivered_code(ticket: Ticket) -> bool:
    """A ticket fixes code already delivered: the cockpit filed it from a test in UAT, or its „Druh práce“ says Oprava,
    or — without that label — it is a Bug. A ticket that says neither is not a fix (when in doubt, the higher tier)."""
    if ticket.uat is not None:
        return True
    if ticket.work_kind is not None:
        return ticket.work_kind == FIX
    return (ticket.ticket_type or "").casefold() == "bug"


def _names(tickets: list[Ticket]) -> str:
    return ", ".join(t.identifier for t in tickets)


def _upgrade_reason(offer: Offer) -> str:
    said = " ".join(offer.manager)
    if offer.undescribed and not said:
        return f"Ponúknuté povýšenie na {offer.target}. Knižnica ho pre Manažéra neopísala."
    tail = " Niektorú verziu knižnica neopísala." if offer.undescribed else ""
    adds = f" Aplikácia doplní: {'; '.join(offer.app_adds)}." if offer.app_adds else ""
    if not adds and not offer.undescribed:
        adds = " Aplikácia nedopĺňa nič."
    return f"Ponúknuté povýšenie na {offer.target}: {said}{tail}{adds}"


def _upgrade_causes(offer: Offer) -> list[str]:
    """Why a marked upgrade makes the version regular — nothing when the app takes it as it is."""
    causes = []
    if offer.app_adds:
        causes.append(
            f"Povýšenie {offer.package} na {offer.target} žiada od aplikácie doplniť: {'; '.join(offer.app_adds)}."
        )
    if offer.undescribed:
        causes.append(
            f"Povýšenie {offer.package} na {offer.target} nepovie, čo aplikácia doplní (vydanie "
            f"{', '.join(offer.undescribed)}) — pri pochybnosti riadna verzia."
        )
    return causes


def _kind(
    work: list[Ticket],
    *,
    intent: str,
    major: bool,
    marked: list[Offer],
    latest_finished: Optional[str],
) -> Proposed:
    """The kind and why — every cause of a regular version named, each by the ticket or upgrade that decided it."""
    if major:
        return Proposed(REGULAR, "Označil si výraznú zmenu — tá je vždy riadnou verziou s novým hlavným číslom.")
    causes = []
    if latest_finished is None:
        causes.append("Projekt ešte nemá hotovú verziu, ktorú by rýchla oprava opravila.")
    if not work:
        causes.append("Nie je označený tiket s prácou — rýchla oprava vychádza len z tiketov.")
    not_fixes = [t for t in work if not fixes_delivered_code(t)]
    if not_fixes:
        causes.append(f"Tiket {_names(not_fixes)} je nová práca alebo zmena, nie oprava dodaného kódu.")
    if intent.strip():
        causes.append("Zámer opisuje prácu navyše — rýchla oprava robí len označené tikety.")
    for offer in marked:
        causes.extend(_upgrade_causes(offer))
    if causes:
        return Proposed(REGULAR, " ".join(causes))
    if marked:
        packages = ", ".join(o.package for o in marked)
        return Proposed(
            FAST_FIX,
            f"Všetky tikety opravujú dodaný kód a označené povýšenia ({packages}) aplikácia prevezme bez doplnkov.",
        )
    return Proposed(FAST_FIX, "Všetky tikety opravujú dodaný kód.")


def _number(kind: str, numbers: list[str], *, major: bool, latest_finished: Optional[str]) -> Proposed:
    if kind == FAST_FIX and latest_finished is not None:
        return Proposed(
            bump_patch(latest_finished),
            f"Rýchla oprava dostane ďalšie opravné číslo po poslednej hotovej verzii {latest_finished}.",
        )
    top = highest(numbers)
    value = next_regular_number(numbers, major=major)
    if top is None:
        return Proposed(value, "Prvá verzia projektu.")
    if major:
        return Proposed(value, f"Výrazná zmena zvýši hlavné číslo po najvyššej verzii projektu {top}.")
    return Proposed(value, f"Riadna verzia zvýši stredné číslo po najvyššej verzii projektu {top}.")


def _work_kind(work: list[Ticket]) -> Proposed:
    not_fixes = [t for t in work if not fixes_delivered_code(t)]
    if work and not not_fixes:
        return Proposed(FIX, "Všetky tikety opravujú chybu v dodanom kóde — neúčtuje sa.")
    if not work:
        return Proposed(CHANGE, "Verzia nemá tiket s opravou dodaného kódu — je to nová práca alebo zmena, účtuje sa.")
    return Proposed(CHANGE, f"Tiket {_names(not_fixes)} je nová práca alebo zmena — účtuje sa.")


def _notes(tickets: list[Ticket]) -> list[Note]:
    notes = []
    for t in tickets:
        if t.brief_of:
            notes.append(Note(t.identifier, f"Zadanie verzie {t.brief_of} — nie je to práca pre novú verziu."))
        if t.waits_for:
            notes.append(Note(t.identifier, f"Závisí od {', '.join(t.waits_for)}, ktorý ešte nie je hotový."))
    return notes


def propose(
    tickets: list[Ticket],
    *,
    offers: list[Offer],
    numbers: list[str],
    latest_finished: Optional[str],
    intent: str = "",
    major: bool = False,
    accepted: Iterable[str] = (),
) -> Proposal:
    """The proposal for the picked *tickets* and the upgrades marked — *accepted*, packages of *offers*; none is marked
    for the person (DEV-1367). *numbers* are the project's version numbers, *latest_finished* the number of its latest
    finished version (``None`` without one)."""
    kept = set(accepted)
    work = [t for t in tickets if not t.brief_of]
    marked = [o for o in offers if o.package in kept]
    kind = _kind(work, intent=intent, major=major, marked=marked, latest_finished=latest_finished)
    return Proposal(
        kind=kind,
        version_number=_number(kind.value, numbers, major=major, latest_finished=latest_finished),
        work_kind=_work_kind(work),
        upgrades=[
            UpgradeProposal(
                o.package,
                o.label,
                o.current,
                o.target,
                o.changes_behavior,
                o.package in kept,
                _upgrade_reason(o),
                o.demands_app_work,
            )
            for o in offers
        ],
        notes=_notes(tickets),
        numbers={
            REGULAR: _number(REGULAR, numbers, major=major, latest_finished=latest_finished),
            FAST_FIX: None
            if latest_finished is None
            else _number(FAST_FIX, numbers, major=major, latest_finished=latest_finished),
        },
    )


# ── what the person changed ───────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Choice:
    kind: str
    version_number: str
    work_kind: str


def overrides(proposal: Proposal, chosen: Choice, reasons: dict[str, str]) -> list[dict]:
    """Every field the person changed: ``{field, proposed, chosen, reason}``. The number is compared with the number of
    the kind he chose — changing the kind alone does not change the number."""
    number = proposal.numbers.get(chosen.kind)
    rows = [
        ("kind", proposal.kind.value, chosen.kind),
        ("version_number", number.value if number is not None else None, chosen.version_number),
        ("work_kind", proposal.work_kind.value, chosen.work_kind),
    ]
    return [
        {"field": name, "proposed": proposed, "chosen": value, "reason": (reasons.get(name) or "").strip()}
        for name, proposed, value in rows
        if proposed != value
    ]


def missing_reasons(changed: list[dict]) -> list[str]:
    """The fields changed without a reason — a change is never recorded without one."""
    return [row["field"] for row in changed if not row["reason"]]
