"""A fault of NEX Studio Visual itself goes to the cockpit's vendor by itself (DEV-1331).

Director 01.01.2027: „Sprievodca bude musieť rozlíšiť, čo bude riešiť založením novej verzie a čo opravou kokpitu,
čo vlastne riešiš ty.“ A card the sorting after Tester UAT puts in group 5 is such a fault — no new version of the app
fixes it. Until now only Dedo saw it; a firm with NEX Studio Visual on its own server had no Dedo at all. The fault
goes into an outbox (:class:`~backend.db.models.cockpit_fault.CockpitFault`, one row per card, rule and version —
:func:`enqueue`), and the Plane-follow loop of ``backend.main`` sends what is due (:func:`follow_once`), by the setting
``vendor_report_mode``:

* ``plane_module`` — a ticket in the cockpit's own module of the Plane this installation has, its doer the setting
  ``cockpit_doer`` — as the cockpit's own tickets from the Poradca (``poradca.tickets``);
* ``http`` — a POST of the fault as JSON to the vendor's intake (``vendor_report_url``, with the token
  ``vendor_report_token`` when set) — a commercial installation reports to its vendor without its Plane;
* ``none`` — nowhere; the faults stay in the cockpit.

A failed attempt is tried again with a growing wait (``vendor_report_retry_seconds`` doubled each time), at most
``vendor_report_attempts`` times — then the fault is ``failed``, and its last error is kept.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, Optional
from uuid import UUID

import httpx
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.cockpit_fault import FAILED, PENDING, SENT, CockpitFault
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import dedo_bell, plane_responsible, plane_tickets, uat_triage, version_labels
from backend.services.plane_gateway import PlaneGateway
from backend.services.poradca.tickets import COCKPIT_MODULE
from backend.services.uat_checks import title_key
from backend.services.version import number_order_key

MODE_PLANE = "plane_module"
MODE_HTTP = "http"
MODE_NONE = "none"
#: How many faults one pass sends at most, and how long it waits on them.
SEND_AT_ONCE = 20
SEND_CAP_SECONDS = 120
HTTP_TIMEOUT_SECONDS = 20
ERROR_MAX_CHARS = 500

NO_URL = "Adresa príjmu dodávateľa (vendor_report_url) nie je nastavená."
UNKNOWN_MODE = "Neznámy spôsob hlásenia chýb NEX Studio Visual: {mode!r}."
NOT_SENT = "Chyba NEX Studio Visual „{title}“ sa dodávateľovi neodoslala ({attempts}. pokus): {error}"
GAVE_UP = "Chyba NEX Studio Visual „{title}“ sa dodávateľovi neodoslala ani na {attempts}. pokus — ďalej sa neskúša."
SEND_TIMED_OUT = "Chyby NEX Studio Visual sa dodávateľovi do 2 minút neodoslali — ďalší pokus o chvíľu."
FIX_NOT_READ = "Verzia opravy chýb NEX Studio Visual sa z Plane neprečítala: {error}"
FIX_LABEL_LEFT = "Štítok {label} po vydaní verzie v Plane ostal: {error}"
#: DEV-1395 — the kinds of a fault of the cockpit: the rules of the sorting's group 5 (Tester's limit among them).
COCKPIT_KINDS = (
    uat_triage.RULE_NOT_IN_GUIDE,
    uat_triage.RULE_REFUSED_WRITE,
    uat_triage.RULE_COCKPIT_ERROR,
    uat_triage.RULE_OUT_OF_TIME,
    uat_triage.RULE_TESTER_LIMIT,
)
#: When the tickets were last read for their fix (``time.monotonic``) — once per ``vendor_fix_read_seconds``.
_fix_read_at: Optional[float] = None


def fingerprint(kind: str, version_id: Optional[UUID], card: str) -> str:
    """One fault, whoever meets it: its kind, the version and the card — spaces and case of the title aside."""
    return hashlib.sha256(f"{kind}\n{version_id or ''}\n{title_key(card)}".encode()).hexdigest()


def enqueue(
    db: Session,
    *,
    kind: str,
    version_id: Optional[UUID],
    card: str,
    title: str,
    body: str,
    customer_id: Optional[UUID] = None,
    reported_by: Optional[UUID] = None,
) -> bool:
    """Keep the fault for the vendor; ``False`` when it is kept already — a fault goes once, whoever meets it again."""
    done = db.execute(
        insert(CockpitFault)
        .values(
            fingerprint=fingerprint(kind, version_id, card),
            kind=kind,
            version_id=version_id,
            customer_id=customer_id,
            reported_by=reported_by,
            title=title,
            body=body,
        )
        .on_conflict_do_nothing(index_elements=[CockpitFault.fingerprint])
    )
    return bool(done.rowcount)


@dataclass(frozen=True)
class _Fault:
    """What the vendor gets of a fault — read before the pass leaves the event loop."""

    id: UUID
    fingerprint: str
    kind: str
    title: str
    body: str
    version_number: Optional[str]
    project: Optional[Project]
    founder: Optional[User]


@dataclass(frozen=True)
class _Outcome:
    id: UUID
    vendor_ref: Optional[str] = None
    error: Optional[str] = None


def due(db: Session, now: Optional[datetime] = None) -> list[CockpitFault]:
    """The faults to send now — none while the mode is ``none``."""
    if settings.vendor_report_mode == MODE_NONE:
        return []
    now = now or datetime.now(timezone.utc)
    return list(
        db.execute(
            select(CockpitFault)
            .where(
                CockpitFault.status == PENDING,
                or_(CockpitFault.next_attempt_at.is_(None), CockpitFault.next_attempt_at <= now),
            )
            .order_by(CockpitFault.created_at)
            .limit(SEND_AT_ONCE)
        ).scalars()
    )


async def follow_once(db: Session) -> list[str]:
    """One pass of the Plane-follow loop: the due faults go to the vendor off the event loop; what went, or failed, is
    committed — the sentences of those that did not go."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking

    faults = due(db)
    if not faults:
        return []
    told = [_told(db, fault) for fault in faults]
    try:
        outcomes = await run_blocking(send, told, plane_tickets.gateway, cap=SEND_CAP_SECONDS)
    except BlockingWorkTimedOut:
        return [SEND_TIMED_OUT]
    warnings = record(db, outcomes)
    db.commit()
    if any(outcome.error is None for outcome in outcomes) and for_dedo(db):
        dedo_bell.bell.ring()  # DEV-1388 — Dedo hears it the moment it is his ticket
    return warnings


