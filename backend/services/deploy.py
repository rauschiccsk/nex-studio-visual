"""Service layer for the per-customer Deploy subsystem (v2.0.0, CR-V2-026).

Implements design §3 (Deploy & Customers) — the per-customer, OUT-of-pipeline
deploy backend that productizes ``uat_provisioner.py`` (§3.4 deploy flow, §3.5
acceptance gate, §3.6 versioning, §3.7 fresh-first-then-data-preserving). It is
the engine-agnostic deploy layer the UAT/PROD tabs (CR-V2-027) call.

Four load-bearing invariants this module enforces (all tested):

1. **§3.7 fresh-first-then-data-preserving.** The FIRST install of a customer
   instance is empty; EVERY later deploy PRESERVES the accumulated data +
   secrets + ``extra_hosts`` and runs migrations — it NEVER wipes data or
   rotates secrets by default (the inbox-UAT redeploy incident). The opt-in
   ``force_fresh`` flag forces a fresh re-provision (rotating secrets); the
   default preserves. This is delegated to ``uat_provisioner.provision_uat``
   whose ``rotate_secrets`` parameter already implements the preservation
   contract — deploy.py POINTS INTO it, it does not re-implement secrets.

2. **The never-bypassed UAT acceptance gate (§3.5).** No PROD deploy of a
   (version, customer) is permitted without a recorded ``accept`` event for that
   exact pair (incident 2026-06-10). :func:`deploy` checks the audit-log before
   any PROD provisioning.

3. **Versioning (§3.6).** The first PROD deploy of a project bumps its version
   to ``v1.0.0`` (from the dev ``v0.x.y``); subsequent PROD deploys advance
   independently per customer.

4. **Deploy is ALWAYS manual + outside the Miera autonómie dial (D6/OQ-3).**
   This module has no autonomy hooks; it is driven only by an explicit Manažér
   action (the Nasadiť / Akceptovať buttons).

5. **A deploy fails only when the DEPLOY failed.** An instance that is built, up
   and serving is a success even when something around it is still missing — most
   often the paired NEX Manager a token-launch app takes its signing key from,
   which NEX Studio never creates and which a brand-new customer simply does not
   have yet. Such a gap is reported through ``warnings`` (see :class:`DeployOutcome`
   → ``DeployResult.warnings``), naming what is missing and what to do about it.
   Recording it as ``failed`` instead would ALSO bar :func:`accept` — which requires
   a successful UAT deploy — and so close PROD for that customer permanently, from
   inside the cockpit, over something the deploy did not get wrong (2026-07-28).

**Secret governance (OQ-5 / CLAUDE.md §4/§5).** This module NEVER reads, writes,
logs, or returns secret material. Per-customer secrets live only in the
credentials store (``backend/services/credentials.py``); the deploy backend
points into it (via ``Customer.credential_id``) and ``uat_provisioner`` handles
secret synthesis/preservation behind a ``chmod 600`` ``.env`` that is never
returned. The ``detail`` recorded on a deploy event is a non-secret summary.

Service conventions (mirrors the other services): methods take ``db: Session``
first and only ``flush()``; commit/rollback is the router's job. Errors surface
as :class:`ValueError` for the router to map to HTTP status codes. The
provision+up leg is async (a ~1–2 min docker build) and is injected via
``deploy_runner`` so it is faked in tests (``git``/``docker`` are never spawned).
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, Sequence
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from backend.core import authz, uat_tester
from backend.core.errors import ConflictError, NotFoundError
from backend.db.models.customers import Customer
from backend.db.models.deploy import (
    DEPLOY_STATUS_FAILED,
    DEPLOY_STATUS_OK,
    DEPLOY_STATUS_UNVERIFIED,
    RUNNING_STATUSES,
    DeployEvent,
)
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.schemas.deploy import (
    DEPLOY_CAUSE_AWAITING_SIGNOFF,
    DEPLOY_CAUSE_CI_RED,
    DEPLOY_CAUSE_CI_RUNNING,
    DEPLOY_CAUSE_DRIFT,
    DEPLOY_CAUSE_NONE_FINISHED,
    DEPLOY_CAUSE_OK,
    DEPLOY_CAUSE_REVERIFY_RUNNING,
    DEPLOY_CAUSE_STALE_SIGNOFF,
    DEPLOY_CAUSE_VERSION_BUSY,
)
from backend.services import (
    app_languages,
    backend_reach,
    ci_status,
    cockpit_update,
    dedo_project_proposal,
    deploy_notices,
    deploy_progress,
    deploy_return,
    deploy_source,
    installation_names,
    knowledge_link,
    launch_pairing,
    machine_disk,
    private_access,
    prod_machines,
    project_surfaces,
    public_ingress,
    remote_instance,
    uat_mail_server,
    uat_mailbox,
    uat_provisioner,
)
from backend.services.version import number_order_key

logger = logging.getLogger(__name__)

# The terminal pipeline stage = "Hotovo" = a version is VERIFIED (design §3.1,
# CR-V2-014: reaching ``done`` means *verified*, not *deployed*). Only a verified
# version may be deployed to a customer — the Nasadiť dropdown lists exactly these.
VERIFIED_STAGE = "done"

# The version a first PROD deploy bumps the project to (§3.6). DEV-170: a bare number like every other — the cockpit
# adds the ``v`` itself where one belongs, so the ``v1.0.0`` this was until 21.10.2026 became ``vv1.0.0`` there.
FIRST_PROD_VERSION = "1.0.0"

# v4.0.58 — the launch contract a token-launch app MUST declare in its own ``.env.example``.
#
# ``uat_provisioner._render_env`` keys off these EXACT names: it recognises a token-launch app by
# ``MANAGER_LAUNCH_SIGNING_KEY`` appearing there, and only renders keys the app actually declares. An app
# that names the same thing differently (nex-websites shipped ``NEX_MANAGER_LAUNCH_KEY``) is therefore not
# recognised — its key is SYNTHESISED into a random value nobody else knows, the deploy reports success, and
# the breakage only surfaces when a human clicks "Spustiť" hours later (incident 2026-07-26). Declaring all
# three is the difference between a launchable instance and a dead one, so it is checked BEFORE deploying.
LAUNCH_ENV_KEYS = ("MANAGER_LAUNCH_SIGNING_KEY", "MANAGER_MODULE_SLUG", "MANAGER_DEPLOY_SLUG")

# A "deploy runner" provisions + brings up a customer instance and returns
# ``(ok, detail, url)``. The default points at the real provisioner + docker
# compose up (orchestrator-owned, async); tests inject a fake so no docker is
# spawned. ``detail`` / ``url`` are non-secret. The default runner returns a
# :class:`RunnerResult` — that same 3-tuple, additionally carrying ``.warnings``;
# a runner that returns a plain 3-tuple is read as "no warnings" (see :func:`deploy`).
DeployRunner = Callable[..., Awaitable[tuple[bool, str, Optional[str]]]]


class _WarningTuple(tuple):
    """A plain tuple that ALSO carries ``warnings`` — how both deploy seams gained a warnings channel
    without changing their arity.

    Provisioning has always produced non-fatal notes (no frontend service, an unverifiable DB driver, no
    paired NEX Manager) and they were folded into a ``detail`` string that the screen only shows when a
    deploy FAILED — so on the successful deploys they are about, nobody ever saw them. ``DeployResult``
    has carried a ``warnings`` list for exactly this since it was written; nothing populated it.

    Widening the two seams to 4-tuples would have broken every caller that unpacks them (the HTTP route,
    the injected fake runners in the tests). Subclassing ``tuple`` keeps ``a, b, c = value`` byte-for-byte
    identical while ``value.warnings`` carries the notes to whoever wants them.
    """

    def __new__(cls, items: tuple, warnings: Optional[list[str]] = None):
        outcome = super().__new__(cls, items)
        # DEV-992 — every notice carries its kind; one that does not is caught here.
        outcome.warnings = deploy_notices.checked(warnings or [])
        return outcome


class RunnerResult(_WarningTuple):
    """What :func:`_default_deploy_runner` returns: ``(ok, detail, url)`` + the provisioner's ``warnings`` + whether
    the new version was started on the installation (DEV-68; a failed deploy may still have replaced it)."""

    def __new__(
        cls,
        ok: bool,
        detail: str,
        url: Optional[str],
        warnings: Optional[list[str]] = None,
        *,
        new_version_started: bool = False,
    ):
        result = super().__new__(cls, (ok, detail, url), warnings)
        result.new_version_started = new_version_started
        return result


class DeployOutcome(_WarningTuple):
    """What :func:`deploy` returns: ``(event, url, bumped_to)`` + ``warnings``.

    It IS that 3-tuple, so ``event, url, bumped_to = await deploy(...)`` is unchanged for every existing
    caller; a caller that wants the notes reads ``.warnings`` and hands it to ``DeployResult.warnings``
    (schemas/deploy.py), the field the deploy screen renders as amber ⚠ lines under the customer's row.
    Warnings never mean failure — ``event.status`` stays ``ok``.
    """

    def __new__(cls, event, url: Optional[str], bumped_to: Optional[str], warnings: Optional[list[str]] = None):
        return super().__new__(cls, (event, url, bumped_to), warnings)


# ---------------------------------------------------------------------------
# Resolution helpers
# ---------------------------------------------------------------------------


def _get_customer(db: Session, customer_id: UUID) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Zákazník {customer_id} neexistuje.")
    return customer


def _get_project(db: Session, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise NotFoundError(f"Projekt {project_id} neexistuje.")
    return project


def _resolve_version(db: Session, project_id: UUID, version_number: str) -> Version:
    """The verified version to deploy — it MUST exist for the project (CR-V2-014 boundary).

    Deploy operates only on a version the pipeline has produced; an unknown
    version_number is a hard error (the router maps to 404).
    """
    version = db.execute(
        select(Version).where(Version.project_id == project_id, Version.version_number == version_number)
    ).scalar_one_or_none()
    if version is None:
        # DEV-449: a version graduated to 1.0.0 at its acceptance is still found under the number the screen showed.
        version = db.execute(
            select(Version).where(Version.project_id == project_id, Version.graduated_from == version_number)
        ).scalar_one_or_none()
    if version is None:
        raise NotFoundError(f"Verzia {version_number!r} v tomto projekte neexistuje.")
    return version


def _current_number(db: Session, project_id: UUID, version_number: str) -> str:
    """DEV-449: the number a version carries now — its graduated one when ``version_number`` is what it was before."""
    graduated = db.execute(
        select(Version.version_number).where(Version.project_id == project_id, Version.graduated_from == version_number)
    ).scalar_one_or_none()
    return graduated or version_number


# ---------------------------------------------------------------------------
# Audit-log queries (the acceptance gate + the version × customer matrix)
# ---------------------------------------------------------------------------


def is_accepted(db: Session, customer_id: UUID, version_number: str) -> bool:
    """True iff an ``accept`` event exists for this exact (customer, version) pair (§3.5).

    This is the source of truth for the never-bypassed PROD gate: PROD opens for
    a customer/version ONLY once the Manažér has accepted that customer's UAT of
    that version.
    """
    customer = db.get(Customer, customer_id)
    if customer is not None:
        version_number = _current_number(db, customer.project_id, version_number)  # DEV-449
    stmt = select(DeployEvent.id).where(
        DeployEvent.customer_id == customer_id,
        DeployEvent.version_number == version_number,
        DeployEvent.event_type == "accept",
    )
    return db.execute(stmt).first() is not None


def list_project_events(db: Session, project_id: UUID) -> list[DeployEvent]:
    """Every deploy/accept event for a whole project, newest first (UAT/PROD matrix feed)."""
    stmt = select(DeployEvent).where(DeployEvent.project_id == project_id).order_by(DeployEvent.seq.desc())
    return list(db.execute(stmt).scalars().all())


def current_version(db: Session, customer_id: UUID, environment: str) -> Optional[str]:
    """The version a customer currently runs in ``environment`` — the latest ``deploy`` event that started it.

    Returns ``None`` when the customer has never had a successful deploy to that
    environment. Drives the version × customer matrix cell (§3.3). DEV-68: a deploy whose check failed after the
    new version had started (``unverified``) is the version that runs — showing the previous one would be the
    same lie the files on MAGER told on 11.10.2026.
    """
    stmt = (
        select(DeployEvent.version_number)
        .where(
            DeployEvent.customer_id == customer_id,
            DeployEvent.environment == environment,
            DeployEvent.event_type == "deploy",
            DeployEvent.status.in_(RUNNING_STATUSES),
        )
        .order_by(DeployEvent.seq.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def previous_version(db: Session, customer_id: UUID, environment: str) -> Optional[str]:
    """DEV-941 — the version a customer ran in ``environment`` before the one it runs now; ``None`` before a second
    version. A deployment of the same version again („Nasadiť znova“) does not make it its own predecessor: the changes
    a deployment brought are those of the versions after the previous one, up to the current one."""
    current = current_version(db, customer_id, environment)
    if current is None:
        return None
    stmt = (
        select(DeployEvent.version_number)
        .where(
            DeployEvent.customer_id == customer_id,
            DeployEvent.environment == environment,
            DeployEvent.event_type == "deploy",
            DeployEvent.status.in_(RUNNING_STATUSES),
            DeployEvent.version_number != current,
        )
        .order_by(DeployEvent.seq.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def arrived_at(db: Session, customer_id: UUID, environment: str) -> Optional[datetime]:
    """DEV-995 — when the version the customer runs in ``environment`` came there: the end of its first deployment after
    the last one of another version (its start for a record that kept no end); a deployment of the same version again
    („Nasadiť znova“) is no arrival. ``None`` before any version runs there."""
    current = current_version(db, customer_id, environment)
    if current is None:
        return None
    started = (
        DeployEvent.customer_id == customer_id,
        DeployEvent.environment == environment,
        DeployEvent.event_type == "deploy",
        DeployEvent.status.in_(RUNNING_STATUSES),
    )
    other = db.execute(
        select(DeployEvent.seq).where(*started, DeployEvent.version_number != current).order_by(DeployEvent.seq.desc())
    ).scalar()
    first = db.execute(
        select(DeployEvent.finished_at, DeployEvent.created_at)
        .where(*started, DeployEvent.version_number == current, DeployEvent.seq > (other or 0))
        .order_by(DeployEvent.seq)
        .limit(1)
    ).first()
    return None if first is None else (first.finished_at or first.created_at)


def covered_by_acceptance(db: Session, customer_id: UUID, version_number: str) -> bool:
    """DEV-941 — whether *version_number* is at most the newest version the customer accepted or runs on PROD: an
    acceptance of 1.3.0 carries the 1.2.0 before it, so a change of 1.2.0 tried at the deployment is recorded for it."""
    known = [*accepted_versions(db, customer_id), current_version(db, customer_id, "prod")]
    newest = max((number_order_key(v) for v in known if v), default=None)
    return newest is not None and number_order_key(version_number) <= newest


def last_deploy_attempt_failed(db: Session, customer_id: UUID, environment: str) -> bool:
    """True when the customer's MOST RECENT deploy attempt to ``environment`` FAILED.

    ``current_version`` returns the last SUCCESSFUL version; on its own that HIDES a failed upgrade — the
    matrix cell would read green (the last-good version) while the newest attempt actually errored, so the
    manager never sees the failure in the matrix (honest-by-construction gap). This surfaces it: the FE shows
    the last-good version PLUS a "posledný pokus zlyhal" flag, instead of a silently-stale green cell.
    """
    latest_status = db.execute(
        select(DeployEvent.status)
        .where(
            DeployEvent.customer_id == customer_id,
            DeployEvent.environment == environment,
            DeployEvent.event_type == "deploy",
        )
        .order_by(DeployEvent.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    return latest_status in (DEPLOY_STATUS_FAILED, DEPLOY_STATUS_UNVERIFIED)


def last_successful_deploy(db: Session, customer_id: UUID, environment: str) -> Optional[DeployEvent]:
    """The customer's newest SUCCESSFUL deploy event to ``environment`` — or ``None`` (never deployed).

    ICCINT-117. Zelené „✓ Nasadené“ aj upozornenia žili iba v premennej v pamäti prehliadača (odpoveď
    na klik), takže F5 ich zmazal a obrazovka vyzerala ako pred nasadením. Pritom ``deploy_events`` je
    append-only audit a upozornenia sa doň UŽ ukladali — len ich nikto nečítal späť. **Stav, ktorý platí
    len do prvého refreshu, nie je stav.** Čo nasadenie ohlásilo, číta :func:`deploy_report`.

    Viaže sa na ÚSPEŠNÉ nasadenie, rovnako ako :func:`current_version`: keby čas posunul aj zlyhaný
    pokus, obrazovka by tvrdila, že posledné dobré nasadenie je novšie, než v skutočnosti je. Zlyhanie
    má vlastný, oddelený kanál — :func:`last_deploy_attempt_failed`.
    """
    return db.execute(
        select(DeployEvent)
        .where(
            DeployEvent.customer_id == customer_id,
            DeployEvent.environment == environment,
            DeployEvent.event_type == "deploy",
            DeployEvent.status == "ok",
        )
        .order_by(DeployEvent.seq.desc())
        .limit(1)
    ).scalar_one_or_none()


# DEV-129: until the event kept its warnings in a field of their own, they were glued into its text — the provisioner's
# behind this prefix, the deploy's own after it, each part after " | ".
_LEGACY_PART = " | "
_LEGACY_WARNINGS = "warnings: "


def deploy_report(event: Optional[DeployEvent]) -> tuple[Optional[str], list[str]]:
    """What a deploy reported and its warnings, apart (DEV-129) — ``(None, [])`` when there is no event.

    An event recorded before the warnings had a field of their own carries them in ``detail``; it is split here, when
    read, so the audit log is never rewritten. The provisioner's block stays whole without its English prefix: a
    warning may itself hold „; “, so splitting on it would cut a sentence in two.
    """
    if event is None:
        return None, []
    if event.warnings or not event.detail or _LEGACY_PART not in event.detail:
        return event.detail, deploy_notices.shown(event.warnings or [])
    head, *parts = event.detail.split(_LEGACY_PART)
    return head, deploy_notices.shown(part.removeprefix(_LEGACY_WARNINGS) for part in parts if part.strip())


def project_had_prod_deploy(db: Session, project_id: UUID) -> bool:
    """True iff ANY customer of the project has ever had a successful PROD deploy (§3.6).

    The version bump to v1.0.0 happens on the project's FIRST PROD deploy — across
    all its customers, not per customer (the project graduates once).
    """
    stmt = select(DeployEvent.id).where(
        DeployEvent.project_id == project_id,
        DeployEvent.environment == "prod",
        DeployEvent.event_type == "deploy",
        DeployEvent.status == "ok",
    )
    return db.execute(stmt).first() is not None


# ---------------------------------------------------------------------------
# The version × customer matrix feed (drives the UAT / PROD tabs, CR-V2-027)
# ---------------------------------------------------------------------------


def _is_pre_release(version_number: str) -> bool:
    """Je to ešte vývojové číslo, teda pod 1.0.0? (ICCINT-151)

    Na tomto stojí povýšenie pri prvom ostrom nasadení: povýšiť na 1.0.0 má zmysel len tam, odkiaľ
    sa povyšuje. Projekt, ktorý je už na 1.2.2, by sa tým OZNAČIL NIŽŠÍM číslom, než aký kód nesie —
    a aplikácia by potom tvrdila verziu, ktorou nie je.

    Prázdne alebo nečitateľné číslo sa berie ako vývojové: to je pôvodné správanie a mení sa len
    tam, kde je číslo jasne 1.0.0 alebo vyššie.
    """
    return number_order_key(version_number)[0] < 1


def list_verified_versions(db: Session, project_id: UUID) -> list[str]:
    """The project's deployable version_numbers — offered by Nasadiť (design §3.4).

    Candidates = versions whose pipeline reached the ``done`` phase; each is kept when it has the commit its check is
    bound to (:func:`orchestrator.deployable_commit`, DEV-420) — the deploy builds that commit, so where the project's
    code went since does not matter. Until 17.11.2026 a version was kept only while that commit still was ``HEAD``
    (CR-V2-056), because a deploy built ``HEAD``: NEX Manager 1.6.0 dropped out of the offer the moment 1.7.0 began.

    Ordered ``version_number`` descending so the newest deployable version is the natural default.
    """
    from backend.services.orchestrator import deployable_commit

    rows = db.execute(
        select(Version.id, Version.version_number)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project_id, PipelineState.current_stage == VERIFIED_STAGE)
    ).all()
    verified = [num for (vid, num) in rows if deployable_commit(db, vid)[0]]
    # Sort SEMANTICALLY, not by the SQL string order: version_number mixes 'v1.0.0' (the graduated first-PROD)
    # and '1.1.0', so a string desc put the OLDER 'v1.0.0' first ('v' > '1' in ASCII) and the Nasadiť dropdown
    # (verified_versions[0]) defaulted to an OLD version → accidental old-version deploy risk on UAT + PROD.
    return sorted(verified, key=number_order_key, reverse=True)


def older_than_running(db: Session, project: Project, offered: Sequence[str], running: Optional[str]) -> list[str]:
    """DEV-420: which of ``offered`` are older code than ``running``, the version an installation runs — their
    database migrations do not know its schema, and the app would not start. The commits decide (a version's commit an
    ancestor of the running one's): a first PROD deploy renames its version to 1.0.0, so a version founded before it
    keeps a lower number with newer code. Without both commits, the numbers. The deploy action and the screen ask this
    one rule."""
    if not running or not offered:
        return []
    from backend.services import claude_agent
    from backend.services.orchestrator import deployable_commit, is_ancestor

    ids = dict(
        db.execute(
            select(Version.version_number, Version.id).where(
                Version.project_id == project.id, Version.version_number.in_([*offered, running])
            )
        ).all()
    )
    root = str(claude_agent.PROJECTS_ROOT / project.slug)
    theirs = deployable_commit(db, ids[running])[0] if running in ids else None
    older = []
    for number in offered:
        mine = deployable_commit(db, ids[number])[0] if number in ids else None
        if number == running or (mine and mine == theirs):
            continue
        ancestor = is_ancestor(root, mine, theirs) if mine and theirs else None
        by_numbers = number_order_key(number) < number_order_key(running)
        if ancestor if ancestor is not None else by_numbers:
            older.append(number)
    return older


def newest_deployable_commit(db: Session, project: Project) -> Optional[str]:
    """DEV-420: the commit a deploy of the newest deployable version builds — whose checks (CI) the screen shows."""
    from backend.services.orchestrator import deployable_commit

    offered = list_verified_versions(db, project.id)
    if not offered:
        return None
    version_id = db.execute(
        select(Version.id).where(Version.project_id == project.id, Version.version_number == offered[0])
    ).scalar_one_or_none()
    return deployable_commit(db, version_id)[0] if version_id else None


# ---------------------------------------------------------------------------
# DEV-51 — the project's checks (CI) on the code that would be deployed
# ---------------------------------------------------------------------------


def ci_deploy_cause(ci: Optional[ci_status.StavZostavenia]) -> Optional[str]:
    """Whether the CI state of the code that would be deployed closes Nasadiť — the ONE rule for the matrix and
    for the deploy action itself (DEV-51). ``None`` = CI does not block.

    A deploy builds the version's own commit (DEV-420), so that is the commit whose CI counts. Red blocks; a run
    still going blocks until it finishes; ``unknown`` (unreachable GitHub, a project without checks) does not —
    the same stance as the Verifikácia gate, where a check that cannot be read is no evidence of broken code.

    10.10.2026, NEX Inbox 1.7.0: the release gate the version tag started failed ten minutes after the
    Verifikácia gate had said "CI zelené"; the screen showed "Zostavenie zlyhalo" next to "Hotovo — pripravené na
    nasadenie", and nothing between the two stopped a deploy."""
    if ci is None:
        return None
    if ci.stav == "red":
        return DEPLOY_CAUSE_CI_RED
    if ci.bezi:
        return DEPLOY_CAUSE_CI_RUNNING
    return None


def _ci_block(
    db: Session, project: Project, verified_versions: list[str], ci: Optional[ci_status.StavZostavenia]
) -> Optional[dict]:
    """The deploy block for a CI that closes Nasadiť — naming the version the manager would deploy — or ``None``."""
    cause = ci_deploy_cause(ci) if verified_versions else None
    if cause is None or ci is None:
        return None
    version_number = verified_versions[0]
    version_id = db.execute(
        select(Version.id).where(Version.project_id == project.id, Version.version_number == version_number)
    ).scalar_one_or_none()
    block = {
        "cause": cause,
        "version_number": version_number,
        "version_id": version_id,
        "can_reverify": False,
        "ci_detail": ci.detail,
        "ci_url": ci.url,
    }
    if cause == DEPLOY_CAUSE_CI_RED and version_id is not None:
        block.update(_where_the_fix_is(db, project, version_id))
    return block


def _where_the_fix_is(db: Session, project: Project, version_id: UUID) -> dict:
    """DEV-57 — where the manager continues when the checks failed: the fix already begun (the newest version of
    the project started after the blocked one and not finished — a fast fix or a new version), else Dedo's brief
    waiting on the project. Neither → the screen offers to start a fast fix.

    10.10.2026, NEX Inbox 1.7.0: the notice said „oprav ju rýchlou opravou“ but offered only „Otvoriť verziu“ —
    the finished version, not the fix; the Director had to ask how to go on (a brief for the fix was waiting)."""
    blocked_at = select(Version.created_at).where(Version.id == version_id).scalar_subquery()
    newer = db.execute(
        select(Version.id, Version.version_number)
        .outerjoin(PipelineState, PipelineState.version_id == Version.id)
        .where(
            Version.project_id == project.id,
            Version.created_at > blocked_at,
            or_(PipelineState.current_stage.is_(None), PipelineState.current_stage != VERIFIED_STAGE),
        )
        .order_by(Version.created_at.desc())
        .limit(1)
    ).first()
    brief = dedo_project_proposal.open_for_project(db, project.id)
    return {
        "next_version_id": newer.id if newer else None,
        "next_version_number": newer.version_number if newer else None,
        "dedo_brief": brief.proposed_action if brief is not None else None,
    }


# ---------------------------------------------------------------------------
# Why Nasadiť is closed (v4.0.54) — the cause the deploy screen renders
# ---------------------------------------------------------------------------

#: ``version_verified`` provenances that mean "was verified, the code then moved on" (both anchor shapes).
DRIFT_PROVENANCES = ("hotovo_drift", "sha_drift")

#: Pipeline statuses ``apply_action('overit_znovu')`` accepts — it fail-closes on everything else. The
#: button may be offered ONLY for these, or it would 400 the moment a manager trusted it.
REVERIFIABLE_STATUSES = ("done", "awaiting_manazer")

#: The pipeline status that means a turn is in flight on this version.
AGENT_WORKING_STATUS = "agent_working"


def deployability(
    db: Session,
    project: Project,
    *,
    verified_versions: list[str],
    user: Optional[object] = None,
) -> dict:
    """WHY the Nasadiť button is closed, in a form the deploy screen can render (v4.0.54).

    ``list_verified_versions`` recomputes "verified" against live git, so a version silently drops out of the
    deployable list when the repo moves past the commit it was checked at. The matrix used to carry only the
    (now empty) list, so the UAT/PROD screen greyed Nasadiť out with no cause, no affected version and no way
    back — the manager had to leave the cockpit (incident 2026-07-26, nex-websites). The backend ALREADY knows
    the cause: :func:`orchestrator.version_verified` returns ``(is_verified, provenance)`` and the provenance
    was thrown away. This surfaces it, plus the identity of the affected version and whether THIS user may
    trigger the recovery.

    Returns ``cause`` (one of the ``DEPLOY_CAUSE_*`` constants in :mod:`backend.schemas.deploy`), the
    affected ``version_number`` / ``version_id`` (``None`` when no version is implicated), and
    ``can_reverify``.

    Both halves of ``version_verified`` matter. A version that IS verified but has not reached the deployable
    ``done`` stage — the ordinary state right after a Verifikácia PASS, which settles at ``awaiting_manazer``
    — is one approval click away, NOT stale; calling it stale would be a confidently false claim on the most
    common not-deployable state. Only a version that is NOT verified and WAS signed off once is stale.

    ``can_reverify`` is computed HERE, not in the frontend: the matrix is readable by any user with project
    access, but ``overit_znovu`` goes through ``authz.assert_version_access(...)``
    (``api/routes/pipeline.py``), and the response carries no project owner for the frontend to check. It is
    granted ONLY for :data:`DEPLOY_CAUSE_DRIFT` — a drifted version in a state the handler actually accepts
    (:data:`REVERIFIABLE_STATUSES`). Every other shape gets no button: one that 400s or 403s would just move
    the dead end one click further.

    The candidate scan is newest-version-first and reports the FIRST version with a story to tell, so the
    explanation is about the version the manager would actually deploy. Versions that never got anywhere are
    skipped rather than reported as a cause. It is NOT capped: a cap would let a run of abandoned newer
    versions hide an older, one-click-recoverable one behind a false "nothing was ever finished", and with
    ``head`` supplied every probe is a DB read (no subprocess). The whole path runs only when nothing is
    deployable.
    """
    from backend.services import claude_agent
    from backend.services.orchestrator import (
        _repo_head,
        deployable_commit,
        ever_signed_off,
        reverify_in_flight,
        version_verified,
    )

    none_implicated = {"version_number": None, "version_id": None, "can_reverify": False}
    if verified_versions:
        return {"cause": DEPLOY_CAUSE_OK, **none_implicated}

    rows = db.execute(
        select(
            Version.id,
            Version.version_number,
            PipelineState.current_stage,
            PipelineState.status,
            PipelineState.is_regate,
        )
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project.id)
    ).all()
    if not rows:
        return {"cause": DEPLOY_CAUSE_NONE_FINISHED, **none_implicated}

    candidates = sorted(rows, key=lambda row: number_order_key(row[1]), reverse=True)
    head = _repo_head(claude_agent.PROJECTS_ROOT / project.slug)  # read HEAD ONCE per project (batch)

    for version_id, version_number, stage, status, is_regate in candidates:
        is_verified, provenance = version_verified(db, version_id, head=head)
        if stage == VERIFIED_STAGE and deployable_commit(db, version_id)[0] is None and is_verified:
            # DEV-420: finished and checked, but with no commit to deploy from (passed while the repository could not be
            # read, or its commit is gone) — the remedy is the version's own: check it again and sign it.
            cause = DEPLOY_CAUSE_STALE_SIGNOFF
        elif provenance in DRIFT_PROVENANCES:
            if status in REVERIFIABLE_STATUSES:
                cause = DEPLOY_CAUSE_DRIFT
            elif status == AGENT_WORKING_STATUS and reverify_in_flight(
                db, version_id, current_stage=stage, is_regate=bool(is_regate)
            ):
                cause = DEPLOY_CAUSE_REVERIFY_RUNNING
            else:
                cause = DEPLOY_CAUSE_VERSION_BUSY
        elif is_verified:
            # Verified, yet absent from the deployable list ⇒ it has not reached the ``done`` stage. The
            # normal post-PASS state: it needs the manager's Hotovo approval, nothing more.
            cause = DEPLOY_CAUSE_AWAITING_SIGNOFF
        elif ever_signed_off(db, version_id):
            cause = DEPLOY_CAUSE_STALE_SIGNOFF
        else:
            continue  # never finished — no story to tell about this one, try the next older version
        return {
            "cause": cause,
            "version_number": version_number,
            "version_id": version_id,
            "can_reverify": (
                cause == DEPLOY_CAUSE_DRIFT and user is not None and authz.is_owner_or_admin(user, project.created_by)
            ),
        }

    return {"cause": DEPLOY_CAUSE_NONE_FINISHED, **none_implicated}


