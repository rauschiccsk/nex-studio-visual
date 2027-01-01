"""DEV-955 — what an installation has otherwise than NEX Studio Visual writes the version it runs, and taking it.

**Why.** 5.52.0 (DEV-952) takes into a service the installation keeps what a new version changed in it — its start, its
variables, its mounts — comparing the project at the version the installation runs with the deployed one. An
installation raised BEFORE 5.52.0 carries the old shape of a service under the new number: NEX Archive on the UAT of
ICC ran its storage step with the command of 0.2.0 under 0.2.1 (DEV-951), and no later deploy sees it, because the
project did not change between the number the installation reports and the one deployed.

**What.** The installation itself is compared with how the cockpit writes the version it reports
(:func:`uat_provisioner.installation_drift`); the deploy page says the difference — a variable by its name, never its
value — and offers to take it: a preview of what changes, then the Manažér's confirmation. Taking it is a deploy of the
version the installation runs (:func:`taking_deploy_runner`), so the installation restarts as at a redeploy and the
record of the deploy keeps what was taken. Never silently — PROD installations are among them.

**What not.** A hand-written installation is not compared: taking one over is a decision of its own („Prevziať
inštaláciu…“, ICCINT-102). A version the project's git has no tag of is said in one sentence and nothing is offered.
"""

from __future__ import annotations

import functools
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

import yaml
from sqlalchemy.orm import Session

from backend.core.errors import NotFoundError
from backend.db.models.customers import Customer
from backend.services import deploy as deploy_service
from backend.services import deploy_source, remote_instance, uat_provisioner
from backend.services.instance_adoption import RenderRequest

#: The installation does not say which version it runs — its images carry no one number of it.
NO_VERSION = (
    "Inštalácia nehlási, na ktorej verzii beží (jej obrazy nenesú jedno číslo verzie) — NEX Studio Visual preto "
    "nevie porovnať jej nastavenie s verziou."
)
#: The installation on another machine could not be read.
CANNOT_READ = "Inštaláciu sa nepodarilo prečítať na stroji, kde beží ({why}) — jej nastavenie sa s verziou neporovnalo."
#: The project's compose at the version cannot be rendered (it is not a compose the cockpit deploys).
CANNOT_RENDER = "Projekt vo verzii {version} sa nedá vykresliť tak, ako ho NEX Studio Visual zapisuje ({why})."
#: Taking refused: nothing differs (any more).
NOTHING_TO_TAKE = "Inštalácia už má nastavenie verzie, na ktorej beží — niet čo preberať."
#: Taking refused: what differs is not what the Manažér saw in the preview.
CHANGED_MEANWHILE = (
    "Inštalácia sa od náhľadu zmenila — nič sa neprevzalo. Otvor „Prevziať nastavenie verzie…“ znova a pozri, čo sa "
    "zmení teraz."
)
#: Taking refused: the cockpit does not manage the installation.
NOT_OURS = (
    "Túto inštaláciu NEX Studio Visual nespravuje (nie je alebo je písaná ručne) — nastavenie verzie sa do nej "
    "nepreberá. Ručne písanú inštaláciu najprv prevezmi cez „Prevziať inštaláciu…“."
)
#: Not offered: the cockpit does not know the version (taking it is a deploy of it).
UNKNOWN_VERSION = (
    "Verziu {version} NEX Studio Visual medzi verziami projektu nemá — nastavenie sa preberá nasadením verzie, "
    "ktorú pozná."
)
#: Not offered: PROD without the acceptance of the version.
NOT_ACCEPTED = (
    "Verzia {version} nemá u zákazníka akceptovaný UAT — prevzatie nastavenia je nasadenie do PROD a to sa bez "
    "akceptácie nerobí."
)


def _names(names: tuple[str, ...], one: str, more: str) -> str:
    return f"{one if len(names) == 1 else more} {', '.join(names)}"


