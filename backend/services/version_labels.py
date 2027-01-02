"""DEV-935 — a ticket carries the label of its version in Plane until the version is in PROD.

Director 25.12.2026: „niečo musíme vymyslieť, aby tikety boli prehladnejšie, aby sme do budúcna nemali podobné zmätky
s tiketami“, then „Súhlasím“ to the label „Verzia: <application> <number>“ on each ticket of a version, taken away after
PROD, so he groups the tickets by version in Plane. Measured that day: 81 of the 89 tickets In Review sat in 18
versions of seven applications waiting for PROD, and only a comment said which version.

The labels are the group „Verzia“ — like „Typ“, „Zodpovedný“ and „Druh práce“ — and a ticket keeps its other labels.
The ticket's moves carry the label (:mod:`backend.services.version_tickets`): put into a version → on; taken out → off;
the version's PROD deploy or its cancelling → the label deleted once no open ticket of the version is left, which takes
it off every ticket in one step. Plane failing on a label never stops the main change; the sentence says so, and
:func:`plan_sync` / :func:`apply_sync` (``python -m backend.scripts.sync_version_labels``) put right what was missed —
and give their labels to the tickets put into versions before DEV-935.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import plane_tickets
from backend.services.plane_gateway import PlaneError, PlaneGateway, PlaneThrottled, name_key
from backend.services.version import number_order_key

GROUP = "Verzia"
#: The colour of the group and its labels in Plane.
COLOR = "#0ea5e9"


def label_of(project_name: str, version_number: str) -> str:
    """„Verzia: NEX DualBook 0.8.0“ — the label of a version as the ticket carries it."""
    return f"{GROUP}: {project_name} {version_number}"


def version_of(label_names: Iterable[str], application: str) -> Optional[str]:
    """DEV-1395 — the number of the *application*'s version the labels name („Verzia: NEX Studio Visual 6.20.0“ →
    ``6.20.0``; the highest when they name more), or ``None``; spaces aside."""
    prefix = label_of(application, "")
    found = []
    for name in label_names:
        name = " ".join(name.split())
        number = name[len(prefix) :] if name.startswith(prefix) else ""
        if re.fullmatch(r"\d+(\.\d+)*", number):
            found.append(number)
    return max(found, key=number_order_key) if found else None


def cockpits_own(name: str) -> bool:
    """DEV-1395 — the label of a version of NEX Studio Visual itself, on the ticket of a fault of the cockpit: it is of
    no project's version — the sync leaves it, the cockpit deletes it once it runs that version."""
    from backend.services.poradca.tickets import COCKPIT_MODULE

    return version_of([name], COCKPIT_MODULE) is not None


def failed(identifier: str, exc: Exception) -> str:
    return f"Štítok verzie na tikete {identifier} sa v Plane nezmenil: {exc}"


def _ours(plane: PlaneGateway) -> dict[str, str]:
    """``{label id: name}`` — the labels of the group „Verzia“; nothing else in Plane is touched."""
    labels = plane.labels()
    groups = {lab["id"] for lab in labels if name_key(lab.get("name", "")) == name_key(GROUP) and not lab.get("parent")}
    return {lab["id"]: lab.get("name", "") for lab in labels if lab.get("parent") in groups}


def carried(plane: PlaneGateway, current: list[str], keep: Optional[str]) -> list[str]:
    """The labels of a ticket that carries *current* once it carries the version label ``keep`` (an id) and no other
    of the group; its other labels stay. Read the ticket first (DEV-1384: a label it carries and the kept ones lack is
    read anew)."""
    ours = _ours(plane)
    after = [label for label in current if label not in ours or label == keep]
    if keep and keep not in after:
        after.append(keep)
    return after


def _carry(plane: PlaneGateway, issue_id: str, keep: Optional[str]) -> None:
    """The ticket carries the version label ``keep`` (an id) and no other of the group; its other labels stay."""
    current = list(plane.get_ticket(issue_id).get("labels") or [])
    after = carried(plane, current, keep)
    if sorted(set(after)) != sorted(set(current)):
        plane.set_labels(issue_id, after)