def missing_launch_env_keys(project_path: Path) -> list[str]:
    """Which :data:`LAUNCH_ENV_KEYS` a token-launch app fails to declare (v4.0.58). Empty list = wireable.

    Reads the SAME MERGED source ``uat_provisioner.generate_uat_env`` renders from — the project's
    ``.env.example`` PLUS the backend service's ``environment:`` block in its ``docker-compose.yml`` — because
    an app may legitimately declare its env in either. Checking only ``.env.example`` would have blocked BOTH
    live token-launch apps (nex-shopify and nex-websites declare these three in compose, not in the env file),
    i.e. it would have broken working deploys to prevent a broken one.

    Fails OPEN on an unreadable/unparseable project: if we cannot tell, we must not block a deploy on a guess —
    the post-deploy :func:`uat_launch_wired` proof still catches a genuinely unlaunchable instance, and it
    catches it on evidence rather than on inference.
    """
    declared: dict = {}
    try:
        declared.update(uat_provisioner._parse_env_file(project_path / ".env.example"))
    except OSError:
        pass
    try:
        services = uat_provisioner.load_source_compose(project_path)["services"]
        be_service = uat_provisioner.identify_service_roles(services)["backend"]
        be_env = (services.get(be_service) or {}).get("environment") or {}
        if isinstance(be_env, dict):
            declared.update(be_env)
    except (OSError, KeyError, ValueError, TypeError):
        if not declared:
            return []  # nothing readable at all → do not guess; the post-deploy proof decides
    return [key for key in LAUNCH_ENV_KEYS if key not in declared]