@dataclass(frozen=True)
class ServiceDrift:
    """What one service of the installation has otherwise than its version — items by name, a value never."""

    service: str
    start: tuple[str, ...] = ()
    variables_missing: tuple[str, ...] = ()
    variables_differing: tuple[str, ...] = ()
    mounts_missing: tuple[str, ...] = ()
    mounts_differing: tuple[str, ...] = ()
    #: DEV-1339 — mounts that lie inside the installation's own mount and hide it; taking removes them.
    mounts_shadowing: tuple[str, ...] = ()

    def said(self) -> str:
        """What differs — the deploy page's sentence."""
        parts = ["iný spúšťací príkaz"] if self.start else []
        if self.variables_missing:
            parts.append(_names(self.variables_missing, "chýba premenná", "chýbajú premenné"))
        if self.variables_differing:
            parts.append(_names(self.variables_differing, "iná hodnota premennej", "iné hodnoty premenných"))
        if self.mounts_missing:
            parts.append(_names(self.mounts_missing, "chýba pripojenie", "chýbajú pripojenia"))
        if self.mounts_differing:
            parts.append(_names(self.mounts_differing, "iné pripojenie", "iné pripojenia"))
        if self.mounts_shadowing:
            one = len(self.mounts_shadowing) == 1
            parts.append(
                _names(self.mounts_shadowing, "pripojenie", "pripojenia")
                + (" prekrýva pripojenie inštalácie" if one else " prekrývajú pripojenia inštalácie")
            )
        return f"{self.service}: {'; '.join(parts)}"

    def preview(self, version: str) -> str:
        """What taking it changes — the preview's sentence."""
        parts = [f"spúšťací príkaz sa nastaví ako vo verzii {version}"] if self.start else []
        if self.variables_missing:
            parts.append(_names(self.variables_missing, "pribudne premenná", "pribudnú premenné"))
        if self.variables_differing:
            parts.append(_names(self.variables_differing, "zmení sa premenná", "zmenia sa premenné"))
        if self.mounts_missing:
            parts.append(_names(self.mounts_missing, "pribudne pripojenie", "pribudnú pripojenia"))
        if self.mounts_differing:
            parts.append(_names(self.mounts_differing, "zmení sa pripojenie", "zmenia sa pripojenia"))
        if self.mounts_shadowing:
            one = len(self.mounts_shadowing) == 1
            parts.append(
                _names(self.mounts_shadowing, "odstráni sa pripojenie", "odstránia sa pripojenia")
                + (", ktoré prekrýva pripojenie inštalácie" if one else ", ktoré prekrývajú pripojenia inštalácie")
            )
        return f"{self.service}: {'; '.join(parts)}"


@dataclass(frozen=True)
class Found:
    """The comparison of one installation with the version it runs. ``unreadable`` says in one sentence why it could not
    be compared (then ``services`` is empty and nothing is offered)."""

    version: Optional[str]
    services: tuple[ServiceDrift, ...]
    unreadable: str = ""

    @property
    def said(self) -> list[str]:
        return [service.said() for service in self.services]

    @property
    def preview(self) -> list[str]:
        return [service.preview(self.version or "") for service in self.services]

    @property
    def fingerprint(self) -> str:
        """What the Manažér saw, as the action recognises it again — names only, so nothing secret goes to the page."""
        seen = json.dumps(
            {"version": self.version, "services": [asdict(s) for s in self.services]}, sort_keys=True
        ).encode("utf-8")
        return hashlib.sha256(seen).hexdigest()[:32]


def service_drifts(
    installation: dict[str, Any], drift: dict[str, uat_provisioner.Reconfigured]
) -> tuple[ServiceDrift, ...]:
    """*drift* (:func:`uat_provisioner.installation_drift`) by what the installation lacks and what it has otherwise."""
    services = installation.get("services") or {}
    found = []
    for key, change in sorted(drift.items()):
        has = uat_provisioner._variables(services[key])
        mounted = uat_provisioner._mounts(services[key])
        found.append(
            ServiceDrift(
                service=key,
                start=change.start,
                variables_missing=tuple(n for n in change.variables if n not in has),
                variables_differing=tuple(n for n in change.variables if n in has),
                mounts_missing=tuple(t for t in change.mounts if t not in mounted),
                mounts_differing=tuple(t for t in change.mounts if t in mounted),
                mounts_shadowing=change.shadowing,
            )
        )
    return tuple(found)