def for_dedo(db: Session) -> list[CockpitFault]:
    """DEV-1388 — the faults Dedo's bell brings him: sent as a ticket to the Plane of this installation
    (:data:`MODE_PLANE`, the doer ``cockpit_doer``) and not got yet, the oldest first. Another mode has no Dedo — an
    installation of a customer reports to its vendor's intake — so nothing."""
    if settings.vendor_report_mode != MODE_PLANE or not settings.cockpit_doer:
        return []
    found = select(CockpitFault).where(
        CockpitFault.status == SENT, CockpitFault.vendor_ref.is_not(None), CockpitFault.dedo_got_at.is_(None)
    )
    return list(db.execute(found.order_by(CockpitFault.sent_at)).scalars())


def got_by_dedo(db: Session, fault_ids: list[UUID], now: Optional[datetime] = None) -> list[UUID]:
    """DEV-1388 — Dedo got these faults by his bell: remembered, never rung again; returns those got just now."""
    wanted = set(fault_ids)
    fresh = [fault for fault in for_dedo(db) if fault.id in wanted]
    for fault in fresh:
        fault.dedo_got_at = now or datetime.now(timezone.utc)
    db.commit()
    return [fault.id for fault in fresh]


def released(fix_version: str, running: Optional[str] = None) -> bool:
    """DEV-1395 — this cockpit runs the version that fixes the fault, or a later one."""
    return number_order_key(fix_version) <= number_order_key(running or settings.app_version)


def fix_version_of(label_names: Iterable[str]) -> Optional[str]:
    """DEV-1395 — the version of NEX Studio Visual a ticket carries as its label „Verzia: NEX Studio Visual X.Y.Z“ (the
    highest when it carries more), or ``None``."""
    prefix = version_labels.label_of(COCKPIT_MODULE, "")
    found = [" ".join(name.split())[len(prefix) :] for name in label_names if " ".join(name.split()).startswith(prefix)]
    found = [version for version in found if version]
    return max(found, key=number_order_key) if found else None


def waiting_for_fix(db: Session) -> list[CockpitFault]:
    """DEV-1395 — the faults sent as tickets to the Plane of this installation whose fix has not come yet."""
    if settings.vendor_report_mode != MODE_PLANE:
        return []
    found = select(CockpitFault).where(
        CockpitFault.status == SENT, CockpitFault.vendor_ref.is_not(None), CockpitFault.fix_released_at.is_(None)
    )
    return list(db.execute(found).scalars())