def uat_launch_wired(customer: Customer, project: Project) -> bool:
    """Can NEX Studio actually mint a launch ticket for this customer's deployed UAT? (v4.0.58)

    The behavioural proof that the deploy delivered a USABLE instance: it reads the deployed ``.env`` exactly
    as the "Spustiť" button does and mints against it. Catches what the up-front declaration gate cannot —
    an app that names everything correctly but whose key was never wired (no paired NEX Manager), which the
    provisioner writes as EMPTY rather than a mismatching synthetic.

    The minted URL is DISCARDED; only the fact that minting succeeded is returned. No secret is read into
    the caller (§4) — the key stays inside ``uat_launch``.
    """
    from backend.services import uat_launch

    return (
        uat_launch.build_uat_launch_url(
            _customer_dir_slug(customer),
            project.slug,
            _instance_url(customer, "uat", project),
            # This ticket is minted and thrown away — the question is only "could it be signed at all".
            # It is never sent anywhere, so the subject names what it is rather than pretending to be a person.
            subject="deploy-self-check",
        )
        is not None
    )


def _token_modules_of(db: Session, customer_dir: str) -> list[str]:
    """The projects this customer has that open from its NEX Manager — by the customer's folder name (DEV-69)."""
    rows = db.execute(
        select(Project.slug, Customer)
        .join(Customer, Customer.project_id == Project.id)
        .where(Project.auth_mode == "token")
    ).all()
    return sorted({slug for slug, customer in rows if _customer_dir_slug(customer) == customer_dir})


def _launch_pairing_warning(
    customer_dir: str, environment: str, deploy_host: Optional[str], modules: list[str]
) -> Optional[str]:
    """:func:`launch_pairing.customer_warning` for one customer's environment, read where it runs (DEV-69).

    ``None`` when there is nothing to compare — no NEX Manager installed there, or a file that cannot be read: not
    being able to tell never raises an alarm."""
    from backend.services import remote_instance

    root = uat_provisioner.PROD_ROOT if environment == "prod" else uat_provisioner.UAT_ROOT

    def _env(app: str) -> Optional[dict[str, str]]:
        folder = root / customer_dir / app
        if deploy_host:
            text, error = remote_instance.read_text(folder, ".env", deploy_host=deploy_host)
            return None if error or text is None else uat_provisioner._parse_env_text(text)
        return uat_provisioner._parse_env_file(folder / ".env") if (folder / ".env").is_file() else None

    manager_env = _env(launch_pairing.MANAGER_PROJECT)
    if not manager_env:
        return None
    module_envs = {slug: env for slug in modules if (env := _env(slug))}
    # DEV-278: a redeploy pairs an app with its Manager on another machine too.
    return launch_pairing.customer_warning(manager_env, module_envs, redeploy_repairs=True)


#: DEV-271 — the deploy's sentence when the door was not tried because the Manager would not let the operator in.
DOOR_UNVERIFIED = (
    "Vstup do aplikácie NEX Studio Visual neoverilo: {reason}, takže vstupenka na jeho meno by neprešla. Vyskúšaj "
    "vstup z NEX Managera účtom, ktorý má aplikáciu pridelenú."
)


def _uat_door_warning(db: Session, customer: Customer, project: Project, actor_id: Optional[UUID]) -> Optional[str]:
    """The plain-Slovak warning when a freshly deployed app cannot actually be entered — or ``None``.

    ICCINT-69. The ticket is minted for the person who ran the deploy (ICCINT-61: a ticket in a made-up name
    is one no Manager can resolve, so it would fail for the wrong reason and the warning would mislead). No
    actor, no probe — better silent than crying wolf about a door nobody tried.
    """
    from backend.services import uat_launch

    if actor_id is None:
        return None
    operator = db.execute(select(User.username).where(User.id == actor_id)).scalar_one_or_none()
    if not operator:
        return None
    # DEV-271 — a person the customer's Manager would not let in is not a broken door: say who, not „pokazený vstup“.
    reason = uat_launch.operator_cannot_enter(_customer_dir_slug(customer), project.slug, operator)
    if reason:
        return DOOR_UNVERIFIED.format(reason=reason)
    opens, detail = uat_launch.uat_door_opens(
        _customer_dir_slug(customer),
        project.slug,
        _instance_url(customer, "uat", project),
        subject=operator,
    )
    if opens is not False:
        return None  # entered, or could not tell — ignorance never raises an alarm
    return (
        f"Nasadenie prebehlo, ale do aplikácie sa nedá vojsť: {detail}. "
        "Aplikácia beží — pokazený je vstup, takže ju zatiaľ neodovzdávaj používateľom."
    )


def accepted_versions(db: Session, customer_id: UUID) -> list[str]:
    """The version_numbers a customer has a recorded UAT acceptance for (§3.5).

    These are the ONLY versions whose PROD deploy is open for this customer — the
    never-bypassed acceptance gate, surfaced to the PROD tab so a blocked Nasadiť
    is shown disabled rather than failing on submit. Deduplicated, newest first.
    """
    stmt = (
        select(DeployEvent.version_number)
        .where(
            DeployEvent.customer_id == customer_id,
            DeployEvent.event_type == "accept",
        )
        .order_by(DeployEvent.seq.desc())
    )
    # Preserve newest-first order while de-duplicating repeat acceptances.
    seen: set[str] = set()
    result: list[str] = []
    for version_number in db.execute(stmt).scalars().all():
        if version_number not in seen:
            seen.add(version_number)
            result.append(version_number)
    return result


def uat_versions_to_test(db: Session, project: Project, customer_id: UUID) -> list[str]:
    """DEV-247 — the versions a customer's UAT installation carries that the customer has not accepted, oldest first.

    28.10.2026, NEX Manager for MÁGERSTAV: PROD ran 1.2.2, UAT got 1.4.1 — a fast fix carrying the never-accepted
    1.3.0 and 1.4.0 — and the guide showed 1.4.1 alone („Nie je čo skúšať“). The range runs from the newest version
    the customer accepted or runs on PROD (exclusive) to the one on UAT (inclusive), finished builds only. No UAT
    installation — nothing to try.

    DEV-655 — a customer with nothing accepted and nothing on PROD counts from what any customer of the project
    accepted or runs on PROD (:func:`_tried_at_any_customer`), and from the first finished version when nobody has
    either. 07.12.2026: NEX DualBook and NEX Finance, never accepted anywhere, showed MÁGERSTAV 3 changes of the
    version on UAT and none of the app's 69 and 17 before it; a new customer of NEX Inbox (20 versions, 9 accepted at
    MÁGERSTAV) still tries only what came after them. Director: „Súhlasím, implementuj.“
    """
    on_uat = current_version(db, customer_id, "uat")
    if on_uat is None:
        return []
    known = [v for v in (*accepted_versions(db, customer_id), current_version(db, customer_id, "prod")) if v]
    if not known:
        known = _tried_at_any_customer(db, project)
    base = max((number_order_key(v) for v in known), default=None)
    top = number_order_key(on_uat)
    finished = db.execute(
        select(Version.version_number)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project.id, PipelineState.current_stage == VERIFIED_STAGE)
    ).scalars()
    between = sorted(
        (v for v in finished if (base is None or base < number_order_key(v)) and number_order_key(v) < top),
        key=number_order_key,
    )
    return [*between, on_uat]


def _tried_at_any_customer(db: Session, project: Project) -> list[str]:
    """DEV-655 — the versions some customer of the project accepted or runs on PROD: what was tried before."""
    customers = db.execute(select(Customer.id).where(Customer.project_id == project.id)).scalars().all()
    tried: list[str] = []
    for customer_id in customers:
        tried.extend(accepted_versions(db, customer_id))
        on_prod = current_version(db, customer_id, "prod")
        if on_prod:
            tried.append(on_prod)
    return tried


def _acceptance_refusal(db: Session, customer: Customer, project: Project, uat_version: Optional[str]) -> Optional[str]:
    """DEV-1130 — why „Akceptovať“ of the version on the customer's UAT waits (:func:`uat_checks.acceptance_refusal`);
    ``None`` with nothing on UAT or the version accepted already — read only then, so a row with nothing to accept reads
    no guide."""
    if uat_version is None or uat_version in accepted_versions(db, customer.id):
        return None
    from backend.services import uat_checks  # the UAT checks read deploy — asked only here

    return uat_checks.acceptance_refusal(uat_checks.acceptance_progress(db, customer, project, uat_version))