def ensure(plane: PlaneGateway, label: str) -> str:
    """The id of the version label ``label`` — the group and the label are founded when missing."""
    group = plane.ensure_label(GROUP, color=COLOR)
    return plane.ensure_label(label, color=COLOR, parent=group)


def put_on(plane: PlaneGateway, issue_id: str, label: str) -> None:
    """The ticket carries ``label`` — the group and the label are founded when missing."""
    _carry(plane, issue_id, ensure(plane, label))


def take_off(plane: PlaneGateway, issue_id: str) -> None:
    _carry(plane, issue_id, None)


def named(plane: PlaneGateway, label: str) -> list[str]:
    """The ids of the version labels named ``label`` — none when Plane has no such label."""
    return [label_id for label_id, name in _ours(plane).items() if name_key(name) == name_key(label)]


def delete(plane: PlaneGateway, label: str) -> bool:
    """Delete the version label ``label`` — Plane takes it off every ticket that carried it; ``False`` when Plane has no
    such label (gone already)."""
    found = named(plane, label)
    for label_id in found:
        plane.delete_label(label_id)
    return bool(found)


def has_open_tickets(db: Session, project_id, version_number: str) -> bool:
    """Does a ticket of the version still wait for its PROD deploy — then its label stays."""
    return (
        db.execute(
            select(VersionTicket.id)
            .join(Version, Version.id == VersionTicket.version_id)
            .where(
                Version.project_id == project_id,
                Version.version_number == version_number,
                VersionTicket.closed_at.is_(None),
            )
            .limit(1)
        ).first()
        is not None
    )


@dataclass
class Tidying:
    """What one round of :func:`tidy` did — plain data, safe to hand back from a thread (DEV-1344)."""

    #: The labels deleted now; a label Plane no longer had is in neither list.
    deleted: list[str] = field(default_factory=list)
    #: The labels still to delete.
    left: list[str] = field(default_factory=list)
    why: Optional[str] = None
    #: The round stopped on Plane's load (429) or its time — the rest is for the next round.
    busy: bool = False

    def sentences(self) -> list[str]:
        """A sentence for each label left, for a caller that tells the Manažér at once (a cancelled version)."""
        return [f"Štítok „{label}“ sa v Plane nezmazal: {self.why}" for label in self.left]


def tidy(plane_factory: Callable[[], PlaneGateway], labels: list[str], *, until: Optional[float] = None) -> Tidying:
    """Delete ``labels`` — of versions no open ticket is left in. DEV-1344: the round stops at Plane's first 429 and
    when ``until`` (``time.monotonic()``) passes; what is left is finished by :mod:`backend.services.prod_plane`."""
    from backend.services.version_tickets import OUT_OF_TIME

    if not labels:
        return Tidying()
    try:
        plane = plane_factory()
    except PlaneError as exc:
        return Tidying(left=list(labels), why=str(exc), busy=isinstance(exc, PlaneThrottled))
    done = Tidying()
    for n, label in enumerate(labels):
        if until is not None and time.monotonic() >= until:
            done.left.extend(labels[n:])
            done.why, done.busy = done.why or OUT_OF_TIME, True
            break
        try:
            found = delete(plane, label)
        except PlaneThrottled as exc:
            done.left.extend(labels[n:])
            done.why, done.busy = str(exc), True
            break
        except PlaneError as exc:
            done.left.append(label)
            done.why = str(exc)
        else:
            if found:
                done.deleted.append(label)
    return done


# ── the sync: the tickets put in before DEV-935, and what a failed write left behind ────────────────────────────────


@dataclass(frozen=True)
class Change:
    issue_id: str
    identifier: str
    #: The version label the ticket gets, ``None`` when it only loses some.
    adds: Optional[str]
    removes: tuple[str, ...]


@dataclass(frozen=True)
class SyncPlan:
    changes: tuple[Change, ...]
    #: Labels of the group no open ticket of a version stands behind.
    deletes: tuple[str, ...]