def read_fixes(tickets: list[str], gateway: Callable[[], PlaneGateway]) -> dict[str, str]:
    """DEV-1395 — ``{ticket: version}`` of the *tickets* in the cockpit's module that carry a version label; one
    listing of the module, the labels read anew (the label may be a new one)."""
    plane = gateway()
    module = plane.find_module(None, COCKPIT_MODULE)
    if module is None:
        return {}
    issues = plane.module_tickets(module["id"])
    names = {label["id"]: label.get("name", "") for label in plane.labels(fresh=True)}
    wanted, found = set(tickets), {}
    for issue in issues:
        ticket = plane_tickets.identifier(plane, issue)
        version = fix_version_of(names.get(label_id, "") for label_id in issue.get("labels") or [])
        if ticket in wanted and version:
            found[ticket] = version
    return found


def take_off_labels(versions: list[str], gateway: Callable[[], PlaneGateway]) -> list[str]:
    """DEV-1395 — the labels of the versions this cockpit runs are deleted, as a PROD deploy deletes an application's
    (DEV-935); a failure is a sentence, the fix stays recorded."""
    plane, warnings = gateway(), []
    for version in versions:
        label = version_labels.label_of(COCKPIT_MODULE, version)
        try:
            version_labels.delete(plane, label)
        except Exception as exc:  # noqa: BLE001 — Plane refused or is down: the label stays, nothing else
            warnings.append(FIX_LABEL_LEFT.format(label=label, error=str(exc) or type(exc).__name__))
    return warnings


async def follow_fixes_once(db: Session) -> list[str]:
    """DEV-1395 — one pass: the version that fixes each fault not fixed yet, read from its ticket at most once per
    ``vendor_fix_read_seconds``; a fault whose version this cockpit runs is fixed now, and that version's label goes."""
    global _fix_read_at
    from backend.core.offload import BlockingWorkTimedOut, run_blocking

    faults = waiting_for_fix(db)
    if not faults:
        return []
    warnings: list[str] = []
    if _fix_read_at is None or time.monotonic() - _fix_read_at >= settings.vendor_fix_read_seconds:
        _fix_read_at = time.monotonic()
        try:
            tickets = [fault.vendor_ref for fault in faults]
            found = await run_blocking(read_fixes, tickets, plane_tickets.background_gateway, cap=SEND_CAP_SECONDS)
        except BlockingWorkTimedOut:
            found, warnings = {}, [FIX_NOT_READ.format(error="Plane neodpovedal do 2 minút")]
        except Exception as exc:  # noqa: BLE001 — Plane refused or is down: read again on a later pass
            found, warnings = {}, [FIX_NOT_READ.format(error=str(exc) or type(exc).__name__)]
        for fault in faults:
            fault.fix_version = found.get(fault.vendor_ref, fault.fix_version)
    now, out = datetime.now(timezone.utc), set()
    for fault in faults:
        if fault.fix_version and released(fault.fix_version):
            fault.fix_released_at = now
            out.add(fault.fix_version)
    db.commit()
    if out:
        try:
            warnings += await run_blocking(
                take_off_labels,
                sorted(out, key=number_order_key),
                plane_tickets.background_gateway,
                cap=SEND_CAP_SECONDS,
            )
        except BlockingWorkTimedOut:
            warnings.append(FIX_LABEL_LEFT.format(label=", ".join(sorted(out)), error="Plane neodpovedal do 2 minút"))
    return warnings


def fixes_of_cards(db: Session, version_id: UUID, cards: Iterable[str]) -> dict[str, CockpitFault]:
    """DEV-1395 — ``{card: fault}`` of the *cards* of the version that are a fault of the cockpit with a version that
    fixes it (the highest when a card has more faults)."""
    by_print = {fingerprint(kind, version_id, card): card for card in cards for kind in COCKPIT_KINDS}
    if not by_print:
        return {}
    rows = db.execute(
        select(CockpitFault).where(CockpitFault.fingerprint.in_(by_print), CockpitFault.fix_version.is_not(None))
    ).scalars()
    found: dict[str, CockpitFault] = {}
    for fault in rows:
        card = by_print[fault.fingerprint]
        if card not in found or number_order_key(fault.fix_version) > number_order_key(found[card].fix_version):
            found[card] = fault
    return found


def dedo_said(db: Session, fault: CockpitFault) -> dict[str, str]:
    """DEV-1388 — a fault as the bell brings it to Dedo: its id, the ticket, where it came from and its title."""
    told = _told(db, fault)
    where = " ".join(filter(None, [told.project.name if told.project is not None else "", told.version_number or ""]))
    return {"id": str(fault.id), "ticket": fault.vendor_ref or "", "where": where, "title": fault.title}