def build_matrix(
    db: Session,
    project: Project,
    user: Optional[object] = None,
    *,
    ci: Optional[ci_status.StavZostavenia] = None,
) -> dict:
    """Assemble the version × customer matrix for a project's UAT/PROD tabs (§3.3).

    One read returns everything both tabs render:
      * ``verified_versions`` — the deployable version_numbers (Nasadiť dropdown).
      * ``deployability`` — when that list is EMPTY, WHY it is empty, which version is implicated and
        whether this user may re-verify it (:func:`deployability`), so the screen explains a closed
        Nasadiť instead of just greying it out.
      * ``can_accept`` — whether this user may record a UAT acceptance at all (the ri-only PROD gate).
      * ``can_deploy_prod`` — whether this user may deploy to PROD at all (the ri-only deploy gate; UAT
        deploy stays open to the project owner).
      * ``rows`` — per customer: the currently-deployed UAT and PROD versions plus
        the versions accepted-for-PROD (so the PROD tab can disable Nasadiť until
        that (version, customer) is accepted — the never-bypassed gate).

    Because deployment is per customer, different customers may carry different
    ``uat_version`` / ``prod_version`` at the same time (§3.3). The shape is a
    plain dict the route serialises via the Pydantic response model.
    """
    customers = (
        db.execute(select(Customer).where(Customer.project_id == project.id).order_by(Customer.created_at.desc()))
        .scalars()
        .all()
    )

    # DEV-728 — a token app's walkthrough offers its customer's NEX Manager in UAT (sign in as another person there).
    manager_uat = (
        manager_urls(db, "uat")
        if project.auth_mode == "token" and project.slug != launch_pairing.MANAGER_PROJECT
        else {}
    )

    # DEV-584/585 — what each customer lacks before a deploy, read from the working tree as the customer form reads the
    # settings it asks for; the deploy reads the same from what it deploys, before any teardown.
    from backend.services import claude_agent, deploy_readiness, env_contract

    _tree = claude_agent.PROJECTS_ROOT / project.slug
    settings_contract = env_contract.for_project(_tree)
    legacy_admin = env_contract.declares_legacy_admin(_tree)

    def _missing(customer: Customer, environment: str) -> dict:
        readiness = deploy_readiness.of_customer(
            db, settings_contract, customer, environment, legacy_admin=legacy_admin
        )
        return {
            "settings": [
                {
                    "key": s.key,
                    "kind": s.kind,
                    "label": s.label,
                    "group": s.group,
                    "hint": s.hint,
                    # DEV-873 — missing because switched off in PROD: what the row takes becomes the PROD value.
                    "switched_off": s.key in readiness.switched_off,
                }
                for s in readiness.settings
            ],
            "admin_password": readiness.admin_password,
            "apps": [{"slug": a.slug, "name": a.name} for a in readiness.apps],
            "said": deploy_readiness.sentences(
                readiness, app=project.name, customer=customer.name, environment=environment
            ),
        }

    # DEV-1113 — a deploy to UAT that would cut a run of Tester off is greyed out with why (the deploy refuses it too).
    from backend.services.skusac import runner as skusac_runner

    rows = []
    for customer in customers:
        uat_version = current_version(db, customer.id, "uat")
        prod_version = current_version(db, customer.id, "prod")
        uat_last = last_successful_deploy(db, customer.id, "uat")
        prod_last = last_successful_deploy(db, customer.id, "prod")
        uat_detail, uat_warnings = deploy_report(uat_last)
        prod_detail, prod_warnings = deploy_report(prod_last)
        # DEV-992 — the sentences that are only information, drawn apart from the warnings.
        uat_information = deploy_notices.shown(uat_last.information or []) if uat_last else []
        prod_information = deploy_notices.shown(prod_last.information or []) if prod_last else []
        rows.append(
            {
                "customer_id": customer.id,
                "customer_name": customer.name,
                "customer_slug": customer.slug,
                "subdomain": customer.subdomain,
                "uat_version": uat_version,
                "prod_version": prod_version,
                # DEV-941: the PROD page offers the changes tried at its last deployment — of the versions after this.
                "prod_previous_version": previous_version(db, customer.id, "prod"),
                # DEV-274: the machine PROD goes to — the PROD page says it at the customer's row.
                "prod_machine": prod_machines.label(customer.prod_host),
                # Honest-by-construction (audit #5): a failed newest attempt must not read as a green cell —
                # surface it alongside the last-good version so the manager sees the upgrade didn't land.
                "uat_last_attempt_failed": last_deploy_attempt_failed(db, customer.id, "uat"),
                "prod_last_attempt_failed": last_deploy_attempt_failed(db, customer.id, "prod"),
                # ICCINT-117: KEDY sa naposledy úspešne nasadilo a ČO to ohlásilo. Bez toho obrazovka
                # držala potvrdenie iba v pamäti prehliadača a prvý F5 ho zmazal — stav, ktorý neprežije
                # refresh, nie je stav. Údaje ležia v append-only audite; doteraz sa len nečítali späť.
                "uat_last_deploy_at": uat_last.created_at if uat_last else None,
                "uat_last_deploy_detail": uat_detail,
                "uat_last_deploy_warnings": uat_warnings,
                "uat_last_deploy_information": uat_information,
                "uat_last_deploy_seconds": deploy_seconds(uat_last),  # DEV-644
                "prod_last_deploy_at": prod_last.created_at if prod_last else None,
                "prod_last_deploy_detail": prod_detail,
                "prod_last_deploy_warnings": prod_warnings,
                "prod_last_deploy_information": prod_information,
                "prod_last_deploy_seconds": deploy_seconds(prod_last),  # DEV-644
                "accepted_versions": accepted_versions(db, customer.id),
                # DEV-247: what the UAT guide asks this customer to try — every version on UAT it has not accepted.
                "uat_versions_to_test": uat_versions_to_test(db, project, customer.id),
                # Each tab links to its live instance only once it has a deploy there (§3.5 "link to the URL");
                # None hides the link. Audit Theme 4: PROD now carries its own link, mirroring UAT.
                "uat_url": _instance_url(customer, "uat", project) if uat_version else None,
                "manager_uat_url": manager_uat.get(_customer_dir_slug(customer)),
                # DEV-1068 — whether the customer's NEX Manager in UAT opens this app now, read from both installations.
                "uat_launch_pairing": (
                    _launch_pairing_warning(_customer_dir_slug(customer), "uat", None, [project.slug])
                    if uat_version and manager_uat.get(_customer_dir_slug(customer))
                    else None
                ),
                "prod_url": _instance_url(customer, "prod", project) if prod_version else None,
                # DEV-164: a Web project's installation has an address for every frontend.
                "uat_urls": _frontend_urls(_instance_url(customer, "uat", project), project) if uat_version else [],
                "prod_urls": _frontend_urls(_instance_url(customer, "prod", project), project) if prod_version else [],
                "uat_missing": _missing(customer, "uat"),
                "prod_missing": _missing(customer, "prod"),
                "uat_tester_busy": skusac_runner.deploy_would_interrupt(db, customer, project, user),
                "acceptance_refusal": _acceptance_refusal(db, customer, project, uat_version),
            }
        )

    verified = list_verified_versions(db, project.id)
    # DEV-420: per installation, the offered versions it cannot go back to — the same rule the deploy action asks.
    for row in rows:
        row["uat_older_versions"] = older_than_running(db, project, verified, row["uat_version"])
        row["prod_older_versions"] = older_than_running(db, project, verified, row["prod_version"])
    # DEV-51: a finished version is still not deployable while the checks on the code that would be deployed are
    # red or running. ``ci`` is read by the caller (it asks GitHub); ``None`` = not known, never a block.
    ci_block = _ci_block(db, project, verified, ci)
    # One predicate, read three times below — see the note on the flags.
    _may_operate = user is not None and authz.is_owner_or_admin(user, authz.project_owner_id(project))

    return {
        "project_slug": project.slug,
        "auth_mode": project.auth_mode,
        "verified_versions": [] if ci_block else verified,
        # All three collapse to ONE rule under the ownership model: the owner may do everything on his own
        # project — deploy UAT, deploy PROD, record an acceptance — and so may ``admin``. Nobody else can
        # see the project at all, so there is no third case left to express.
        #
        # They are computed from ``authz.is_owner_or_admin``, the SAME predicate the routes enforce, and
        # not re-derived by hand. Three hand-rolled copies of a rule is how the screen and the API came to
        # disagree in both directions before: a live-looking button that 403s, and a greyed-out button on
        # an action the caller was in fact allowed. One source, one answer.
        "can_accept": _may_operate,
        "can_deploy_prod": _may_operate,
        # DEV-929 — a UAT tester deploys to UAT (the PROD flag above stays closed to it, and so does the acceptance).
        "can_deploy": _may_operate or (user is not None and uat_tester.is_tester(user)),
        # v4.0.54: WHY the Nasadiť button is closed, so the screen never greys out in silence. Computed from
        # the SAME verified list (no second recompute) — see :func:`deployability`.
        "deployability": ci_block or deployability(db, project, verified_versions=verified, user=user),
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# The default deploy runner (real provision + docker compose up)
# ---------------------------------------------------------------------------


def _started(outcome) -> bool:
    """Whether the orchestrator's instance deploy started the new version (DEV-68) — ``False`` for a plain pair."""
    from backend.services import orchestrator

    return isinstance(outcome, orchestrator.InstanceDeployResult) and outcome.new_version_started


def _vrat_predpis_po_zlyhani(
    ok: bool, detail: str, result, deploy_host: Optional[str], *, new_version_started: bool = False
) -> str:
    """Po NEÚSPEŠNOM nasadení vráť na cieľ predpis, ktorý tam bol predtým (ICCINT-151).

    **Prečo.** 25.09.2026 na ostrom NEX Inboxe MÁGERSTAVU: nasadenie prekročilo časový limit, ale
    predpis na MAGERi už ukazoval na verziu 1.5.6, ktorej obrazy sa nepostavili. Kontajnery bežali
    ďalej na 1.5.5, takže zákazník nič nespozoroval — ale pri najbližšom reštarte by sa aplikácia pokúsila
    naštartovať z nového predpisu, obrazy by nenašla a **nenaštartovala by vôbec**. Nesúlad si všimol
    človek pri kontrole; sám sa neohlásil.

    ⚠️ Vracia sa len pri ZLYHANÍ. Po úspechu je nový predpis ten správny.

    ⚠️ Zlyhanie vrátenia sa PRIPÍŠE do hlásenia, nie zamlčí: vtedy na cieli zostal predpis, ktorý tam
    nepatrí, a to sa musí dozvedieť človek — je to horší stav než samotné zlyhané nasadenie.

    ⚠️ DEV-68: only while the new version was NOT started. 11.10.2026 on NEX Inbox of MAGERSTAV the new containers
    ran and the database was migrated when the last check failed; putting the old compose back left containers
    1.7.1 under files 1.5.6 — the next start from the files would have brought back the old code over the new schema.
    Once the new version runs, the files stay the new ones and the sentence says why.
    """
    if ok or not (deploy_host or "").strip():
        return detail
    if new_version_started:
        return (
            f"{detail} Nová verzia na cieli už beží, preto predpis ostal na nej — návrat na predchádzajúci by "
            "inštaláciu rozladil (kontajnery novej verzie, predpis starej). Skontroluj aplikáciu skôr, než "
            "nasadíš znovu."
        )
    predchadzajuce = getattr(result, "previous_files", None)
    if not predchadzajuce:
        return detail
    from backend.services import remote_instance

    chyba = remote_instance.write_files(result.uat_dir, predchadzajuce, deploy_host=deploy_host)
    if chyba:
        return f"{detail} ⚠️ Predpis na cieli sa NEPODARILO vrátiť ({chyba}) — ukazuje na verziu, ktorá nevznikla."
    return f"{detail} Predpis na cieli vrátený do stavu pred nasadením."


#: DEV-836 — the longest the return of the previous files waits in its thread; the write on the other machine stops at
#: :data:`remote_instance.WRITE_FILES_TIMEOUT`.
RESTORE_FILES_CAP = remote_instance.WRITE_FILES_TIMEOUT + 20

#: DEV-836 — what the deploy says when the return of the previous files did not finish in time.
RESTORE_FILES_LATE = (
    "⚠️ Vrátenie predpisu na cieli neskončilo do {cap:g} s — treba na cieli overiť, či predpis neukazuje na verziu, "
    "ktorá nevznikla."
)


async def _restore_files_after_failure(
    ok: bool, detail: str, result, deploy_host: Optional[str], *, new_version_started: bool = False
) -> str:
    """DEV-836 — :func:`_vrat_predpis_po_zlyhani` in a thread: it writes the previous files back on the other machine
    over SSH (up to 180 s), work for a thread, never for the loop. Only plain values cross; a return still running at
    the cap is said, never hidden."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking  # at call time — a test may stand in for it

    try:
        return await run_blocking(
            _vrat_predpis_po_zlyhani,
            ok,
            detail,
            result,
            deploy_host,
            new_version_started=new_version_started,
            cap=RESTORE_FILES_CAP,
        )
    except BlockingWorkTimedOut:
        return f"{detail} {RESTORE_FILES_LATE.format(cap=RESTORE_FILES_CAP)}"


#: DEV-238 — why „nanovo“ is refused on a production installation; the deploy screen shows the sentence as it is.
FRESH_PROD_REFUSAL = (
    "Ostrá inštalácia sa nanovo nestavia — zahodili by sa dáta zákazníka. „Postaviť nanovo“ je len pre UAT."
)


async def _default_deploy_runner(
    *,
    project_slug: str,
    uat_slug: str,
    version_number: str,
    force_fresh: bool,
    admin_password: Optional[str] = None,
    deploy_host: Optional[str] = None,
    customer_values: Optional[dict[str, str]] = None,
    settings_switched_off: frozenset[str] = frozenset(),
    customer_name: Optional[str] = None,
    installation_language: Optional[str] = None,
    source: Optional[deploy_source.DeploySource] = None,
    provision: Optional[Callable[..., uat_provisioner.ProvisionResult]] = None,
) -> tuple[bool, str, Optional[str]]:
    """Provision (preserve-by-default) then bring up a customer instance — environment-aware.

    DEV-635: ``provision`` — the render to use instead of :func:`uat_provisioner.provision_uat` — is how „Prevziať
    inštaláciu“ runs THIS runner rather than a copy of it: the adoption hands the render that may write over the
    hand-written folder it is adopting (``instance_adoption.provision_over_hand_written``). Nothing else passes it, so
    „Nasadiť“ never writes over a folder the cockpit did not generate (Director 28.07.2026).

    DEV-420: ``source`` — the export of the deployed version's commit — is what the installation is rendered from, and
    its commit is what the images are built from; without it (a deploy outside a version) the project's folder and
    ``HEAD``, as before.

    The environment + PROD layout are derived from the instance slug (``<base>-<env>``, see
    :func:`_instance_slug`): a ``-prod`` suffix selects PROD — provisioning the clean
    ``/opt/customers/<customer>/<full-project-slug>/`` layout with ``<customer>-<app>-*`` names + the
    ``<customer>-<app>.isnex.eu`` Traefik host — else UAT (``/opt/uat/<slug>/``, unchanged). The
    runner's public seam stays ``(project_slug, uat_slug, version_number, force_fresh)`` so an
    injected/faked runner is untouched; the env is threaded to the provisioner + deployer HERE.

    Renders via :func:`uat_provisioner.provision_uat` (``rotate_secrets=force_fresh`` — default False
    PRESERVES secrets + data + extra_hosts and runs migrations on ``up``), then delegates the build/up
    + serve-verify to the orchestrator (``_run_uat_deploy`` / ``_run_prod_deploy``). Returns a
    :class:`RunnerResult` — the unchanged ``(ok, detail, url)`` triple, additionally carrying the
    provisioner's non-fatal ``warnings``; never raises (the orchestrator leg already returns a tuple).
    The ``.env`` content is never read/returned here — only the non-secret deploy outcome.

    Imported lazily (the orchestrator imports the deploy chain transitively;
    keeping the import inside the function avoids an import cycle at module load).
    """
    from backend.services import orchestrator

    # The cockpit per-customer deploy ALWAYS has a customer: derive the clean per-project layout components for
    # BOTH environments (audit fix 2026-07-11 — UAT used to fall through to the flat ``/opt/uat/<slug>`` path,
    # yielding ``uat-<customer>-uat`` instead of the per-project ``uat-<customer>-<app>`` + nested
    # ``/opt/uat/<customer>/<project>``). The ``-prod``/``-uat`` suffix (from ``_instance_slug``) selects the
    # env + strips back to the customer. PROD is unchanged; the project-level uat-deploy.py path (which passes
    # NO customer_slug) stays flat + untouched.
    is_prod = uat_slug.endswith("-prod")
    environment = "prod" if is_prod else "uat"
    customer_slug = uat_slug.removesuffix("-prod") if is_prod else uat_slug.removesuffix("-uat")
    app = uat_provisioner.derive_uat_slug(project_slug)

    def _provision() -> uat_provisioner.ProvisionResult:
        return (provision or uat_provisioner.provision_uat)(
            project_slug,
            uat_slug,
            version=version_number,
            rotate_secrets=force_fresh,
            environment=environment,
            customer_slug=customer_slug,
            app=app,
            full_project_slug=project_slug,
            admin_password=admin_password,
            customer_values=customer_values,
            settings_switched_off=settings_switched_off,  # DEV-873: what the installation must not have
            customer_name=customer_name,  # DEV-377: the installation shows whom it serves
            installation_language=installation_language,  # DEV-395: the language it starts in
            # ICCINT-151 — predpis a nastavenia sa zapíšu aj na stroj, kde inštalácia beží. Pri
            # testovacej inštalácii nikdy: tá býva vždy tu.
            deploy_host=deploy_host if is_prod else None,
            source_path=source.path if source else None,
        )

    if force_fresh and not is_prod:
        # DEV-238: built anew, the installation gets a new database password — the old volume would keep the old data
        # and the old password, and the app could not connect. So its volumes go first, and nothing is rendered when
        # that fails. (Until 27.10.2026 force_fresh rotated the secrets and kept the volume.)
        installation = orchestrator._uat_compose_path(
            uat_slug, environment="uat", customer_slug=customer_slug, full_project_slug=project_slug
        )
        removed, why = await asyncio.to_thread(uat_provisioner.compose_down_with_volumes, installation)
        if not removed:
            return RunnerResult(False, f"Inštaláciu UAT sa nepodarilo zrušiť pred novou stavbou: {why}", None)

    try:
        result = await asyncio.to_thread(_provision)
    except (FileNotFoundError, ValueError) as exc:
        return RunnerResult(False, f"provision failed: {exc}", None)

    # DEV-405 — every name of the installation must lead to the machine it runs on, in Tailscale, before it starts: a
    # missing one is created in the zone's DNS, a wrong one stops the deploy before anything is replaced. 16.11.2026
    # SKIT o.z.'s first PROD was reported „Nasadené“ while its name led to a web hosting. DEV-658: on this machine too —
    # every app is named in icc.sk, whose catch-all record leads to a web hosting.
    here_or_there = deploy_host if is_prod else None
    named, names_note = await asyncio.to_thread(
        installation_names.ensure, result.compose_path, here_or_there, f"{customer_name or customer_slug} / {app}"
    )
    if not named:
        detail = await _restore_files_after_failure(False, names_note, result, here_or_there)
        return RunnerResult(False, detail, None, list(result.warnings))

    # DEV-67: how the running installation reports its health BEFORE the new version replaces it — after the deploy
    # a check that was working and is not any more is said out loud, not hidden behind „Nasadené“.
    health_before = await orchestrator.instance_health(
        result.compose_path, project_slug, deploy_host if is_prod else None
    )
    # DEV-291 — True once a failed PROD deploy put the previous version back: the new one no longer stands there.
    returned = False
    # DEV-813 — what the render took out of the installation because the version no longer has it; the deploy removes
    # its containers and networks. Read like ``previous_files``: a render result made before the field has none.
    dropped = getattr(result, "dropped", None)
    if is_prod:
        outcome = await orchestrator._run_prod_deploy(
            project_slug,
            customer_slug,
            app,
            project_slug,
            version_number=version_number,
            deploy_host=deploy_host,
            commit=source.commit if source else None,
            dropped=dropped,
        )
        ok, detail = outcome
        if not ok and _started(outcome):
            # DEV-291 — the new version replaced the old one and failed: back to the previous version when the
            # database kept its revision; otherwise the sentence says why not and the files stay the new ones (DEV-68).
            returned, sentence = await deploy_return.return_to_previous(
                result,
                getattr(outcome, "revision_before", None),
                project_slug=project_slug,
                customer_slug=customer_slug,
                app=app,
                deploy_host=deploy_host,
            )
            detail = f"{detail} {sentence}"
        if not returned:
            detail = await _restore_files_after_failure(
                ok, detail, result, deploy_host, new_version_started=_started(outcome)
            )
        # DEV-283 — the address on the machine it was deployed to.
        url = _prod_url(customer_slug, app, prod_host=deploy_host) if result.fe_service else None
    else:
        # ⚠️ Testovacia inštalácia beží VŽDY na stroji kokpitu — ``deploy_host`` sa sem zámerne
        # neposiela. Údaj pri zákazníkovi sa volá ``prod_host`` a týka sa ostrej prevádzky; keby ho
        # prevzala aj testovacia, prvá skúška zákazníka by mu zasiahla do jeho vlastného servera
        # (ICCINT-151).
        outcome = await orchestrator._run_uat_deploy(
            project_slug,
            uat_slug,
            environment="uat",
            customer_slug=customer_slug,
            app=app,
            full_project_slug=project_slug,
            version_number=version_number,
            commit=source.commit if source else None,
            dropped=dropped,
        )
        ok, detail = outcome
        url = _url_for_instance_slug(f"{customer_slug}-{app}") if result.fe_service else None
    if ok and names_note:
        detail = f"{detail} {names_note}"
    # The provisioner's warnings travel beside the report, never inside it (DEV-129): the event keeps them in a field
    # of their own, and the deploy screen says each once.
    warnings = list(result.warnings)
    # DEV-42, DEV-658: no installation may be reachable from outside Tailscale — checked on what was written and on
    # the live server, after every deploy that brought it up here. An installation on another machine
    # (``deploy_host``) is routed by that machine; this check speaks only for this one.
    if ok and not (is_prod and deploy_host):
        _nb, host = uat_provisioner._instance_naming(environment, uat_slug, customer_slug, app)
        warnings.extend(
            deploy_notices.warnings_of(await asyncio.to_thread(private_access.check, result.compose_path, host))
        )
    if ok:
        worse = await orchestrator.health_regressions(
            result.compose_path, project_slug, health_before, deploy_host if is_prod else None
        )
        if worse:
            warnings.append(
                deploy_notices.warning(
                    "⚠️ Po nasadení aplikácia hlási problém, ktorý predtým nemala: "
                    + "; ".join(worse)
                    + ". Skontroluj to skôr, než verziu akceptuješ alebo nasadíš ďalej."
                )
            )
        # DEV-336 — and the version it says it is: Author Asistent 1.0.0 reported 0.1.0 after a „successful“ deploy.
        reported = await orchestrator.instance_version(
            result.compose_path, project_slug, deploy_host if is_prod else None
        )
        mismatch = orchestrator.version_mismatch(version_number, reported)
        if mismatch:
            warnings.append(deploy_notices.warning(mismatch))
    return RunnerResult(ok, detail, url, warnings, new_version_started=_started(outcome) and not returned)


# ---------------------------------------------------------------------------
# Acceptance (Akceptovať) — opens PROD for a (version, customer) pair
# ---------------------------------------------------------------------------


def accept(
    db: Session,
    customer_id: UUID,
    version_number: str,
    actor_id: Optional[UUID],
    *,
    detail: Optional[str] = None,
    not_ready: Optional[str] = None,
) -> DeployEvent:
    """Record a Manažér's UAT acceptance for a (customer, version) pair (§3.5).

    Recording an ``accept`` event opens the PROD deploy for that exact pair. The
    acceptance is logged (who=actor / when=created_at / version / customer) — the
    per-customer acceptance gate, never bypassed. Requires the customer to have a
    successful UAT deploy of that version first (you cannot accept what was never
    deployed to UAT).

    DEV-1130 — *not_ready*: why the version's UAT test is not all green yet (:func:`uat_checks.acceptance_refusal`,
    the route reads it); refused before anything is written — the acceptance of a project's first PROD graduates the
    version (:func:`_graduate_at_acceptance`), which no rollback takes back.

    Raises:
        ValueError: customer/version not found, no successful UAT deploy of that version exists yet, or its UAT test is
            not all green (router → 404 / 409).
    """
    customer = _get_customer(db, customer_id)
    version = _resolve_version(db, customer.project_id, version_number)

    uat_version = current_version(db, customer_id, "uat")
    has_uat_deploy = db.execute(
        select(DeployEvent.id).where(
            DeployEvent.customer_id == customer_id,
            DeployEvent.version_number == version_number,
            DeployEvent.environment == "uat",
            DeployEvent.event_type == "deploy",
            DeployEvent.status == "ok",
        )
    ).first()
    if has_uat_deploy is None:
        raise ConflictError(
            f"Verziu {version_number!r} nemožno akceptovať: u tohto zákazníka nebola úspešne nasadená na UAT "
            f"(na UAT je {uat_version or 'žiadna verzia'})."
        )
    if not_ready:
        raise ConflictError(not_ready)

    event = DeployEvent(
        customer_id=customer_id,
        project_id=customer.project_id,
        version_number=version_number,
        environment="uat",
        event_type="accept",
        status="ok",
        actor_id=actor_id,
        # DEV-91: what was tested in UAT, when the route knows it.
        detail=detail or "UAT accepted — PROD opened",
    )
    db.add(event)
    db.flush()
    # DEV-449: the acceptance that opens the project's first PROD graduates the version to 1.0.0 now — its commit
    # is published and checked before the PROD deploy builds it (the deploy waits for the CI of what it builds).
    graduated, warning = _graduate_at_acceptance(db, customer.project_id, version)
    if graduated:
        event.detail = f"{event.detail} {GRADUATED_AT_ACCEPTANCE.format(version=graduated)}"
    if warning:
        event.warnings = [warning]
    db.flush()
    return event


#: DEV-449: what the acceptance record adds when it graduated the version.
GRADUATED_AT_ACCEPTANCE = (
    "Verzia sa pre prvé PROD premenovala na v{version} — PROD sa nasadí, keď kontroly (CI) tohto premenovania prejdú."
)


def _graduate_at_acceptance(db: Session, project_id: UUID, version: Version) -> tuple[Optional[str], Optional[str]]:
    """DEV-449 — graduate the version the Manažér accepted for the project's FIRST PROD, before that PROD is built.

    20.11.2026 Orthodox Hermenia: the graduation used to run after the successful first PROD deploy — PROD had been
    built from the commit before it (it reported 1.0.0, its Aktualizácie said v0.2.0) and the graduation commit went
    to main unchecked; the app's own test named v0.2.0 and main turned red (the third time, after DEV-307 and DEV-418).
    Now the acceptance renames the version and moves its notes (:func:`_graduate_version_in_place`) and publishes the
    commit; the PROD deploy builds HEAD and waits for its CI like for any code it builds, so a red graduation stops
    PROD instead of following it. Returns ``(graduated number or None, warning or None)``: nothing for a project that
    already had PROD, a version already released, or one not below 1.0.0 (the deploy marks it released as before)."""
    from backend.services import claude_agent

    project = db.get(Project, project_id)
    if (
        project is None
        or version.status == "released"
        or not _is_pre_release(version.version_number)
        or project_had_prod_deploy(db, project_id)
    ):
        return None, None
    proj_root = claude_agent.PROJECTS_ROOT / project.slug
    _graduate_version_in_place(db, version, FIRST_PROD_VERSION, proj_root)
    return version.version_number, _publish_graduation(proj_root, version.version_number, version.graduation_commit)


# ---------------------------------------------------------------------------
# Deploy (Nasadiť) — the per-customer provision/update
# ---------------------------------------------------------------------------


async def deploy(
    db: Session,
    customer_id: UUID,
    *,
    version_number: str,
    environment: str,
    actor_id: Optional[UUID],
    force_fresh: bool = False,
    deploy_runner: Optional[DeployRunner] = None,
) -> DeployOutcome:
    """Deploy a verified ``version_number`` to a customer's ``environment`` instance (§3.4).

    Returns a :class:`DeployOutcome` — the ``(event, url, bumped_to)`` triple (unpacks exactly as before)
    plus ``warnings``:
      * ``event`` — the recorded deploy audit-log row (who/when/version/customer/status).
      * ``url`` — the deployed instance URL (None when no FE route / on failure).
      * ``bumped_to`` — the new project version_number when a first-PROD deploy
        bumped to v1.0.0 (§3.6), else None.
      * ``warnings`` — non-fatal, non-secret notes about a deploy that SUCCEEDED (provisioning warnings,
        a missing NEX Manager pairing). They belong in ``DeployResult.warnings``, which the deploy screen
        renders; a warning NEVER downgrades ``event.status``.

    Enforces, in order:
      1. The version exists for the project (verified-version boundary, CR-V2-014).
      2. **PROD gate (§3.5):** a ``prod`` deploy requires a recorded ``accept`` for
         this (customer, version) — never bypassed.
      3. **§3.6 versioning:** the project's FIRST successful PROD deploy bumps the
         project's dev version to ``v1.0.0`` (the bumped version is what is
         actually provisioned + recorded).
      4. The provision is **preserve-by-default** (``force_fresh=False`` →
         ``rotate_secrets=False`` → data + secrets + extra_hosts survive; §3.7).

    NB this method opens NO DB transaction control — it flushes the audit event;
    the router commits. The async provision/up runs OUTSIDE the DB transaction
    (it is I/O), so the event is added AFTER the runner returns to record the
    real outcome.

    Raises:
        ValueError: customer/version not found, unknown environment, or a PROD
            deploy without an acceptance (router → 404 / 409 / 422).
    """
    if environment not in ("uat", "prod"):
        raise ValueError(f"Neznáme prostredie {environment!r} — NEX Studio Visual pozná „uat“ a „prod“.")
    if force_fresh and environment == "prod":
        # DEV-238: „nanovo“ takes the installation down with its data — on PROD those are the customer's.
        raise ValueError(FRESH_PROD_REFUSAL)

    # Resolve the runner at call time (NOT a parameter default) so a caller / test
    # that monkeypatches the module-level ``_default_deploy_runner`` is respected
    # — the HTTP route never injects a runner, so the route test patches this.
    runner = deploy_runner or _default_deploy_runner

    customer = _get_customer(db, customer_id)
    project = _get_project(db, customer.project_id)
    # Validate the requested version exists for the project (verified boundary).
    version = _resolve_version(db, project.id, version_number)
    # DEV-420: the deploy builds the version's own code — the commit its check is bound to — and reads the project from
    # it, whatever the project's working folder holds now. A version without one is refused on the action itself (not
    # just the dropdown), closing the direct-POST bypass of the deployable-list filter (CR-V2-056). DEV-833: git is
    # asked off the loop — when it hangs, it waits up to 15 s and the cockpit would answer nobody meanwhile.
    from backend.core.offload import run_blocking
    from backend.services import claude_agent
    from backend.services.orchestrator import VERIFIED_BUILD_CAP, deployable_commit_off_the_loop

    commit, why = await deployable_commit_off_the_loop(db, version.id)
    if commit is None:
        sentence = NO_DEPLOYABLE_COMMIT.get(why, NO_DEPLOYABLE_COMMIT[deploy_source.NO_COMMIT])
        raise ConflictError(sentence.format(version=version_number))
    # DEV-420: an older version over a newer one's database — its migrations do not know the newer schema and the app
    # would not start. On PROD never; on UAT only built anew (its data go).
    running = current_version(db, customer.id, environment)
    if older_than_running(db, project, [version.version_number], running):
        if environment == "prod":
            raise ConflictError(OLDER_ON_PROD.format(version=version_number, running=running))
        if not force_fresh:
            raise ConflictError(OLDER_ON_UAT.format(version=version_number, running=running))
    source = await run_blocking(
        deploy_source.export, claude_agent.PROJECTS_ROOT / project.slug, commit, cap=VERIFIED_BUILD_CAP
    )
    try:
        return await _deploy_from(
            db,
            customer,
            project,
            version,
            source,
            customer_id=customer_id,
            version_number=version_number,
            environment=environment,
            actor_id=actor_id,
            force_fresh=force_fresh,
            runner=runner,
        )
    finally:
        deploy_source.remove(source)


async def _deploy_from(
    db: Session,
    customer: Customer,
    project: Project,
    version: Version,
    source: deploy_source.DeploySource,
    *,
    customer_id: UUID,
    version_number: str,
    environment: str,
    actor_id: Optional[UUID],
    force_fresh: bool,
    runner: DeployRunner,
) -> DeployOutcome:
    """:func:`deploy` past its gates, reading the project from ``source`` — the export of the deployed version's commit
    (DEV-420)."""
    # DEV-51: the same rule as the matrix, asked fresh — the action decides, the screen only shows. DEV-420: the deploy
    # builds the version's own commit, so its CI is the CI that counts.
    from backend.services import claude_agent
    from backend.services.orchestrator import _project_has_ci

    _root = claude_agent.PROJECTS_ROOT / project.slug
    ci = await ci_status.stav_commitu(_root, source.commit, cerstvy=True)
    if ci_deploy_cause(ci) == DEPLOY_CAUSE_CI_RED:
        raise ConflictError(
            f"Nasadenie zastavené: kontroly projektu na kóde, ktorý by sa nasadil, zlyhali — {ci.detail}. "
            "Verzia sa k zákazníkovi nedostane, kým chyba nie je opravená a kontroly neprejdú."
        )
    if ci_deploy_cause(ci) == DEPLOY_CAUSE_CI_RUNNING:
        raise ConflictError(
            f"Nasadenie zastavené: kontroly projektu na kóde, ktorý by sa nasadil, ešte bežia — {ci.detail}. "
            "Nasadiť sa dá, keď dobehnú."
        )
    ci_warning = (
        f"Stav kontrol projektu (CI) sa pred nasadením nepodarilo potvrdiť: {ci.detail}."
        if ci.stav == "unknown" and _project_has_ci(_root)
        else None
    )

    # PROD gate (§3.5) — never bypassed.
    if environment == "prod" and not is_accepted(db, customer_id, version_number):
        raise ConflictError(
            f"Nasadenie na PROD zastavené: verzia {version_number!r} nemá u tohto zákazníka akceptovaný UAT — "
            "najprv akceptuj UAT (akceptácia sa nikdy neobchádza)."
        )

    # §3.6 versioning: the project's first PROD deploy bumps to v1.0.0. The bumped
    # version is what is provisioned + recorded so the audit row reflects PROD reality.
    #
    # ⚠️ Povýšenie platí LEN pre projekt, ktorý ešte na 1.0.0 nie je. Pravidlo si svoj vlastný
    # predpoklad — „do ostrej prevádzky sa ide z vývojového 0.x" — dovtedy neoverovalo, takže by
    # projekt na 1.2.2 označilo ako v1.0.0. Zmerané 24.09.2026 pred prvým ostrým nasadením
    # MÁGERSTAV Managera: zákazníkovi by sa postavil kód 1.2.2 a aplikácia by sa hlásila ako 1.0.0.
    # Do kokpitu sa NEX Manager dostal až po tom, čo už ostro bežal (nasadzoval sa rukami), takže
    # kokpit o jeho ostrej histórii nevie a za prvé nasadenie považuje to svoje. Rovnako to čaká
    # každý ďalší projekt, ktorý preberáme spätne (ICCINT-151).
    deployed_version = version_number
    bumped_to: Optional[str] = None
    first_prod = environment == "prod" and not project_had_prod_deploy(db, project.id)
    # Cieľ povýšenia: 1.0.0 pre projekt, ktorý pod ním ešte je, inak jeho VLASTNÉ číslo. Označiť
    # verziu za vydanú treba v oboch prípadoch — prečíslovať len v tom prvom.
    graduation_target = FIRST_PROD_VERSION if _is_pre_release(version_number) else version_number
    if first_prod:
        deployed_version = graduation_target
        bumped_to = graduation_target

    # Per-customer UAT/PROD instance slug: customer subdomain (preferred) or slug,
    # namespaced by environment so a customer's UAT and PROD never collide.
    instance_slug = _instance_slug(customer, environment)

    # Self-sufficiency gate (audit P0, 2026-07-12): if the app seeds its admin login from ADMIN_INITIAL_PASSWORD
    # and the customer has NO secret set, the provisioner would render a RANDOM synthetic admin password nobody
    # can discover (§4 forbids surfacing it) → the manager is locked out of the instance they just deployed.
    # Block the deploy UP-FRONT (before any teardown) with a clear, actionable message, rather than shipping a
    # lockout. Reads the SAME ``<project>/.env.example`` the provisioner renders from.
    if customer.credential_id is None:
        from backend.services import env_contract

        _env_example = source.path / ".env.example"
        try:
            _declares_admin = uat_provisioner.ADMIN_LOGIN_ENV_KEY in uat_provisioner._parse_env_file(_env_example)
        except OSError:
            _declares_admin = False
        if _declares_admin:
            raise ValueError(
                "Nasadenie sa nedá spustiť: táto aplikácia potrebuje inicializačné heslo administrátora, ale "
                "zákazník ho nemá nastavené. Nastav ho v Zákazníci → Upraviť zákazníka → "
                f"„{env_contract.ADMIN_PASSWORD_LABEL}“ a skús to znova."
            )

    # Launch-contract gate (v4.0.58, sibling of the admin-password gate above). A ``token`` app is opened by a
    # one-click launch ticket, not a password — so if it does not declare the launch vars under the names the
    # provisioner keys off, NEX Studio cannot wire it and the deployed instance has NO way in. That used to
    # deploy "successfully" and only fail hours later, at the click (incident 2026-07-26, nex-websites). Block
    # BEFORE any teardown and name exactly what is missing, so the fix is obvious without reading our source.
    if project.auth_mode == "token":
        _missing = missing_launch_env_keys(source.path)
        if _missing:
            raise ValueError(
                "Nasadenie sa nedá spustiť: táto aplikácia sa otvára jedným kliknutím (bez hesla), ale "
                "nedeklaruje nastavenia, cez ktoré sa to zapája. Doplň do jej `.env.example` tieto názvy: "
                + ", ".join(_missing)
                + ". Bez nich by sa aplikácia nasadila, ale nedala by sa otvoriť."
            )

    # DEV-72 — what the app's ``.env.example`` asks of the customer (``@customer`` / ``@customer-secret``) and what
    # the manager entered. Checked here, BEFORE any teardown, like the two gates above: a missing required setting,
    # or an admin password the deploy would fill with a random value nobody knows, stops it with what to do.
    from backend.services import customer as customer_service
    from backend.services import env_contract

    _project_path = source.path
    contract = env_contract.for_project(_project_path)
    # DEV-873 — the values of the environment deployed: PROD's own where the Manažér gave it one.
    here = customer_service.environment_values(db, contract, customer, environment)
    customer_values = here.values
    blockers = env_contract.deploy_blockers(
        contract,
        template_keys=list(uat_provisioner._parse_env_file(_project_path / ".env.example")),
        values=customer_values,
        switched_off=here.switched_off,
        written=contract.uat_written(environment),  # DEV-1073 — in UAT the test bank, whatever the customer entered
    )
    # DEV-585 — a required link to another app of the customer that does not run for them in this environment: its
    # address and key would stay empty. The matrix and Sprievodca say it before the click, from the same reading.
    from backend.services import deploy_readiness

    missing_apps = deploy_readiness.missing_apps(db, contract, customer, environment)
    if missing_apps:
        blockers.extend(
            deploy_readiness.sentences(
                deploy_readiness.Readiness(apps=missing_apps),
                app=project.name,
                customer=customer.name,
                environment=environment,
            )
        )
    if blockers:
        raise ValueError("Nasadenie sa nedá spustiť: " + " ".join(blockers))

    # The deployed app's initial admin login (username ``admin``) = the customer's OWN secret (set in Zákazníci),
    # so the manager KNOWS it — otherwise the app seeds ``admin`` with a random synthetic nobody can discover and
    # the manager is locked out of their own instance (self-sufficiency kernel, 2026-07-11). Read via the
    # ri-gated credentials store by the customer's ``credential_id`` (None when no secret was set → the app's own
    # default applies). Held in-process, passed to the provisioner, NEVER logged/returned (§4).
    admin_password: Optional[str] = None
    if customer.credential_id is not None:
        from backend.services import credentials as credentials_service

        try:
            admin_password = credentials_service.read_content(db, customer.credential_id).content
        except (ValueError, OSError):
            admin_password = None

    # ICCINT-151 — na ktorom stroji má ostrá prevádzka tohto zákazníka bežať. Prázdne = na tomto.
    # Číta sa TU, lebo tu je zákazník; vykonávateľ dostane hotový údaj a nemusí sa pýtať databázy.
    # Pri testovacej inštalácii je to vždy ``None``: tá beží na stroji kokpitu.
    deploy_host = (customer.prod_host or None) if environment == "prod" else None

    # ICCINT-153 — odtiaľto vie obrazovka, že nasadenie BEŽÍ a v ktorom kroku je. Je to JEDNO miesto
    # so zárukou: vykonávateľov je viac a každý má viac koncov, takže záznam by niekde zostal visieť —
    # a visiaci záznam navždy tvrdí, že sa pracuje, čím zablokuje ďalšie nasadenie.
    instalacia = uat_provisioner.instance_dir_for(
        environment=environment,
        customer_slug=_customer_dir_slug(customer),
        full_project_slug=project.slug,
    )
    # DEV-579 — an update of NEX Studio Visual is about to restart this backend: a deploy started now would be cut in
    # half. The update waits for the deploys that already run; a new one waits for the update (DEV-1333: its pause).
    if cockpit_update.announced(db):
        raise ValueError(cockpit_update.UPDATING)
    if deploy_progress.bezi(instalacia):
        raise ValueError(
            "Pre túto inštaláciu už jedno nasadenie beží. Počkaj, kým skončí — druhé spustenie by "
            "siahalo na tie isté súbory a na tie isté kontajnery."
        )
    # DEV-305 — room on the disk of the machine that builds, before anything is written or built there.
    room = await asyncio.to_thread(
        machine_disk.room_refusal,
        deploy_host,
        installation=instalacia / "docker-compose.yml",
        built_here=uat_provisioner.instance_dir_for(
            environment="uat", customer_slug=_customer_dir_slug(customer), full_project_slug=project.slug
        )
        / "docker-compose.yml",
    )
    if room:
        raise ValueError(room)
    # DEV-1113 — the deploy would restart the UAT installation a run of Tester tries, or one the tried app depends on
    # there (``skusac.runner.depends_on``): it waits, nothing is cut off. Every runner passes here; asked right before
    # the start below, with no wait between, so the queue cannot let a run in meanwhile (it reads the same record).
    if environment == "uat":
        from backend.services.skusac import runner as skusac_runner

        viewer = db.get(User, actor_id) if actor_id is not None else None
        busy = skusac_runner.deploy_would_interrupt(db, customer, project, viewer)
        if busy is not None:
            raise ConflictError(busy)
    deploy_progress.zacni(instalacia)
    try:
        outcome = await runner(
            project_slug=project.slug,
            uat_slug=instance_slug,
            version_number=deployed_version,
            force_fresh=force_fresh,
            admin_password=admin_password,
            deploy_host=deploy_host,
            customer_name=customer.name,  # DEV-377
            source=source,  # DEV-420: the project as the version has it — its files and the commit its images come from
            # Only when the app declares customer settings: every runner written before DEV-72 (and its fakes) keeps
            # the interface it has, and an app without markers never needed the values.
            **({"customer_values": customer_values} if contract.customer_keys else {}),
            # DEV-873 — only when a setting is switched off here (an empty PROD value): the installation drops it.
            **({"settings_switched_off": here.switched_off} if here.switched_off else {}),
            # DEV-395: only an app that speaks more than Slovak is told the language its installation starts in.
            **(
                {"installation_language": app_languages.installation_language(project.languages, customer.language)}
                if app_languages.is_multilingual(project.languages)
                else {}
            ),
        )
    finally:
        # DEV-644 — the whole run with the time of each step, for the record below.
        run = deploy_progress.skonci(instalacia)
    ok, detail, url = outcome
    # The provisioner's non-fatal notes, if this runner carries any: the default runner returns a
    # :class:`RunnerResult`, an injected/faked runner a plain 3-tuple (→ no warnings). Read via ``getattr``
    # so the seam stays the 3-tuple every existing fake already returns.
    warnings: list[str] = list(getattr(outcome, "warnings", None) or [])
    # DEV-306 — the name each service calls its backend by leads to this installation's backend only. DEV-305 — a full
    # disk that failed a deploy is said in a sentence. (Cleaning up after a deploy is the orchestrator's: DEV-124,
    # ICCINT-154 / DEV-166.)
    if ok:
        warnings.extend(
            deploy_notices.warnings_of(
                await asyncio.to_thread(backend_reach.check, instalacia / "docker-compose.yml", deploy_host)
            )
        )
        # DEV-410 — an app that reads its customer's NEX Knowledge: one read from its backend says whether it does.
        reads, unread = await asyncio.to_thread(knowledge_link.check, instalacia / "docker-compose.yml", deploy_host)
        if reads:
            detail = f"{detail} {reads}" if detail else reads
        warnings.extend(deploy_notices.warnings_of(w for w in unread if w not in warnings))
        # DEV-409 — the narrow public entry the app declares, checked from outside (a service on the internet).
        if contract.public_ingress and public_ingress.set_up(warnings):
            name = public_ingress.host(
                environment, _customer_dir_slug(customer), uat_provisioner.derive_uat_slug(project.slug)
            )
            prefix = next(iter(contract.public_ingress.values()))
            opened, closed = await asyncio.to_thread(public_ingress.check_outside, f"https://{name}", prefix)
            if opened:
                detail = f"{detail} {opened}" if detail else opened
            warnings.extend(deploy_notices.warnings_of(closed))
    else:
        detail = machine_disk.said_plainly(detail, deploy_host)
    # DEV-68: the same seam carries whether the new version was started — a failed deploy that started it is
    # recorded as UNVERIFIED, so the matrix shows the version that runs, next to the failure.
    started = bool(getattr(outcome, "new_version_started", False))
    if ci_warning:
        warnings.append(deploy_notices.warning(ci_warning))

    # DEV-1017 — the test mailbox of UAT runs for every app deployed there: an app pointed at it sends its e-mail there,
    # never to a real person. Reported, never fatal — the app IS deployed and running.
    if ok and environment == "uat":
        _ready, mailbox_problem = await asyncio.to_thread(uat_mailbox.ensure)
        if mailbox_problem and mailbox_problem not in warnings:
            warnings.append(deploy_notices.warning(mailbox_problem))
        # DEV-1128 — and the mail server of UAT, which an app pointed at it (``@uat-mail``) downloads its mailbox from.
        _ready, mail_server_problem = await asyncio.to_thread(uat_mail_server.ensure)
        if mail_server_problem and mail_server_problem not in warnings:
            warnings.append(deploy_notices.warning(mail_server_problem))

    # v4.0.58 — prove the UAT instance is actually OPENABLE, i.e. that a launch ticket can be minted for it.
    # Runs only where the cockpit's "Spustiť" applies (UAT + token), and only on an otherwise-successful
    # deploy — a failed deploy already reads red for its own reason.
    #
    # This used to force ``ok = False``, which was wrong twice over (Director decision 2026-07-28). The
    # deploy DID succeed: the app is built, up, serving. What is missing is the launch wiring — the signing
    # key of a paired NEX Manager, which NEX Studio never creates and which is simply absent for a customer
    # whose first deploy this is. Recording that as a failed deploy also barred ``accept()`` (it requires a
    # successful UAT deploy), so PROD became unreachable for that customer with no way out of the cockpit —
    # a dead end manufactured by the report, not by the app. So: SUCCESS, carrying a warning that names the
    # missing pairing and the remedy. Same string the provisioner emits for the same gap, so if it already
    # reported it (real deploy) this collapses into one line instead of saying it twice.
    if ok and environment == "uat" and project.auth_mode == "token":
        if not uat_launch_wired(customer, project):
            warning = uat_provisioner.launch_pairing_warning(_customer_dir_slug(customer))
            if warning not in warnings:
                warnings.append(deploy_notices.warning(warning))
        else:
            # ICCINT-69: signing a ticket only proves we HAVE a key. This opens the door with it and follows
            # through to the session — the step where a contract mismatch with the neighbour actually shows.
            # Reported, never fatal: the app IS deployed and running; what is broken is the way in. A hard
            # failure here once turned a customer's PROD into a dead end (see the note above), and a manager
            # who cannot deploy is worse off than one who deploys and is told exactly which link is broken.
            door_warning = _uat_door_warning(db, customer, project, actor_id)
            if door_warning and door_warning not in warnings:
                warnings.append(deploy_notices.warning(door_warning))

    # DEV-69: a NEX Manager and the modules it opens must agree on the ticket. After a deploy of either, both sides
    # are compared — never showing a key — and every module the Manager could not open is named. The list of modules
    # comes from this cockpit's records; the files are read where the installations run, off the main loop.
    if ok and (project.auth_mode == "token" or project.slug == launch_pairing.MANAGER_PROJECT):
        modules = (
            [project.slug] if project.auth_mode == "token" else _token_modules_of(db, _customer_dir_slug(customer))
        )
        pairing_warning = await asyncio.to_thread(
            _launch_pairing_warning,
            _customer_dir_slug(customer),
            environment,
            (customer.prod_host or None) if environment == "prod" else None,
            modules,
        )
        if pairing_warning and pairing_warning not in warnings:
            warnings.append(deploy_notices.warning(pairing_warning))

    # Graduation (§3.6): on a SUCCESSFUL first PROD deploy, promote the BUILT version to v1.0.0 IN
    # PLACE + mark it released — never spin up a new empty v1.0.0 shell beside it (which would strand
    # its epics/backlog/tokens/pipeline history + break the metrics page). ``version`` is the row
    # resolved above; renaming it keeps all its children under the same id. Gated on ``ok`` so a failed
    # deploy never graduates and the version stays resolvable under its old number for a retry.
    if first_prod and ok:
        from backend.services import claude_agent

        proj_root = claude_agent.PROJECTS_ROOT / project.slug
        graduation_late = await _graduate_off_the_loop(db, version, graduation_target, proj_root)
        if graduation_late:
            warnings.append(deploy_notices.warning(graduation_late))
        # DEV-147: the graduation commits the moved release notes; publish them off the main loop (a push waits on
        # the network), and a push that did not go through is said, never silent. DEV-836: not while the move may
        # still be running in its thread — the sentence above says so.
        from backend.core.offload import BlockingWorkTimedOut, run_blocking
        from backend.services.orchestrator import GIT_PUSH_CAP

        graduation_warning = None
        if not graduation_late:
            try:
                graduation_warning = await run_blocking(
                    _publish_graduation, proj_root, version.version_number, version.graduation_commit, cap=GIT_PUSH_CAP
                )
            except BlockingWorkTimedOut:
                graduation_warning = GRADUATION_NOT_PUSHED.format(
                    version=version.version_number, why=f"odoslanie neskončilo do {GIT_PUSH_CAP} s"
                )
        if graduation_warning:
            warnings.append(deploy_notices.warning(graduation_warning))

    event = DeployEvent(
        customer_id=customer_id,
        project_id=project.id,
        version_number=deployed_version,
        environment=environment,
        event_type="deploy",
        status=DEPLOY_STATUS_OK if ok else (DEPLOY_STATUS_UNVERIFIED if started else DEPLOY_STATUS_FAILED),
        actor_id=actor_id,
        detail=detail,
        machine=deploy_host or "",  # DEV-404 — where it went; a UAT always runs on this machine
        **_run_record(run),  # DEV-644 — when it started and ended and how long each step took
    )
    db.add(event)
    db.flush()

    # DEV-121, DEV-455: the tickets this version solves are done once it runs on PROD. Plane is asked off the event
    # loop, after the deploy itself is decided; a ticket that did not follow is a warning, never a failed deploy.
    if ok and environment == "prod":
        warnings.extend(
            await _close_version_tickets(
                db, version, deployed_version, customer, repo=_root, commit=source.commit, event=event
            )
        )
    # DEV-122: a fast fix started from a ticket tells it where it runs — UAT a comment, PROD Done. DEV-1344: at PROD a
    # ticket Plane did not move is finished by NEX Studio Visual by itself, like the version's tickets.
    if ok and version.plane_issue_id:
        warning = await _follow_fix_ticket(version, deployed_version, customer, environment)
        if warning and environment == "prod":
            from backend.services import prod_plane

            fix = version.plane_identifier or version.plane_issue_id
            warnings.append(prod_plane.keep(event, prod_plane.Left(fix=fix, why=warning)))
        elif warning:
            warnings.append(deploy_notices.warning(warning))
    # DEV-129: the record keeps every warning — the tickets' too, which answer only after the event exists. DEV-992:
    # what needs the Manažér and what is only information are kept apart; the deploy screen draws them so.
    event.warnings, event.information = deploy_notices.apart(warnings)

    # A failed deploy did not graduate the project — drop the bump signal.
    if not ok:
        bumped_to = None

    return DeployOutcome(event, (url if ok else None), bumped_to, warnings)


def _run_record(run: Optional[deploy_progress.Priebeh]) -> dict[str, Any]:
    """DEV-644 — the columns of a deploy's record that say how long it and each of its steps took."""
    if run is None:
        return {}
    return {
        "started_at": datetime.fromtimestamp(run.zacate, tz=timezone.utc),
        "finished_at": datetime.fromtimestamp(run.skoncene or run.zacate, tz=timezone.utc),
        "steps": run.zaznam(),
        "images": run.obrazov,
    }