def _wanted(db: Session) -> dict[str, tuple[str, str]]:
    """``{issue id: (identifier, label)}`` — every ticket of a version not closed by a PROD deploy."""
    rows = db.execute(
        select(VersionTicket, Version, Project)
        .join(Version, Version.id == VersionTicket.version_id)
        .join(Project, Project.id == Version.project_id)
        .where(VersionTicket.closed_at.is_(None))
    ).all()
    return {
        link.plane_issue_id: (link.plane_identifier, label_of(project.name, version.version_number))
        for link, version, project in rows
    }


def plan_sync(db: Session, plane: PlaneGateway) -> SyncPlan:
    """What :func:`apply_sync` would change — Plane is only read. It looks at every ticket of a version and every
    ticket in the modules of the cockpit's projects, so a label left on a ticket taken out is found too."""
    wanted = _wanted(db)
    ours = _ours(plane)
    standing = {name_key(label) for _, label in wanted.values()}
    deletes = tuple(sorted({n for n in ours.values() if name_key(n) not in standing and not cockpits_own(n)}))
    gone = {name_key(name) for name in deletes}
    issues: dict[str, dict] = {}
    modules = db.execute(select(Project.plane_module_id).where(Project.plane_module_id.is_not(None))).scalars()
    for module_id in modules:
        for issue in plane.module_tickets(module_id):
            issues[issue["id"]] = issue
    for issue_id in wanted.keys() - issues.keys():
        issue = plane.get_ticket(issue_id)
        if not issue.get("deleted_at") and not issue.get("archived_at"):
            issues[issue_id] = issue
    changes: list[tuple[int, Change]] = []
    for issue_id, issue in issues.items():
        carried = [ours[label] for label in issue.get("labels") or [] if label in ours]
        carried = [name for name in carried if name_key(name) not in gone]  # the delete takes these off
        identifier, label = wanted.get(issue_id, (plane_tickets.identifier(plane, issue), None))
        adds = label if label and name_key(label) not in {name_key(name) for name in carried} else None
        removes = tuple(sorted(name for name in carried if label is None or name_key(name) != name_key(label)))
        if adds or removes:
            changes.append((int(issue.get("sequence_id") or 0), Change(issue_id, identifier, adds, removes)))
    return SyncPlan(tuple(change for _, change in sorted(changes, key=lambda c: c[0])), deletes)


def _patiently(write: Callable[[], None]) -> None:
    """One write, again after a pause while Plane says it gets too many requests — :class:`PlaneError` when it still
    does after the last try."""
    for attempt in range(settings.plane_rate_limit_tries):
        try:
            write()
            return
        except PlaneThrottled:
            if attempt + 1 == settings.plane_rate_limit_tries:
                raise
            time.sleep(settings.plane_rate_limit_pause_seconds)


def apply_sync(plane: PlaneGateway, plan: SyncPlan, *, say: Callable[[str], None]) -> list[str]:
    """Carry out ``plan`` — every change and delete said through ``say``; the sentences of those Plane refused."""
    failures: list[str] = []
    for change in plan.changes:
        try:
            if change.adds:
                _patiently(lambda change=change: put_on(plane, change.issue_id, change.adds))
            else:
                _patiently(lambda change=change: take_off(plane, change.issue_id))
        except PlaneError as exc:
            failures.append(failed(change.identifier, exc))
            say(failures[-1])
            continue
        say(describe(change))
    for label in plan.deletes:
        try:
            _patiently(lambda label=label: delete(plane, label))
        except PlaneError as exc:
            failures.append(f"Štítok „{label}“ sa v Plane nezmazal: {exc}")
            say(failures[-1])
            continue
        say(f"zmazaný štítok „{label}“")
    return failures


def describe(change: Change) -> str:
    parts = ([f"dostane „{change.adds}“"] if change.adds else []) + [f"stratí „{name}“" for name in change.removes]
    return f"{change.identifier}: {', '.join(parts)}"