def send(faults: list[_Fault], gateway: Callable[[], PlaneGateway]) -> list[_Outcome]:
    """Each fault to the vendor by the mode set; a failure is the fault's own — the others go on."""
    reporter = _REPORTERS.get(settings.vendor_report_mode)
    outcomes: list[_Outcome] = []
    for fault in faults:
        if reporter is None:
            outcomes.append(_Outcome(fault.id, error=UNKNOWN_MODE.format(mode=settings.vendor_report_mode)))
            continue
        try:
            outcomes.append(_Outcome(fault.id, vendor_ref=reporter(fault, gateway)))
        except Exception as exc:  # noqa: BLE001 — Plane or the intake refused or is down: tried again later
            outcomes.append(_Outcome(fault.id, error=(str(exc) or type(exc).__name__)[:ERROR_MAX_CHARS]))
    return outcomes


def record(db: Session, outcomes: list[_Outcome], now: Optional[datetime] = None) -> list[str]:
    """What the pass did, on the faults: sent, or one attempt more — the wait doubled, ``failed`` at the cap."""
    now = now or datetime.now(timezone.utc)
    warnings: list[str] = []
    for outcome in outcomes:
        fault = db.get(CockpitFault, outcome.id)
        if fault is None:
            continue
        if outcome.error is None:
            fault.status, fault.vendor_ref, fault.sent_at, fault.last_error = SENT, outcome.vendor_ref, now, None
            continue
        fault.attempts += 1
        fault.last_error = outcome.error
        if fault.attempts >= settings.vendor_report_attempts:
            fault.status, fault.next_attempt_at = FAILED, None
            warnings.append(GAVE_UP.format(title=fault.title, attempts=fault.attempts))
            continue
        wait = settings.vendor_report_retry_seconds * 2 ** (fault.attempts - 1)
        fault.next_attempt_at = now + timedelta(seconds=wait)
        warnings.append(NOT_SENT.format(title=fault.title, attempts=fault.attempts, error=outcome.error))
    db.flush()
    return warnings


def _told(db: Session, fault: CockpitFault) -> _Fault:
    version = db.get(Version, fault.version_id) if fault.version_id else None
    return _Fault(
        id=fault.id,
        fingerprint=fault.fingerprint,
        kind=fault.kind,
        title=fault.title,
        body=fault.body,
        version_number=version.version_number if version is not None else None,
        project=db.get(Project, version.project_id) if version is not None else None,
        founder=db.get(User, fault.reported_by) if fault.reported_by else None,
    )


def _to_plane(fault: _Fault, gateway: Callable[[], PlaneGateway]) -> str:
    """A ticket „Bug“ in the cockpit's module, its doer ``cockpit_doer`` (:func:`plane_tickets.file_ticket`)."""
    ref = plane_tickets.file_ticket(
        None,  # the module is named — no project's module is looked up
        gateway(),
        project=fault.project,
        user=fault.founder,
        source="uat_triage",
        title=fault.title,
        description=fault.body,
        labels=(
            f"{plane_responsible.TICKET_TYPE_GROUP}: Bug",
            f"{plane_responsible.RESPONSIBLE_GROUP}: {settings.cockpit_doer}",
        ),
        doer=settings.cockpit_doer,
        module_name=COCKPIT_MODULE,
    )
    return ref.identifier


def _to_intake(fault: _Fault, _gateway: Callable[[], PlaneGateway]) -> Optional[str]:
    """The fault as JSON to the vendor's intake — the cockpit's version with it, no names of the vendor's people."""
    if not settings.vendor_report_url:
        raise ValueError(NO_URL)
    headers = {"Authorization": f"Bearer {settings.vendor_report_token}"} if settings.vendor_report_token else {}
    answer = httpx.post(
        settings.vendor_report_url,
        json={
            "fingerprint": fault.fingerprint,
            "kind": fault.kind,
            "title": fault.title,
            "body": fault.body,
            "cockpit_version": settings.app_version,
            "app_version": fault.version_number,
        },
        headers=headers,
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    answer.raise_for_status()
    try:
        ref = answer.json().get("id") if answer.content else None
    except (ValueError, AttributeError):
        ref = None
    return str(ref)[:64] if ref is not None else None


_REPORTERS: dict[str, Callable[[_Fault, Callable[[], PlaneGateway]], Optional[str]]] = {
    MODE_PLANE: _to_plane,
    MODE_HTTP: _to_intake,
}