def deploy_seconds(event: Optional[DeployEvent]) -> Optional[int]:
    """DEV-644 — how long a recorded deploy took; ``None`` for a record from before the times were kept."""
    if event is None or event.started_at is None or event.finished_at is None:
        return None
    return max(0, int((event.finished_at - event.started_at).total_seconds()))


async def _close_version_tickets(
    db: Session,
    version,
    deployed_version: str,
    customer: Customer,
    *,
    repo: Optional[Path] = None,
    commit: Optional[str] = None,
    event: Optional[DeployEvent] = None,
) -> list[deploy_notices.Notice]:
    """Done for the tickets the version solves (DEV-455) and for those of the project's older versions its ``commit``
    in ``repo`` contains (DEV-621: 1.11.0 and 1.12.0 never go to PROD on their own once 2.0.0 does) — each once: a
    second PROD deploy closes nothing again — and (DEV-935) the labels of the versions no open ticket is left in.

    DEV-1344 — the deploy tries for ``settings.prod_plane_inline_seconds`` and stops at Plane's first 429; what Plane
    did not take is kept on the deploy's ``event`` and NEX Studio Visual finishes it by itself
    (:mod:`backend.services.prod_plane`) — the notice is information, nothing for the Manažér to do."""
    import time

    from backend.config.settings import settings
    from backend.core.offload import BlockingWorkTimedOut, run_blocking
    from backend.services import plane_tickets, prod_plane, version_labels, version_tickets
    from backend.services.orchestrator import deployable_commit

    tickets = version_tickets.deployed_tickets(db, version.id)
    older = version_tickets.older_open(db, version, deployable_commit) if repo and commit else []
    if not tickets and not older:
        return []
    until = time.monotonic() + settings.prod_plane_inline_seconds
    # A round stops starting requests at ``until``; the cap is for a request Plane does not answer at all.
    cap = settings.prod_plane_inline_seconds + 60
    try:
        closing = await run_blocking(
            version_tickets.close_deployed,
            plane_tickets.gateway,
            tickets,
            version=f"v{deployed_version}",
            customer=customer.name,
            older=older,
            repo=repo,
            commit=commit,
            until=until,
            cap=cap,
        )
    except BlockingWorkTimedOut:
        # What the round took is not known here; the follow reads the links again and asks Plane before it moves one.
        said = prod_plane.NO_ANSWER_SAID.format(version=deployed_version)
        return [prod_plane.keep(event, prod_plane.Left(why="Plane neodpovedal včas."), said=said)]
    version_tickets.mark_closed(db, closing.closed)
    project = db.get(Project, version.project_id)
    finished = prod_plane.labels_done(db, project, closing.closed)
    tidying = version_labels.Tidying(left=list(finished))
    if finished and not closing.busy:
        try:
            tidying = await run_blocking(version_labels.tidy, plane_tickets.gateway, finished, until=until, cap=cap)
        except BlockingWorkTimedOut:
            tidying = version_labels.Tidying(left=list(finished), why="Plane neodpovedal včas.")
    left = prod_plane.Left(
        tickets=tuple(ticket.identifier for ticket in closing.left),
        labels=tuple(tidying.left),
        why=closing.why or tidying.why,
        busy=closing.busy or tidying.busy,
    )
    return [prod_plane.keep(event, left)] if left else []