def _read(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def compare(instance_dir: Path, *, render: RenderRequest, deploy_host: Optional[str]) -> Optional[Found]:
    """The installation in *instance_dir* against how the cockpit writes the version it runs — read where it runs
    (ICCINT-151: on another machine there, never the working copy here). ``None`` when there is nothing to compare: no
    installation, or a hand-written one. Blocking (git, and SSH for another machine) — call it off the event loop.

    The installation's ``.env`` is read for the names it keeps (a reference to its own value, ICCINT-104) and for the
    database settings a new installation connects with (DEV-407); none of it leaves this function."""
    if deploy_host:
        text, why = remote_instance.read_text(instance_dir, "docker-compose.yml", deploy_host=deploy_host)
        if why:
            return Found(None, (), unreadable=CANNOT_READ.format(why=why))
        env_text, why = remote_instance.read_text(instance_dir, ".env", deploy_host=deploy_host)
        if why:  # the reason is not said: what a failed read of the settings printed is no one's to see
            return Found(None, (), unreadable=CANNOT_READ.format(why="nastavenia inštalácie sa nedali prečítať"))
    else:
        text, env_text = _read(instance_dir / "docker-compose.yml"), _read(instance_dir / ".env")
    if not uat_provisioner.is_provisioner_generated_text(text):
        return None
    try:
        installation = yaml.safe_load(text or "") or {}
    except yaml.YAMLError:
        return None
    if not isinstance(installation, dict):
        return None
    version = uat_provisioner.installed_version(installation, render.project)
    if not version:
        return Found(None, (), unreadable=NO_VERSION)
    then = uat_provisioner.project_compose_at(render.project_path, version)
    if then is None:
        return Found(version, (), unreadable=uat_provisioner.DRIFT_NO_TAG.format(version=version))
    try:
        rendered = uat_provisioner.render_of_the_version(
            then,
            project_path=render.project_path,
            slug=render.slug,
            project=render.project,
            environment=render.environment,
            customer_slug=render.customer_slug,
            app=render.app,
            version=version,
            deploy_host=deploy_host,
            env_text=env_text or "",
        )
    except (ValueError, FileNotFoundError) as exc:
        return Found(version, (), unreadable=CANNOT_RENDER.format(version=version, why=exc))
    own_keys = frozenset(uat_provisioner._parse_env_text(env_text))
    drift = uat_provisioner.installation_drift(installation, rendered, own_keys=own_keys)
    return Found(version, service_drifts(installation, drift))


def refusal(found: Optional[Found], fingerprint: str) -> Optional[str]:
    """Why „Prevziať“ is refused — asked anew at the click, never trusted from the page: the installation is not the
    cockpit's, cannot be compared, differs in nothing, or otherwise than the Manažér saw (*fingerprint*). ``None`` when
    exactly what he saw may be taken."""
    if found is None:
        return NOT_OURS
    if found.unreadable:
        return found.unreadable
    if not found.services:
        return NOTHING_TO_TAKE
    if found.fingerprint != fingerprint:
        return CHANGED_MEANWHILE
    return None


def why_not(db: Session, customer: Customer, environment: str, version: str) -> Optional[str]:
    """Why taking the difference is not offered — the gates of the deploy it is, asked before the click (the action
    asks them again); ``None`` when it may be taken. Blocking (git) — off the event loop."""
    from backend.services.orchestrator import deployable_commit

    try:
        row = deploy_service._resolve_version(db, customer.project_id, version)
    except NotFoundError:
        return UNKNOWN_VERSION.format(version=version)
    commit, why = deployable_commit(db, row.id)
    if commit is None:
        sentence = deploy_service.NO_DEPLOYABLE_COMMIT.get(
            why, deploy_service.NO_DEPLOYABLE_COMMIT[deploy_source.NO_COMMIT]
        )
        return sentence.format(version=version)
    if environment == "prod" and not deploy_service.is_accepted(db, customer.id, version):
        return NOT_ACCEPTED.format(version=version)
    return None


async def taking_deploy_runner(**run: Any) -> deploy_service.RunnerResult:
    """The deploy runner with the difference taken — the deploy runner itself (DEV-635: never a copy of it), whose
    render also takes what the installation has otherwise than its version (``provision_uat(take_drift=True)``).
    Everything the deploy hands a runner goes on; the data stay (never built anew)."""
    return await deploy_service._default_deploy_runner(
        **{**run, "force_fresh": False},
        provision=functools.partial(uat_provisioner.provision_uat, take_drift=True),
    )