async def _follow_fix_ticket(version, deployed_version: str, customer: Customer, environment: str) -> Optional[str]:
    """The ticket of a fast fix follows its deploy (DEV-122); the sentence when Plane did not follow."""
    from backend.core.local_time import local_time
    from backend.core.offload import BlockingWorkTimedOut, run_blocking
    from backend.services import plane_tickets

    ticket = plane_tickets.LinkedTicket(
        version.plane_issue_id, version.plane_identifier or version.plane_issue_id, version.plane_url or ""
    )
    try:
        return await run_blocking(
            plane_tickets.follow_fix,
            plane_tickets.gateway,
            ticket,
            environment,
            version=f"v{deployed_version}",
            customer=customer.name,
            date=local_time(datetime.now(timezone.utc)).strftime("%d.%m.%Y"),
            cap=120,
        )
    except BlockingWorkTimedOut:
        return plane_tickets.fix_failed(ticket, environment, "Plane do 2 minút neodpovedal.")


def _customer_dir_slug(customer: Customer) -> str:
    """The canonical per-customer slug: ``(subdomain or slug)`` lowercased. The UAT/PROD instance
    directory, Traefik host, and instance slug are ALL keyed on this — so anything locating a customer's
    deployed instance on disk (e.g. its ``.env``) MUST derive the path from THIS, never the raw
    ``customer.slug`` (which may be mixed-case, e.g. ``ANDROS`` → dir ``andros``)."""
    return (customer.subdomain or customer.slug).strip().lower()


def _instance_slug(customer: Customer, environment: str) -> str:
    """The per-customer instance slug carrying the ENV: ``<subdomain-or-slug>-<env>`` (``andros-uat`` /
    ``andros-prod``). The runner detects PROD via the ``-prod`` suffix and strips it back to the customer; the
    real instance DIR + name are the clean per-project ``[uat-]<customer>-<app>`` derived downstream (audit fix
    2026-07-11 — UAT no longer lands on the flat ``<customer>-uat``). Validated at provision time."""
    return f"{_customer_dir_slug(customer)}-{environment}"


def _url_for_instance_slug(instance_slug: str) -> str:
    """The URL of a provisioned UAT instance slug (single source of truth).

    ``https://uat-<instance_slug>.<this machine's zone>`` — used by BOTH the deploy
    runner (post-provision URL) and the matrix (the UAT tab's link), so they can
    never drift (§3.4/§3.5).
    """
    return f"https://uat-{instance_slug}.{uat_provisioner.this_zone()}"


def instance_url_on(customer: Customer, environment: str, project: Project, machine: Optional[str]) -> str:
    """DEV-404 — the address of the installation on the machine it was deployed to (``machine`` as a deploy records it:
    ``""`` this machine); ``None`` — not recorded — gives the address on the customer's machine of today."""
    if environment != "prod" or machine is None:
        return _instance_url(customer, environment, project)
    base, app = _customer_dir_slug(customer), uat_provisioner.derive_uat_slug(project.slug)
    return _prod_url(base, app, prod_host=machine or None)


def manager_urls(db: Session, environment: str) -> dict[str, str]:
    """The address of every customer's NEX Manager deployed in *environment*, by the customer's folder name (the
    customer is one across projects — :func:`_customer_dir_slug`). DEV-391 opens a PROD token app from it; DEV-728
    offers the UAT one beside a token app's walkthrough, to open the app as another person."""
    manager = db.execute(select(Project).where(Project.slug == launch_pairing.MANAGER_PROJECT)).scalar_one_or_none()
    if manager is None:
        return {}
    found = {}
    for customer in db.execute(select(Customer).where(Customer.project_id == manager.id)).scalars():
        if current_version(db, customer.id, environment):
            found[_customer_dir_slug(customer)] = _instance_url(customer, environment, manager)
    return found


def _instance_url(customer: Customer, environment: str, project: Project) -> str:
    """The URL of a customer's per-environment instance (design §3.5 link) — UAT
    ``uat-<customer>-<app>.icc.sk`` / PROD the clean ``<customer>-<app>.icc.sk`` (via :func:`_prod_url`,
    NOT the ``uat-`` prefixed builder — a Theme-4 slip previously pointed the PROD matrix link at a
    non-existent ``uat-<customer>-prod`` host)."""
    base = _customer_dir_slug(customer)
    app = uat_provisioner.derive_uat_slug(project.slug)
    if environment == "prod":
        # DEV-275: PROD on another machine is named in that machine's zone.
        return _prod_url(base, app, prod_host=customer.prod_host)
    return _url_for_instance_slug(f"{base}-{app}")


def _frontend_urls(main_url: str, project: Project) -> list[dict[str, str]]:
    """DEV-164: ``[{label, url}]`` for every frontend of a Web project's installation — the address suffix goes after
    the installation's name (``https://uat-k-app-admin.icc.sk`` beside ``https://uat-k-app.icc.sk``). Empty for a
    project with one frontend: its one link is ``main_url``."""
    surfaces = project_surfaces.surfaces_of(project)
    if len(surfaces) < 2:
        return []
    return [{"label": s.label, "url": _frontend_url(main_url, s.address_suffix)} for s in surfaces]


def _frontend_url(main_url: str, address_suffix: str) -> str:
    scheme, rest = main_url.split("://", 1)
    name, zone = rest.split(".", 1)
    return f"{scheme}://{name}{address_suffix}.{zone}"


def uat_addresses(customer: Customer, project: Project) -> dict[str, str]:
    """DEV-340 — where a customer's UAT installation of *project* is reached: ``""`` the main address (the link of the
    deploy matrix), then every frontend by its surface name."""
    main_url = _instance_url(customer, "uat", project)
    found = {"": main_url}
    for surface in project_surfaces.surfaces_of(project):
        found[surface.name] = _frontend_url(main_url, surface.address_suffix)
    return found


def installation_addresses(db: Session, project: Project) -> list[str]:
    """DEV-171 — where each customer's UAT and PROD installation of *project* is reached, every frontend by its own
    address: the links of the deploy matrix (:func:`_instance_url`, :func:`_frontend_urls`), deployed or not yet. An
    installation publishes no ports — Poradca, given only the ports, told a person a wrong address."""
    from backend.services import customer as customer_service

    surfaces = project_surfaces.surfaces_of(project)
    lines = []
    for customer in customer_service.list_customers(db, project.id):
        for environment in ("uat", "prod"):
            main_url = _instance_url(customer, environment, project)
            links = _frontend_urls(main_url, project) or [{"label": surfaces[0].label, "url": main_url}]
            addresses = ", ".join(f"{link['label']} {link['url']}" for link in links)
            lines.append(f"{environment.upper()} {customer.name}: {addresses}")
    return lines


def _prod_url(customer_slug: str, app: str, *, prod_host: Optional[str]) -> str:
    """The URL of a PROD instance — the clean ``https://<customer>-<app>.<zone>`` host (§2).

    ``customer_slug`` = ``(subdomain or slug).lower()`` (the base :func:`_instance_slug` uses); ``app``
    = the project slug with a leading ``nex-`` stripped (``uat_provisioner.derive_uat_slug``). The
    PROD ``(customer_slug, app, full_project_slug)`` triple is derived at the deploy-runner seam (from
    ``uat_slug``/``project_slug``) rather than passed as objects — the runner's public interface stays
    ``(project_slug, uat_slug, version_number, force_fresh)`` so an injected/faked runner is untouched.
    ``prod_host`` is the machine PROD runs on (DEV-275) — its zone, the name the installation gets there. It has no
    default on purpose (DEV-283): with one, the address after a deploy to MAGER silently got ANDROS's zone.
    """
    return f"https://{customer_slug}-{app}.{uat_provisioner.routing_for(prod_host).zone}"


#: DEV-418: a version's release note — the main one, or its translation into one of the app's languages.
RELEASE_NOTE_NAME = re.compile(r"RELEASE_NOTES(\.[a-z]{2,3}(-[A-Z]{2})?)?\.md")


def note_headed_by(text: str, old_number: str, target: str) -> str:
    """DEV-307 — *text* (a version's release note) with the first heading that names *old_number* naming *target*;
    the body, and any other mention of the old number, as it is."""
    from backend.services.release_note_writer import _bare

    heading = re.compile(r"^(#{1,6}[ \t]+)v?" + re.escape(_bare(old_number)) + r"(?![\w.])", re.MULTILINE)
    return heading.sub(lambda found: f"{found.group(1)}v{_bare(target)}", text, count=1)


def _move_version_dir(proj_root: Path, old_number: str, target: str, day: date) -> None:
    """Part 1 (per-app-changelog-standard.md §4): when graduation renames the built version, MOVE its folder
    ``docs/specs/versions/v<old>`` into the target version's folder + commit, so the served version number matches
    the note dir (the endpoint globs ``v*/RELEASE_NOTES.md`` and matches by ``version_number``). Without this
    the graduated version would show no note. BEST-EFFORT, NEVER raises (a moved note is not a release gate).

    DEV-307: the note's heading names the new number and ``release-dates.json`` carries the *day* under it, in the
    same commit — 04.11.2026 NEX Knowledge's moved note still said „## v0.2.1“ and had no day, and the app's own guard
    turned its main branch red.

    DEV-418: the note in every language the app speaks moves with it, headed the same — ``RELEASE_NOTES.md`` and each
    ``RELEASE_NOTES.<language>.md`` (nex-app-kit 0.16.0 says Aktualizácie in the person's language from them); until
    17.11.2026 only the main one moved and the translations stayed behind under the old number.

    DEV-1336: what declares the version — its notes and its UAT guide (:func:`_moves_to_the_new_number`) — MOVES; every
    other file of the folder and its subfolders is COPIED (:func:`_version_dir_moves`), one commit. An app reads the
    declarations across all its versions and must find each once — Aktualizácie would show the version twice, and
    NEX DualBook's and NEX Inbox's guard of replaced cards (``Nahrádza: <card> (<version>)``) finds a guide under two
    numbers replacing a card twice —, while its code reads the other documents and data by the number the version was
    built under (DualBook's ``v0.9.3/skuska/sprievodca_dph.py``) and its checks of the newest version read them under
    the new one (``CHANGES.md``, the test set ``skuska/``). 01.01.2027 NEX DualBook went red three times on this: the
    notes alone moved, 6.15.0 moved the whole folder, 6.15.1 copied the guide too. A folder under the new number that
    exists already keeps what it has and gets what it lacks, the old folder gets back what 6.15.0's move took, and a
    declaration the old folder still holds as an exact copy of the new one's is removed there — so
    :func:`complete_graduations` finishes every kind of graduation before."""
    from backend.services import release_note_writer
    from backend.services.orchestrator import _git_ok

    moves = _version_dir_moves(proj_root, old_number, target)
    if not moves:
        return
    paths: list[str] = []
    try:
        for source, destination, tracked, action in moves:
            if action != COPY and tracked:  # git hears of a removal only of what it knew — else ``git add`` fails
                paths.append(source.relative_to(proj_root).as_posix())
            if action == DROP:
                source.unlink()
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if action == MOVE:
                source.replace(destination)
                if RELEASE_NOTE_NAME.fullmatch(destination.name):
                    text = note_headed_by(destination.read_text(encoding="utf-8"), old_number, target)
                    destination.write_text(text, encoding="utf-8")
            else:
                shutil.copy2(source, destination)
            paths.append(destination.relative_to(proj_root).as_posix())
    except OSError:
        pass  # what moved is committed below, so the repository says what the disk holds
    if not paths:
        return
    _remove_empty_dirs(release_note_writer.version_notes_dir(proj_root, old_number))
    dates = release_note_writer.move_release_date(proj_root, old_number, target, day)
    if dates is not None:
        paths.append(dates.relative_to(proj_root).as_posix())
    if not _git_ok(proj_root, ["add", "-A", "--", *paths]):
        return
    _git_ok(
        proj_root,
        [
            "commit",
            "-m",
            GRADUATION_SUBJECT.format(old=old_number.lstrip("v"), new=target.lstrip("v")),
            "--",
            *paths,
        ],
    )


#: DEV-1336 — the subject of the graduation commit, and the one 6.15.0 gave the commit that MOVED the whole folder —
#: what that commit removed from the old folder goes back (:func:`_version_dir_moves`).
GRADUATION_SUBJECT = (
    "docs(release-notes): graduate v{old} to v{new} - notes and UAT guide move, the rest stays under both"
)
WHOLE_FOLDER_MOVED_SUBJECT = "docs(release-notes): graduate the version folder v{old} to v{new}"


#: DEV-1336 — what graduation does with one file (:func:`_version_dir_moves`).
MOVE, COPY, DROP = "move", "copy", "drop"


def _moves_to_the_new_number(old_dir: Path, old_file: Path) -> bool:
    """DEV-1336 — a file that declares the version, which an app must find once: its notes and its UAT guide."""
    from backend.services import uat_guide

    return old_file.parent == old_dir and (
        bool(RELEASE_NOTE_NAME.fullmatch(old_file.name)) or old_file.name == uat_guide.FILE_NAME
    )


def _version_dir_moves(proj_root: Path, old_number: str, target: str) -> list[tuple[Path, Path, bool, str]]:
    """DEV-1336 — what graduation does with the version's folder under *old_number* and the one under *target*, as
    ``(source, destination, tracked, action)``: each file of the old folder and its subfolders the new one lacks goes
    there — a declaration (:func:`_moves_to_the_new_number`) MOVES, the rest is COPIED —; a declaration the new folder
    has already, byte for byte, is DROPPED from the old one (a copy an earlier graduation left); and each file the
    6.15.0 graduation moved out of the old folder (:data:`WHOLE_FOLDER_MOVED_SUBJECT`), a declaration excepted, is
    copied back from the new one. *tracked*: git knows the source. A file git ignores is not the version's and stays;
    a destination is never overwritten, nor a declaration that differs from the new one's removed. Empty when there is
    nothing to do, or the two folders are one. Without git, every file of the old folder on disk."""
    from backend.services import release_note_writer

    old_dir = release_note_writer.version_notes_dir(proj_root, old_number)
    new_dir = release_note_writer.version_notes_dir(proj_root, target)
    if new_dir == old_dir:
        return []
    steps: list[tuple[Path, Path, bool, str]] = []
    if old_dir.is_dir():
        # ``-t`` tags each path: ``?`` untracked, anything else known to git.
        listed = _git_entries(
            proj_root,
            ["ls-files", "-z", "-t", "--cached", "--others", "--exclude-standard", "--", _in_repo(proj_root, old_dir)],
        )
        if listed is None:
            found = {path: False for path in sorted(old_dir.rglob("*"))}
        else:
            found = {proj_root / entry[2:]: entry[0] != "?" for entry in listed}
        for old_file, tracked in sorted(found.items()):
            if not old_file.is_file():
                continue
            new_file = new_dir / old_file.relative_to(old_dir)
            declaration = _moves_to_the_new_number(old_dir, old_file)
            if not new_file.exists():
                steps.append((old_file, new_file, tracked, MOVE if declaration else COPY))
            elif declaration and new_file.is_file() and new_file.read_bytes() == old_file.read_bytes():
                steps.append((old_file, new_file, tracked, DROP))
    taken = _git_entries(
        proj_root,
        [
            "log",
            "-z",
            "--no-renames",
            "--diff-filter=D",
            "--name-only",
            "--format=",
            "--fixed-strings",
            "--grep",
            WHOLE_FOLDER_MOVED_SUBJECT.format(old=old_number.lstrip("v"), new=target.lstrip("v")),
            "--",
            _in_repo(proj_root, old_dir),
        ],
    )
    for entry in sorted(set(taken or [])):
        old_file = proj_root / entry.strip("\n")
        rel = old_file.relative_to(old_dir)
        if _moves_to_the_new_number(old_dir, old_file):
            continue  # a declaration is the new number's alone
        if not old_file.exists() and (new_dir / rel).is_file():
            steps.append((new_dir / rel, old_file, True, COPY))
    return steps


def _in_repo(proj_root: Path, folder: Path) -> str:
    return folder.relative_to(proj_root).as_posix()


#: DEV-1336 — git's own cap of the listing of the version's folder (:func:`_git_entries`).
GIT_LIST_TIMEOUT = 15


def _git_entries(proj_root: Path, args: list[str]) -> Optional[list[str]]:
    """The NUL-separated entries git prints for *args* (``-z``) in *proj_root*; ``None`` when git cannot answer — not a
    repository, or no git at all."""
    import subprocess

    try:
        done = subprocess.run(
            ["git", "-C", str(proj_root), *args], capture_output=True, timeout=GIT_LIST_TIMEOUT, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return [entry for entry in done.stdout.decode("utf-8", "surrogateescape").split("\0") if entry]


def _remove_empty_dirs(folder: Path) -> None:
    """DEV-1336 — the moved version's folder and its subfolders, as far as they are empty now (deepest first)."""
    for sub in sorted((p for p in folder.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            sub.rmdir()
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass


#: DEV-420 — why the deploy action refuses a version it has no code of (keys: :mod:`deploy_source`).
NO_DEPLOYABLE_COMMIT = {
    deploy_source.NO_PASS: "Nasadenie zastavené: verzia {version} nie je overená — nasadiť sa dá len verzia, ktorej "
    "kontrola prešla.",
    deploy_source.NO_COMMIT: "Nasadenie zastavené: pri verzii {version} nie je zapísaný kód, s ktorým bola overená, "
    "takže NEX Studio Visual nevie, čo postaviť. Verziu treba nanovo prekontrolovať.",
    deploy_source.COMMIT_MISSING: "Nasadenie zastavené: kód, s ktorým bola verzia {version} overená, v repozitári "
    "projektu už nie je. Verziu treba nanovo prekontrolovať.",
}

#: DEV-420 — an older version over a newer one: its database migrations do not know the newer schema.
OLDER_ON_PROD = (
    "Nasadenie zastavené: u zákazníka beží novšia verzia {running}. Staršia verzia {version} nepozná jej databázu "
    "a nenaštartovala by — návrat na staršiu verziu sa na PROD nerobí."
)
OLDER_ON_UAT = (
    "Nasadenie zastavené: na UAT beží novšia verzia {running}. Staršia verzia {version} nepozná jej databázu — "
    "nasadíš ju len cez „Postaviť nanovo“, ktoré údaje UAT zmaže."
)

#: DEV-147 — what the Manažér reads when the graduation commit stayed on the cockpit's server.
GRADUATION_NOT_PUSHED = (
    "Dokumenty verzie sa presunuli do v{version}, ale zmena ostala len na serveri — na GitHub sa neodoslala "
    "({why}). Kontroly (CI) pre ňu nebežia, kým sa neodošle."
)


def _publish_graduation(proj_root: Path, version_number: str, commit: Optional[str] = None) -> Optional[str]:
    """Push what the first PROD deploy committed in the project — ``None`` when it reached GitHub or there was
    nothing waiting, else the sentence for the Manažér (DEV-147) — and (DEV-1345) the tag of the new number at the
    graduation *commit* (:func:`_tag_graduation`).

    15.10.2026 the graduation commit of Career Asistent v1.0.0 (11a225d, the release notes moved to v1.0.0) was never
    pushed: CI never ran for it and the checkout stayed ahead of GitHub. Only a branch with commits waiting is
    pushed, so a deploy with nothing to publish does not depend on GitHub answering."""
    from backend.services.orchestrator import _push_branch

    said = None
    _branch, waiting = ci_status.unpushed_commits(proj_root, "HEAD")
    if waiting:
        pushed, _branch, why = _push_branch(proj_root)
        if not pushed and why is not None:
            said = GRADUATION_NOT_PUSHED.format(version=version_number, why=why)
    # A branch GitHub refused says it all; the tag is made here and sent at the next start (:func:`tag_graduations`).
    _changed, tag_said = _tag_graduation(proj_root, version_number, commit, push=said is None)
    return said or tag_said


#: DEV-1345 — the tag of a graduated version could not be made or did not reach GitHub.
GRADUATION_TAG_NOT_PUSHED = (
    "Značka v{version} povýšenej verzie sa na GitHub neodoslala ({why}) — NEX Studio Visual ju odošle pri najbližšom "
    "štarte; dovtedy nastavenie inštalácie tejto verzie na GitHube neporovná nikto iný."
)
GRADUATION_TAG_NOT_MADE = "Značka v{version} povýšenej verzie sa v gite projektu nevytvorila ({why})."
#: DEV-1345 — git's own cap of one question or tag of :func:`_tag_graduation`.
GRADUATION_TAG_TIMEOUT = 15


def _tag_graduation(root: Path, number: str, commit: Optional[str], *, push: bool = True) -> tuple[bool, Optional[str]]:
    """DEV-1345 — the tag ``v{number}`` of a graduated version names its graduation *commit* in the project's git and on
    GitHub, as the tag of a verified version names its verified commit (``orchestrator._git_tag_version``); a tag left
    at another commit — DEV-1336 completes a graduation with a commit of its own — follows the recorded one.

    The settings of an installation are compared with the version's by that tag (``uat_provisioner.
    project_compose_at``). 01.01.2027 the PROD page of NEX Legal Watch 1.0.0, graduated from 0.3.1, could not compare:
    git had ``v0.3.1`` only — and so had every graduated version with its code on ANDROS.

    Returns ``(changed, sentence)``: whether the tag was made, moved or sent to GitHub now, and why it is not there when
    it is not. A project without ``origin`` has no GitHub to send to, and without ``push`` the tag is only made.
    Blocking (git)."""
    import subprocess

    from backend.services import git_push
    from backend.services.orchestrator import _GIT_PUSH_TIMEOUT

    if not commit:
        return False, None
    tag = f"v{number}"

    def named(ref: str) -> Optional[str]:
        answer = _git_entries(root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        return answer[0].strip() if answer else None

    full = named(commit)
    if full is None:
        logger.warning(
            "%s %s: the graduation commit %s is not in the repository — no tag (DEV-1345)", root.name, number, commit
        )
        return False, None
    changed = False
    if named(f"refs/tags/{tag}") != full:
        try:
            made = subprocess.run(
                ["git", "-C", str(root), "tag", "-f", "-a", tag, full, "-m", f"NEX Studio Visual: {tag} graduated"],
                capture_output=True,
                text=True,
                timeout=GRADUATION_TAG_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return False, GRADUATION_TAG_NOT_MADE.format(version=number, why=exc.__class__.__name__)
        if made.returncode != 0:
            return False, GRADUATION_TAG_NOT_MADE.format(version=number, why=_git_reason(made.stderr))
        changed = True
    if not push or _git_entries(root, ["remote", "get-url", "origin"]) is None:
        return changed, None
    pushed = git_push.push(root, "--porcelain", "--force", "origin", f"refs/tags/{tag}", timeout=_GIT_PUSH_TIMEOUT)
    if pushed.returncode != 0:
        return changed, GRADUATION_TAG_NOT_PUSHED.format(version=number, why=_git_reason(pushed.stderr))
    # ``--porcelain``: a ref GitHub already had is ``=``; a new or moved one is anything else.
    sent = any(line[:1] != "=" for line in pushed.stdout.splitlines() if f"refs/tags/{tag}" in line)
    return changed or sent, None


def _git_reason(text: str) -> str:
    """Git's reason — its first ``fatal:`` or ``error:`` line, else its last — shortened for a sentence; the lines after
    the reason are advice („Please make sure you have the correct access rights…“)."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    reasons = [line for line in lines if line.startswith(("fatal:", "error:"))]
    return (reasons or lines or ["git neuviedol dôvod"])[0 if reasons else -1][:200]


def tag_graduations(db: Session) -> list[str]:
    """DEV-1345 — every version graduated at its first PROD (``graduated_from``) gets the tag of its number at its
    graduation commit where it lacks it, locally and on GitHub (:func:`_tag_graduation`) — no person's step. The cockpit
    runs it once after each start, after :func:`complete_graduations` (which may move the graduation commit), in the
    background (``backend.main``). A tag already where it belongs is neither made nor sent, and nothing is said; one
    project's failure is logged and the others go on; an archived project is left as it is. Returns ``"<project>
    <version>"`` of each version whose tag was made, moved or sent."""
    from backend.services import claude_agent

    tagged: list[str] = []
    rows = db.execute(
        select(Version, Project.slug)
        .join(Project, Project.id == Version.project_id)
        .where(
            Version.graduated_from.is_not(None), Version.graduation_commit.is_not(None), Project.status != "archived"
        )
        .order_by(Project.slug)
    ).all()
    for version, slug in rows:
        root = claude_agent.PROJECTS_ROOT / slug
        if not (root / ".git").exists():
            continue
        name = f"{slug} {version.version_number}"
        try:
            changed, said = _tag_graduation(root, version.version_number, version.graduation_commit)
        except Exception:  # one project's failure stops neither the others nor the cockpit's start
            logger.exception("The tag of the graduated %s could not be made (DEV-1345)", name)
            continue
        if said:
            logger.warning("%s: %s (DEV-1345)", name, said)
        if changed:
            logger.info(
                "%s: the tag v%s names the graduation commit %s (DEV-1345)",
                name,
                version.version_number,
                version.graduation_commit[:8],
            )
            tagged.append(name)
    return tagged


def _graduate_version_in_place(db: Session, version: Version, target: str, proj_root: Path) -> Version:
    """Promote the BUILT ``version`` to ``target`` (v1.0.0) IN PLACE + mark it released (§3.6).

    A first-PROD graduation renames the version the pipeline actually built — the row
    carrying all its epics, backlog, tokens and pipeline history — to ``target``, rather
    than creating a NEW empty ``v1.0.0`` shell beside it. The old behaviour stranded every
    child row under the pre-graduation number and left an empty "released" v1.0.0 that broke
    the metrics page (all tokens sat on the old version) and confused the version list.

    Behaviour:
      * ``version.version_number == target`` already ⇒ no rename (idempotent) — e.g. a free-form
        ``v1.0.0`` reaching its first prod deploy, or a repeat call.
      * a DIFFERENT row already carries ``(project_id, target)`` ⇒ ``ValueError``. This is a
        DEFENSIVE guard, not a strictly unreachable branch: the ``project_had_prod_deploy`` guard
        only means no *prior prod deploy* graduated a row — it does NOT preclude a manually-created
        free-form ``v1.0.0`` row already existing while this project does its first prod deploy. The
        raise then prevents a silent collision on the ``uq_versions_project_id_version_number`` UNIQUE
        (a clean 409/422 for the router) instead of letting the flush blow up.
      * otherwise ⇒ rename ``version.version_number = target``.

    In all cases the version is marked released (``status='released'`` + ``release_date`` today):
    a first-prod graduation IS the release. The two fields are set directly — graduation already
    cleared the deploy gates (``version_verified`` + ``is_accepted``). ``version.name`` /
    ``version.description`` are left untouched (keep the built version's own identity — §8 anti-destructive).

    DEV-836: two halves — the record (:func:`_graduate_version_record`, the database) and the notes
    (:func:`_graduate_release_notes`, files and git). A synchronous caller (the acceptance, which FastAPI runs in a
    thread) does both here; the deploy on the event loop moves the notes in a thread.
    """
    old_number = _graduate_version_record(db, version, target)
    if old_number != target:
        _mark_graduation_commit(
            db, version, _graduate_release_notes(proj_root, old_number, target, version.release_date)
        )
    return version


def _graduate_version_record(db: Session, version: Version, target: str) -> str:
    """The database half of :func:`_graduate_version_in_place` — rename, release and the deploy events re-pointed;
    returns the number the version carried before."""
    old_number = version.version_number  # capture BEFORE the rename — drives the §4 note dir-move
    if version.version_number != target:
        clash = db.execute(
            select(Version).where(Version.project_id == version.project_id, Version.version_number == target)
        ).scalar_one_or_none()
        if clash is not None and clash.id != version.id:
            raise ConflictError(
                f"Verziu nemožno povýšiť na {target!r}: toto číslo už v projekte nesie iná verzia "
                "(uq_versions_project_id_version_number) — prvé povýšenie na PROD sa s ňou nesmie zraziť."
            )
        version.graduated_from = old_number  # DEV-449: still found under the number the Manažér saw
        version.version_number = target
    version.status = "released"
    version.release_date = date.today()
    # Audit P1 (2026-07-12): the graduation RENAMED the version old→target, but its DeployEvent audit rows (the
    # customer's UAT ``accept`` + ``deploy`` events) still carry ``old_number`` — so ``is_accepted(customer,
    # target)`` / ``current_version`` would read False/None for the version the manager DID accept + deploy,
    # blocking every SUBSEQUENT PROD action (redeploy / infra change) on the graduated number. Re-point the
    # project's events for the old number to the target so the acceptance gate + the version row agree.
    if old_number != target:
        db.execute(
            update(DeployEvent)
            .where(DeployEvent.project_id == version.project_id, DeployEvent.version_number == old_number)
            .values(version_number=target)
        )
    db.flush()
    return old_number


#: DEV-836 — the longest the move of the notes waits in its thread: two HEAD reads and ``git add`` and ``commit``,
#: each capped at 15 s (``orchestrator._repo_head``, ``orchestrator._git_ok``); DEV-1336 — and the listing of the
#: version's folder and the log of what 6.15.0's move took from it, each :data:`GIT_LIST_TIMEOUT`.
GRADUATION_NOTES_CAP = 4 * 15 + 2 * GIT_LIST_TIMEOUT + 15

#: DEV-836 — what the deploy says when the move of the notes did not finish in time.
GRADUATION_NOTES_LATE = (
    "Dokumenty verzie sa pri povýšení na v{version} nepodarilo presunúť do {cap:g} s — treba overiť, či sú v gite "
    "pod novým číslom. Na GitHub sa preto neodoslali."
)


def _graduate_release_notes(proj_root: Path, old_number: str, target: str, day: date) -> Optional[str]:
    """The repository half of :func:`_graduate_version_in_place` (§4): keep the served note dir in sync with the renamed
    version — the new HEAD when the move made a commit, else ``None``. Files and git only, plain values: the deploy
    runs it in a thread (DEV-836). DEV-1336: the whole version folder moves (:func:`_move_version_dir`)."""
    from backend.services.orchestrator import _repo_head

    before = _repo_head(proj_root)
    _move_version_dir(proj_root, old_number, target, day)
    after = _repo_head(proj_root)
    return after if after and after != before else None


async def _graduate_off_the_loop(db: Session, version: Version, target: str, proj_root: Path) -> Optional[str]:
    """DEV-836 — :func:`_graduate_version_in_place` for the deploy on the event loop: the record here, the notes (files
    and git) in a thread, never the session there. Returns the sentence for the Manažér when the move did not finish in
    time — the deploy then publishes nothing, the move may still be running."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking  # at call time — a test may stand in for it

    old_number = _graduate_version_record(db, version, target)
    if old_number == target:
        return None
    try:
        moved_to = await run_blocking(
            _graduate_release_notes, proj_root, old_number, target, version.release_date, cap=GRADUATION_NOTES_CAP
        )
    except BlockingWorkTimedOut:
        return GRADUATION_NOTES_LATE.format(version=version.version_number, cap=GRADUATION_NOTES_CAP)
    _mark_graduation_commit(db, version, moved_to)
    return None


def _mark_graduation_commit(db: Session, version: Version, commit: Optional[str]) -> None:
    """DEV-449: the commit with the moved notes is what the first PROD builds — not the one before it."""
    if commit:
        version.graduation_commit = commit
        db.flush()


def complete_graduations(db: Session) -> list[str]:
    """DEV-1336 — finish the graduations that left part of the version's folder under the number before: every version
    graduated at its first PROD (``graduated_from``) whose old folder still holds files in the project's repository gets
    what the folder under its number lacks moved there (:func:`_move_version_dir`), committed and published
    (:func:`_publish_graduation`) — no person's step. The cockpit runs it once after each start, in the background
    (``backend.main``). A version whose old folder is gone, or holds nothing the new one lacks, is not touched, so a
    second run does nothing; one project's failure is logged and the others go on. An archived project is not deployed
    any more and its repository is left as it is. Returns ``"<project> <version>"`` of each version completed.

    01.01.2027 NEX DualBook 1.0.0, graduated from 0.9.3 with only its notes moved, waited with its first PROD at
    MÁGERSTAV s.r.o. on the app's checks, red on the graduation commit; NEX Finance, NEX Knowledge and NEX HelpDesk were
    graduated the same way. While nothing but the version records changed since the recorded graduation commit, the
    completing commit becomes the one the first PROD builds (DEV-449) — the one the app's checks pass on."""
    from backend.services import claude_agent

    completed: list[str] = []
    rows = db.execute(
        select(Version, Project.slug)
        .join(Project, Project.id == Version.project_id)
        .where(Version.graduated_from.is_not(None), Project.status != "archived")
        .order_by(Project.slug)
    ).all()
    for version, slug in rows:
        root = claude_agent.PROJECTS_ROOT / slug
        if not (root / ".git").exists():
            continue
        name = f"{slug} {version.version_number}"
        try:
            done = _complete_graduation(db, version, root)
            db.commit()
        except Exception:  # one project's failure stops neither the others nor the cockpit's start
            db.rollback()
            logger.exception("The graduation of %s could not be completed (DEV-1336)", name)
            continue
        if done:
            completed.append(name)
    return completed


def _complete_graduation(db: Session, version: Version, root: Path) -> bool:
    """:func:`complete_graduations` for one version — True when it committed the rest of the version's folder."""
    from backend.services.orchestrator import _code_moved

    old_number, number = version.graduated_from, version.version_number
    if not _version_dir_moves(root, old_number, number):
        return False
    moved_to = _graduate_release_notes(root, old_number, number, version.release_date or date.today())
    if moved_to is None:
        logger.warning("%s %s: the rest of the folder v%s was not committed (DEV-1336)", root.name, number, old_number)
        return False
    if version.graduation_commit and _code_moved(str(root), version.graduation_commit, moved_to) is False:
        _mark_graduation_commit(db, version, moved_to)
    logger.info("%s %s: the rest of the folder v%s moved in %s (DEV-1336)", root.name, number, old_number, moved_to)
    why = _publish_graduation(root, number, version.graduation_commit)
    if why:
        logger.warning("%s %s: %s (DEV-1336)", root.name, number, why)
    return True
