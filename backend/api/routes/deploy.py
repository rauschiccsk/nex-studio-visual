"""REST router for the per-customer Deploy subsystem (v2.0.0, CR-V2-026).

Implements design §3 (Deploy & Customers) — DEPLOY-6/8/9/10. Like the customers
router, it mounts with the bare ``/api/v1`` prefix in :mod:`backend.main`:

* ``POST /customers/{customer_id}/deploy``        → Nasadiť: deploy a verified version (uat | prod).
* ``POST /customers/{customer_id}/accept``        → Akceptovať: record a UAT acceptance (opens PROD).

**Acceptance gate (design §3.5).** A ``prod`` deploy is rejected unless a
recorded acceptance exists for that (customer, version) — the never-bypassed
gate. **Manual + outside the dial (D6).** These endpoints are driven only by the
explicit Manažér action (``ri`` role for the mutating ones); there is no
autonomy path into deploy.

**Secret invariant (CLAUDE.md §4/§5, OQ-5).** No endpoint reads, returns, or
logs secret material — per-customer secrets live only in the credentials store
the deploy backend points into; ``detail`` is a non-secret summary only.
"""

from __future__ import annotations

import logging
import mimetypes
import time
from pathlib import Path
from typing import Optional
from urllib.parse import quote
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core import authz, uat_tester
from backend.core.errors import http_error
from backend.core.offload import run_blocking
from backend.core.security import get_current_user, require_shu_or_above
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent, DeployRefusal
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.uat_check import BROKEN as UAT_BROKEN
from backend.db.models.versions import Version
from backend.db.session import get_db
from backend.schemas.deploy import (
    AcceptRequest,
    DeployEventRead,
    DeployMatrix,
    DeployRequest,
    DeployResult,
    UatCardGroupWrite,
    UatCheckRead,
    UatCheckWrite,
    UatGroupRead,
    UatGuideAddressRead,
    UatGuideLoginRead,
    UatGuideRead,
    UatGuideReplacedRead,
    UatGuideSectionRead,
    UatMoveRead,
    UatProdMoveWrite,
    UatProgressRead,
    UatSortedCardRead,
    UatTriageRead,
)
from backend.services import (
    ci_status,
    claude_agent,
    delivery_statement,
    deploy_estimate,
    deploy_notices,
    deploy_progress,
    env_contract,
    installation_drift,
    instance_adoption,
    plane_tickets,
    uat_card_decisions,
    uat_checks,
    uat_guide,
    uat_next_step,
    uat_prod_moves,
    uat_provisioner,
    unfixed_tickets,
)
from backend.services import customer as customer_service
from backend.services import deploy as deploy_service
from backend.services import uat_launch as uat_launch_service

router = APIRouter(tags=["Deploy"])
logger = logging.getLogger(__name__)


def _deploy_result(event, url: Optional[str], bumped_to: Optional[str], notices: list[str]) -> DeployResult:
    """What a deploy answers; DEV-992 — its warnings and its information apart, each in the order it was said."""
    warnings, information = deploy_notices.apart(notices)
    return DeployResult(
        ok=event.status == "ok",
        event=DeployEventRead.model_validate(event),
        url=url,
        bumped_to=bumped_to,
        warnings=warnings,
        information=information,
    )


def _resolve_project(db: Session, slug: str) -> Project:
    project = db.execute(select(Project).where(Project.slug == slug)).scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Projekt „{slug}“ v NEX Studio Visual neexistuje."
        )
    return project


# ---------------------------------------------------------------------------
# Audit-log reads (the version × customer matrix feed)
# ---------------------------------------------------------------------------


@router.get("/projects/{slug}/deploy-matrix", response_model=DeployMatrix)
@uat_tester.tester_may
def get_deploy_matrix(
    slug: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> DeployMatrix:
    """Return the version × customer matrix for the project ``slug`` (design §3.3).

    One read feeds both the UAT and PROD tabs: the deployable (verified / Hotovo)
    versions for the Nasadiť dropdown, plus per-customer current UAT/PROD versions
    and the accepted-for-PROD set (so the PROD tab disables Nasadiť until the
    (version, customer) pair is accepted — the never-bypassed gate).
    """
    authz.assert_project_slug_access(db, _current_user, slug)
    project = _resolve_project(db, slug)
    # v4.0.54: the user is passed through so the matrix can answer whether THIS user may re-verify a drifted
    # version (the pipeline action is ri-or-owner while this read is wider — the frontend cannot derive it).
    # DEV-51: the checks (CI) on the code that would be deployed — asked of GitHub here, in the event loop the
    # sync route hands back to, so the matrix itself stays a database read. DEV-420: that code is the newest deployable
    # version's own commit, not the project's HEAD (a version in progress may have red checks of its own).
    commit = deploy_service.newest_deployable_commit(db, project)
    root = claude_agent.PROJECTS_ROOT / project.slug
    ci = anyio.from_thread.run(ci_status.stav_commitu, root, commit) if commit else None
    return DeployMatrix.model_validate(deploy_service.build_matrix(db, project, _current_user, ci=ci))


class _UatLaunchRequest(BaseModel):
    project_slug: str


class _UatLaunchResponse(BaseModel):
    launch_url: str


@router.post("/customers/{customer_id}/uat-launch", response_model=_UatLaunchResponse)
@uat_tester.tester_may
def uat_launch(
    customer_id: UUID,
    payload: _UatLaunchRequest,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> _UatLaunchResponse:
    """Mint a short-lived UAT test launch URL so the Manažér can open a deployed token-launch app
    LOGGED-IN directly from the UAT tab (v4.0.30). Token-launch (``auth_mode='token'``) apps only — a
    password app uses the plain 'Otvoriť aplikáciu' link. The launch key is used server-side only, never
    returned; the token's ``sub`` is the OPERATOR WHO CLICKED (ICCINT-61 — it used to be a made-up
    "uat-test", which no Manager could resolve, so the launch could never succeed). UAT-only convenience."""
    authz.assert_customer_access(db, _current_user, customer_id)
    customer = db.execute(select(Customer).where(Customer.id == customer_id)).scalar_one_or_none()
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zákazník nenájdený.")
    project = _resolve_project(db, payload.project_slug)
    if project.auth_mode != "token":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nie je token-launch aplikácia — použi „Otvoriť aplikáciu“.",
        )
    uat_url = deploy_service._instance_url(customer, "uat", project)
    # The deploy .env lives under the CANONICAL customer dir slug (lowercased subdomain-or-slug), the same
    # key the provisioner used — NOT the raw customer.slug (may be mixed-case, e.g. ANDROS → dir andros).
    # ICCINT-61: the ticket is that this used to mint for "uat-test" — a name no Manager has ever heard of,
    # so the launch died inside the app every single time. It is minted for the person who CLICKED; that is
    # authentication, not impersonation (impersonation would be minting for somebody else).
    dir_slug = deploy_service._customer_dir_slug(customer)
    known = uat_launch_service.manager_knows_operator(dir_slug, project.slug, _current_user.username)
    if known is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"NEX Manager tejto aplikácie nepozná meno „{_current_user.username}“. "
                "Priraď si v ňom prístup (Používatelia), alebo aplikáciu otvor z NEX Managera pod menom, "
                "ktoré tam máš."
            ),
        )
    launch_url = uat_launch_service.build_uat_launch_url(
        dir_slug, project.slug, uat_url, subject=_current_user.username
    )
    if not launch_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Launch kľúč pre UAT nie je nastavený (chýba spárovaný NEX Manager).",
        )
    return _UatLaunchResponse(launch_url=launch_url)


@router.get("/projects/{slug}/uat-guide", response_model=UatGuideRead)
@uat_tester.tester_may
def get_uat_guide(
    slug: str,
    version: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> UatGuideRead:
    """DEV-90 — what to try in UAT for ``version``: the agent's test guide of the commit that was verified, or the
    changes of the release note for a version from before the guide; how each customer's admin signs in, and (DEV-340)
    each customer's address for the placeholders the guide writes."""
    authz.assert_project_slug_access(db, _current_user, slug)
    project = _resolve_project(db, slug)
    row = db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == version)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Verzia {version} v projekte nie je.")
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, row, repo)
    found = uat_guide.for_commit(repo, row.version_number, sha, earlier=row.graduated_from)  # DEV-1336
    contract = env_contract.for_project(repo)
    people = contract.of_kind(env_contract.CUSTOMER)
    legacy = env_contract.declares_legacy_admin(repo)
    customers = (
        db.execute(select(Customer).where(Customer.project_id == project.id).order_by(Customer.name)).scalars().all()
    )
    return UatGuideRead(
        version_number=row.version_number,
        source=found.source,
        sections=[
            UatGuideSectionRead(
                title=s.title,
                screen=s.screen,
                data=s.data,
                steps=s.steps,
                expected=s.expected,
                same_for_all=s.same_for_all,
                customer_reason=s.customer_reason,
                requires=s.requires,
                at_deploy=s.at_deploy,
                preparation=s.preparation,
                files=s.files,
                programs=s.programs,
                available_from=s.available_from.isoformat() if s.available_from else None,
                replaces=[UatGuideReplacedRead(title=title, version=number) for title, number in s.replaced],
            )
            for s in found.guide.sections
        ],
        nothing_to_test=found.guide.nothing_to_test,
        changes=found.changes,
        logins=[
            UatGuideLoginRead(
                customer_id=c.id,
                login=uat_guide.admin_login(people, customer_service.plain_settings_in(c, "uat"), legacy),
            )
            for c in customers
        ],
        addresses=[
            UatGuideAddressRead(customer_id=c.id, placeholder=placeholder, url=url)
            for c in customers
            for placeholder, url in uat_guide.addresses(deploy_service.uat_addresses(c, project)).items()
        ],
    )


def _verified_guide_commit(db: Session, user: User, slug: str, version: str) -> tuple[Path, Version, Optional[str]]:
    authz.assert_project_slug_access(db, user, slug)
    project = _resolve_project(db, slug)
    row = db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == version)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Verzia {version} v projekte nie je.")
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, row, repo)
    return repo, row, sha


def _download(content: bytes, name: str) -> Response:
    media = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/projects/{slug}/uat-guide/file")
@uat_tester.tester_may
def get_uat_guide_file(
    slug: str,
    version: str,
    path: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> Response:
    """DEV-751 — one file of the version's test set (``skuska/<meno>``) the card names, as the verified commit has
    it — what the Manažér sends or uploads in the card's preparation."""
    repo, row, sha = _verified_guide_commit(db, _current_user, slug, version)
    number = uat_guide.number_at(repo, sha, row.version_number, row.graduated_from)  # DEV-1336
    content = uat_guide.test_set_file(repo, number, sha, path)
    if content is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Súbor „{path}“ v skúšobnej sade verzie {row.version_number} nie je.",
        )
    return _download(content, Path(path).name)


@router.get("/projects/{slug}/uat-guide/files.zip")
@uat_tester.tester_may
def get_uat_guide_files(
    slug: str,
    version: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> Response:
    """DEV-751 — the version's whole test set at once, prepared before the test as the overview of preparation says."""
    repo, row, sha = _verified_guide_commit(db, _current_user, slug, version)
    number = uat_guide.number_at(repo, sha, row.version_number, row.graduated_from)  # DEV-1336
    content = uat_guide.test_set_archive(repo, number, sha)
    if content is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Verzia {row.version_number} nemá skúšobnú sadu.",
        )
    return _download(content, f"skuska-{slug}-{row.version_number}.zip")


# ---------------------------------------------------------------------------
# Mutating actions (Nasadiť / Akceptovať) — ri role only, manual + outside dial
# ---------------------------------------------------------------------------


def _keep_the_refusal(
    db: Session, customer_id: UUID, version_number: str, environment: str, actor_id: UUID, reason: str
) -> None:
    """DEV-181 — the sentence a refused deploy told the Manažér, kept where Poradca reads it. Never fails the answer:
    a refusal that cannot be kept is logged and the Manažér still gets the sentence."""
    customer = db.get(Customer, customer_id)
    if customer is None:
        return
    try:
        db.add(
            DeployRefusal(
                customer_id=customer.id,
                project_id=customer.project_id,
                version_number=version_number,
                environment=environment,
                reason=reason[:4000],
                actor_id=actor_id,
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.warning("the refusal of a deploy for customer %s could not be kept", customer_id, exc_info=True)


#: DEV-929 — what a UAT tester hears when it asks for a deploy to PROD.
TESTER_UAT_ONLY = "Konto s prístupom len do UAT nasadzuje iba do UAT — PROD nasadzuje Manažér."


@router.post("/customers/{customer_id}/deploy", response_model=DeployResult)
@uat_tester.tester_may  # DEV-929 — a UAT tester deploys to UAT only; narrowed below
async def deploy_customer(
    customer_id: UUID,
    payload: DeployRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> DeployResult:
    """Nasadiť — deploy a verified version to a customer's UAT/PROD instance (§3.4).

    A PROD deploy is rejected (409) unless the customer's UAT of that version was
    accepted (§3.5). The first PROD deploy of a project bumps it to v1.0.0 (§3.6).
    A redeploy PRESERVES data + secrets + extra_hosts by default; ``force_fresh``
    opts into a fresh re-provision (§3.7).

    The project's owner deploys his own project — both environments. The second, role-based PROD gate
    that used to stand here is gone with the tier model: the owner may do everything on his own project,
    and a separate "PROD needs role ri" clause would be the one rule the simplification did not reach.
    """
    authz.assert_customer_access(db, current_user, customer_id)
    # DEV-929 — UAT is the tester's (Director 25.12.2026: „…v UAT si mal právo všetko robiť. UAT je len testovcie
    # prostredie.“); PROD stays the Manažér's.
    if uat_tester.is_tester(current_user) and payload.environment != "uat":
        raise uat_tester.refuse(TESTER_UAT_ONLY)
    try:
        # Keep the outcome itself, do not destructure it away. `DeployOutcome` IS the (event, url,
        # bumped_to) tuple for every existing caller, but it also carries `.warnings` — the channel
        # that reports a deploy which SUCCEEDED yet could not wire something (a customer with no NEX
        # Manager pairing). Unpacking straight into three names dropped it here, severing the channel
        # at the HTTP boundary: the schema declares the field, the screen renders it, and nothing ever
        # arrived.
        outcome = await deploy_service.deploy(
            db,
            customer_id,
            version_number=payload.version_number,
            environment=payload.environment,
            actor_id=current_user.id,
            force_fresh=payload.force_fresh,
        )
        event, url, bumped_to = outcome
        db.commit()
    except ValueError as exc:
        db.rollback()
        _keep_the_refusal(db, customer_id, payload.version_number, payload.environment, current_user.id, str(exc))
        raise http_error(exc) from exc
    db.refresh(event)
    return _deploy_result(event, url, bumped_to, outcome.warnings)


class _AdoptionPreviewResponse(BaseModel):
    """Čo by prevzatie inštalácie urobilo — VOPRED (ICCINT-102)."""

    instance_dir: str
    exists: bool
    already_ours: bool
    #: Dvojice (súbor, pod akým menom sa odloží).
    set_aside: list[tuple[str, str]]
    untouched: list[str]
    running_containers: list[str]
    #: ICCINT-130 — zákaznícke údaje, ktoré prevzatie prenesie do vygenerovaného súboru. Vety pre
    #: človeka: Manažér sa rozhoduje podľa toho, čo prečíta, nie podľa zoznamu presúvaných súborov.
    carried_over: list[str]
    #: Čo by sa prevzatím STRATILO. Neprázdne = prevzatie sa neponúkne.
    blocking: list[str]
    #: Text, ktorý musí Manažér odpísať, aby sa prevzatie vykonalo.
    confirmation_phrase: str
    #: Smie sa prevzatie vôbec ponúknuť (R16: akcia sa neponúka tam, kde nemôže uspieť).
    can_adopt: bool


def _adoption_context(
    customer: Customer, project: Project, environment: str
) -> tuple[Path, instance_adoption.RenderRequest, Optional[str]]:
    """Priečinok inštalácie, čím sa vykreslí jej nový predpis, a na ktorom stroji býva (ICCINT-151).

    Jedno miesto pre obe cesty — náhľad aj samotné prevzatie. Keby si každá odvodzovala mená po
    svojom, náhľad by ukazoval jednu inštaláciu a prevzatie by siahlo na druhú. Údaje sú tie isté,
    s akými :func:`instance_adoption.adopting_deploy_runner` volá generátor.
    """
    customer_slug = deploy_service._customer_dir_slug(customer)
    instance_dir = instance_adoption.instance_dir_for(
        environment=environment,
        customer_slug=customer_slug,
        full_project_slug=project.slug,
    )
    render = instance_adoption.RenderRequest(
        project_path=uat_provisioner.PROJECTS_ROOT / project.slug,
        slug=f"{customer_slug}-{environment}",
        project=project.slug,
        environment=environment,
        customer_slug=customer_slug,
        app=uat_provisioner.derive_uat_slug(project.slug),
    )
    # ⚠️ ``version`` zostáva na predvolenej hodnote tam, kde ju obrazovka ešte nemá (náhľad sa pýta
    # pred výberom verzie). Na odpoveď „čo by sa stratilo" to nemá vplyv: predpoveď sa porovnáva na
    # STRATY, a číslo verzie ani dopĺňané premenné nič neuberajú. Pri samotnom prevzatí sa doplní.
    # Ostrá inštalácia môže bývať na inom stroji; testovacia býva vždy tu.
    deploy_host = (customer.prod_host or None) if environment == "prod" else None
    return instance_dir, render, deploy_host


class _DeployStepOut(BaseModel):
    """DEV-644 — one step of a running deploy, as the screen lists it."""

    kluc: str
    text: str
    #: ``hotovy`` · ``bezi`` · ``caka``.
    stav: str
    #: How long it took (done) or runs (running); ``None`` for a step to come or one the deploy skipped.
    trva_sekund: Optional[int] = None
    #: How long it usually takes; ``None`` without history.
    obvykle_sekund: Optional[int] = None


class _DeployBuildOut(BaseModel):
    """DEV-644 — where the build of the images is, read from its output as it comes."""

    obrazov_hotovych: int
    obrazov: int
    krokov_hotovych: int
    krokov: int


class _DeployProgressResponse(BaseModel):
    """Čo sa práve deje s inštaláciou (ICCINT-153).

    Director 25.09.2026 pri prevzatí ostrého NEX Inboxu: *„už niekoľko minút vidím tú istú obrazovku
    bez zmeny, bez informácie, že niečo sa deje… neviem či skutočne niečo sa robí, alebo zamrzol
    systém."* Obrazovka si odtiaľto prečíta, v ktorom kroku nasadenie je a ako dlho už beží.
    """

    #: Beží pre túto inštaláciu nasadenie?
    bezi: bool
    #: Čo sa práve robí — veta pre človeka, alebo ``None``, keď nič nebeží.
    krok: Optional[str] = None
    #: Ako dlho beží CELÉ nasadenie.
    trva_sekund: int = 0
    #: Ako dlho beží tento krok. Dlho visiaci krok je iná informácia než dlho bežiace nasadenie.
    krok_trva_sekund: int = 0
    #: DEV-644 — every step of the deploy in its order: done, running, to come.
    kroky: list[_DeployStepOut] = []
    #: DEV-644 — how long the rest takes by the usual times; ``None`` while a step to run has no history.
    zostava_sekund: Optional[int] = None
    #: DEV-644 — what the usual times come from: ``projekt`` (this app on this machine), ``stroj`` (other apps there).
    odhad_z: Optional[str] = None
    #: DEV-644 — the running step takes clearly longer than usual.
    dlhsie_ako_zvycajne: bool = False
    #: DEV-644 — in how many seconds the cockpit's limit stops the deploy; ``None`` before the limit runs.
    zastavi_za_sekund: Optional[int] = None
    #: DEV-644 — where the build of the images is, while it runs.
    stavba: Optional[_DeployBuildOut] = None


@router.get("/customers/{customer_id}/deploy-progress", response_model=_DeployProgressResponse)
@uat_tester.tester_may
def deploy_progress_read(
    customer_id: UUID,
    environment: str = "uat",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _DeployProgressResponse:
    """V ktorom kroku je nasadenie tejto inštalácie — pre obrazovku, ktorá čaká (ICCINT-153)."""
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zákazník neexistuje.")
    authz.assert_customer_access(db, current_user, customer_id)
    project = db.get(Project, customer.project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projekt zákazníka neexistuje.")

    instalacia = uat_provisioner.instance_dir_for(
        environment=environment,
        customer_slug=deploy_service._customer_dir_slug(customer),
        full_project_slug=project.slug,
    )
    priebeh = deploy_progress.stav(instalacia)
    if priebeh is None:
        return _DeployProgressResponse(bezi=False)
    # DEV-644 — the steps against the usual times of this project on the machine the installation runs on.
    deploy_host = (customer.prod_host or None) if environment == "prod" else None
    now = time.time()
    typical = deploy_estimate.usual(db, project.id, deploy_host or "")
    seen = deploy_estimate.view(
        priebeh, deploy_progress.planned(environment, elsewhere=bool(deploy_host)), typical, now=now
    )
    return _DeployProgressResponse(
        bezi=True,
        krok=priebeh.krok,
        trva_sekund=priebeh.trva_sekund(now),
        krok_trva_sekund=priebeh.krok_trva_sekund(now),
        kroky=[
            _DeployStepOut(kluc=s.key, text=s.text, stav=s.state, trva_sekund=s.seconds, obvykle_sekund=s.usual_seconds)
            for s in seen.steps
        ],
        zostava_sekund=seen.remaining_seconds,
        odhad_z=typical.basis,
        dlhsie_ako_zvycajne=seen.longer_than_usual,
        zastavi_za_sekund=seen.stops_in_seconds,
        stavba=(
            _DeployBuildOut(
                obrazov_hotovych=seen.build.images_done,
                obrazov=seen.build.images_total,
                krokov_hotovych=seen.build.steps_done,
                krokov=seen.build.steps_total,
            )
            if seen.build
            else None
        ),
    )


@router.get("/customers/{customer_id}/adoption-preview", response_model=_AdoptionPreviewResponse)
def adoption_preview(
    customer_id: UUID,
    environment: str = "uat",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _AdoptionPreviewResponse:
    """Čo by prevzatie ručne písanej inštalácie urobilo — bez toho, aby sa čokoľvek zmenilo (ICCINT-102).

    Manažér sa má rozhodovať z faktov: ktorý priečinok to je, čo sa odloží, čo sa nedotkne a **čo z toho
    priečinka práve beží**. Terminálový ``--dry-run`` to isté ukazoval len tomu, kto vie napísať príkaz.
    """
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zákazník neexistuje.")
    authz.assert_customer_access(db, current_user, customer_id)
    project = db.get(Project, customer.project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projekt zákazníka neexistuje.")

    instance_dir, render, deploy_host = _adoption_context(customer, project, environment)
    nahlad = instance_adoption.preview(instance_dir, render=render, deploy_host=deploy_host)
    return _AdoptionPreviewResponse(**nahlad._asdict())


class _AdoptRequest(BaseModel):
    """Potvrdenie prevzatia — nie klik, ale odpísaná fráza (ICCINT-102)."""

    version_number: str
    environment: str = "uat"
    #: Musí sa zhodovať s ``confirmation_phrase`` z náhľadu.
    confirm: str


@router.post("/customers/{customer_id}/adopt", response_model=DeployResult)
async def adopt_instance(
    customer_id: UUID,
    payload: _AdoptRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> DeployResult:
    """Prevziať ručne písanú inštaláciu pod správu NEX Studia a nasadiť do nej verziu (ICCINT-102).

    ⚠️ **Toto NIE JE „Nasadiť“.** Je to samostatné rozhodnutie s vlastným potvrdením: ručné súbory sa
    odložia ako ``.pre-nex-studio`` (dôkaz zostáva, krok je vratný), zapíše sa záznam kto/kedy/čo, a až
    potom sa do priečinka zapisuje. Tlačidlo „Nasadiť“ takú možnosť nemá a nedostane ju — poistka nad
    ``deploy.py`` (``allow_overwrite`` sa v nej nesmie vyskytnúť) platí bez zmeny.

    **Jedno volanie = jedna inštalácia.** Hromadné prevzatie Director 28.07.2026 zamietol po troch
    nezávislých previerkach a to platí ďalej.

    **409** — odpísaná fráza nesedí, alebo je priečinok už náš (potom niet čo preberať; použi „Nasadiť“).
    """
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zákazník neexistuje.")
    authz.assert_customer_access(db, current_user, customer_id)
    project = db.get(Project, customer.project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projekt zákazníka neexistuje.")

    instance_dir, render, deploy_host = _adoption_context(customer, project, payload.environment)
    # ICCINT-74: náhľad sa pýta Dockera, čo z toho priečinka beží — to je čakanie na proces a na hlavnú
    # slučku nepatrí. ICCINT-151: keď inštalácia býva na inom stroji, ide sa cez ssh, takže strop musí
    # uniesť aj spojenie — nie je to už len doplnkový údaj, ale jediné miesto, kde sa cieľ prečíta.
    nahlad = await run_blocking(
        instance_adoption.preview,
        instance_dir,
        render=render._replace(version=payload.version_number),
        deploy_host=deploy_host,
        cap=180,
    )
    if nahlad.already_ours:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Priečinok „{nahlad.instance_dir}“ NEX Studio Visual už spravuje — preberať niet čo. Použi bežné "
                "Nasadiť."
            ),
        )
    # ICCINT-130 — a odmietni, keď by prevzatie niečo zmazalo. Poistka je tu, na serveri, nie len v
    # tom, že sa tlačidlo nezobrazí: obrazovka sa dá obísť, táto brána nie. Zmerané 14.09.2026 na UAT
    # MÁGERSTAVU — prevzatie by prešlo a aplikácia by prestala vidieť faktúry, ticho.
    if nahlad.blocking:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Prevzatie by z tejto inštalácie niečo zmazalo, preto sa nevykonalo:\n"
                + "\n".join(f"  · {v}" for v in nahlad.blocking)
                + "\n\nNič sa nezmenilo. Tieto vlastnosti treba najprv doplniť do generátora — "
                "prevzatie, ktoré ohlási úspech a aplikáciu pritom oberie o vlastnosť, je horšie než "
                "odmietnutie."
            ),
        )
    if payload.confirm.strip() != nahlad.confirmation_phrase:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Potvrdenie nesedí. Na prevzatie treba odpísať „{nahlad.confirmation_phrase}“ — "
                "je to poistka proti prevzatiu nesprávnej inštalácie, nie formalita."
            ),
        )

    try:
        outcome = await deploy_service.deploy(
            db,
            customer_id,
            version_number=payload.version_number,
            environment=payload.environment,
            actor_id=current_user.id,
            force_fresh=False,  # prevzatie NIKDY nerotuje tajomstvá — databáza v tom priečinku beží
            deploy_runner=instance_adoption.adopting_deploy_runner,
        )
        event, url, bumped_to = outcome
        db.commit()
    except ValueError as exc:
        db.rollback()
        _keep_the_refusal(db, customer_id, payload.version_number, payload.environment, current_user.id, str(exc))
        raise http_error(exc) from exc
    db.refresh(event)
    return _deploy_result(event, url, bumped_to, outcome.warnings)


class _DriftServiceOut(BaseModel):
    """DEV-955 — one service of the installation that differs from its version: what differs and what taking it
    changes, each a sentence for the Manažér (items by name, a variable's value never)."""

    service: str
    said: str
    preview: str


class _InstallationDriftResponse(BaseModel):
    """DEV-955 — what the installation has otherwise than NEX Studio Visual writes the version it runs."""

    #: False — nothing to compare: no installation, or a hand-written one (taking that over is „Prevziať inštaláciu…“).
    compared: bool
    #: The version the installation runs, as its images say.
    version: Optional[str] = None
    services: list[_DriftServiceOut] = []
    #: One sentence when the installation could not be compared (the project's git has no tag of its version …).
    unreadable: Optional[str] = None
    #: Whether „Prevziať nastavenie verzie…“ is offered (R16: an action is not offered where it cannot succeed).
    can_take: bool = False
    #: Why it is not, when there is a difference.
    why_not: Optional[str] = None
    #: What the Manažér saw — the action takes it only while it is still the same.
    fingerprint: Optional[str] = None


def _drift_context(
    db: Session, user: User, customer_id: UUID, environment: str
) -> tuple[Customer, Path, instance_adoption.RenderRequest, Optional[str]]:
    """DEV-955 — the customer, its installation, how the cockpit writes it and the machine it runs on: the adoption's
    one place (:func:`_adoption_context`), for the page and the action alike."""
    if environment not in ("uat", "prod"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Prostredie je „uat“ alebo „prod“."
        )
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zákazník neexistuje.")
    authz.assert_customer_access(db, user, customer_id)
    project = db.get(Project, customer.project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projekt zákazníka neexistuje.")
    instance_dir, render, deploy_host = _adoption_context(customer, project, environment)
    return customer, instance_dir, render, deploy_host


@router.get("/customers/{customer_id}/installation-drift", response_model=_InstallationDriftResponse)
def installation_drift_read(
    customer_id: UUID,
    environment: str = "uat",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _InstallationDriftResponse:
    """DEV-955 — how the installation differs from what NEX Studio Visual writes for the version it runs, for the card
    of the installation on the deploy page; nothing is changed. Read where the installation runs (SSH for another
    machine) — a sync route, so FastAPI runs it in a thread."""
    customer, instance_dir, render, deploy_host = _drift_context(db, current_user, customer_id, environment)
    found = installation_drift.compare(instance_dir, render=render, deploy_host=deploy_host)
    if found is None:
        return _InstallationDriftResponse(compared=False)
    why_not = (
        installation_drift.why_not(db, customer, environment, found.version)
        if found.services and found.version
        else None
    )
    return _InstallationDriftResponse(
        compared=True,
        version=found.version,
        services=[
            _DriftServiceOut(service=s.service, said=said, preview=preview)
            for s, said, preview in zip(found.services, found.said, found.preview)
        ],
        unreadable=found.unreadable or None,
        can_take=bool(found.services) and why_not is None,
        why_not=why_not,
        fingerprint=found.fingerprint if found.services else None,
    )


class _TakeDriftRequest(BaseModel):
    """DEV-955 — „Prevziať“ in the preview: the environment and what the Manažér saw there."""

    environment: str = "uat"
    fingerprint: str


@router.post("/customers/{customer_id}/installation-drift", response_model=DeployResult)
async def installation_drift_take(
    customer_id: UUID,
    payload: _TakeDriftRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> DeployResult:
    """DEV-955 — take into the installation what it has otherwise than the version it runs: a deploy of that version
    whose render takes the difference (:func:`installation_drift.taking_deploy_runner`) — it restarts the installation
    as a redeploy does, and its record keeps what was taken. Every gate of the deploy holds (the verified code, its CI,
    the acceptance of PROD).

    **409** — the installation is not the cockpit's, cannot be compared, differs in nothing any more, or differs
    otherwise than the preview showed (nothing is taken that the Manažér did not see)."""
    customer, instance_dir, render, deploy_host = _drift_context(db, current_user, customer_id, payload.environment)
    found = await run_blocking(
        installation_drift.compare, instance_dir, render=render, deploy_host=deploy_host, cap=180
    )
    refusal = installation_drift.refusal(found, payload.fingerprint)
    if refusal is not None or found is None or found.version is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=refusal)
    try:
        outcome = await deploy_service.deploy(
            db,
            customer.id,
            version_number=found.version,
            environment=payload.environment,
            actor_id=current_user.id,
            force_fresh=False,
            deploy_runner=installation_drift.taking_deploy_runner,
        )
        event, url, bumped_to = outcome
        db.commit()
    except ValueError as exc:
        db.rollback()
        _keep_the_refusal(db, customer.id, found.version, payload.environment, current_user.id, str(exc))
        raise http_error(exc) from exc
    db.refresh(event)
    return _deploy_result(event, url, bumped_to, outcome.warnings)


def _uat_scope(db: Session, customer_id: UUID, version_number: str):
    """``(customer, version, what the customer's UAT tries of it)`` for one customer's project; 404 when one is missing.
    DEV-1325 — one rule with Tester UAT and the acceptance (:func:`uat_checks.carried_scope`): a carried card a later
    version removed from its guide is neither shown nor recorded."""
    customer = db.get(Customer, customer_id)
    version = (
        db.execute(
            select(Version).where(Version.project_id == customer.project_id, Version.version_number == version_number)
        ).scalar_one_or_none()
        if customer is not None
        else None
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Verzia {version_number} sa nenašla.")
    project = db.get(Project, customer.project_id)
    scope = uat_checks.carried_scope(db, customer.id, project, version, claude_agent.PROJECTS_ROOT / project.slug)
    return customer, version, scope


def _not_on_uat(db: Session, customer: Customer, version_number: str) -> Optional[str]:
    """DEV-595 — why a check of *version_number* is not recorded for this customer: its UAT does not run the version
    (nor carry it, DEV-247); ``None`` when it does."""
    project = db.get(Project, customer.project_id)
    if version_number in deploy_service.uat_versions_to_test(db, project, customer.id):
        return None
    on_uat = deploy_service.current_version(db, customer.id, "uat")
    running = f" (beží tam {on_uat})" if on_uat else ""
    return uat_checks.NOT_ON_UAT.format(version=version_number, customer=customer.name, running=running)


def _acceptance_progress(db: Session, customer_id: UUID, version_number: str) -> Optional[uat_checks.Progress]:
    """What the acceptance of *version_number* covers — across the versions the guide asked to try
    (:func:`deploy_service.uat_versions_to_test`) when it ends with this one, else this version alone (DEV-276) —
    :func:`uat_checks.acceptance_progress`."""
    customer = db.get(Customer, customer_id)
    project = db.get(Project, customer.project_id) if customer is not None else None
    if project is None:
        return None
    return uat_checks.acceptance_progress(db, customer, project, version_number)


def _check_read(c: uat_checks.Check) -> UatCheckRead:
    return UatCheckRead(
        item=c.item,
        status=c.status,
        note=c.note,
        checked_by=c.checked_by,
        checked_by_id=c.checked_by_id,
        updated_at=c.updated_at,
        clear=c.clear,
        from_customer=c.from_customer,
        skusac_result_id=c.skusac_result_id,
        quote=c.quote,
        has_screenshot=c.has_screenshot,
        ticket=c.ticket,
        ticket_error=c.ticket_error,
    )


def _triage_read(db: Session, customer: Customer, version_number: str) -> Optional[UatTriageRead]:
    """DEV-1331 — the acceptance after Tester UAT, of the version on the customer's UAT only: every card that did not
    pass in its group with why and its one step (:func:`uat_card_decisions.after_tester`). ``None`` for any other
    version — an earlier one the UAT carries has its cards in the acceptance of the version on UAT."""
    project = db.get(Project, customer.project_id)
    to_try = deploy_service.uat_versions_to_test(db, project, customer.id)
    if not to_try or to_try[-1] != version_number:
        return None
    found = uat_card_decisions.after_tester(db, customer, project, version_number)
    if found is None:
        return None
    sentence, _idle = uat_next_step.standing_sentence(uat_card_decisions.standing_of(found, customer.name))
    cards = []
    for card in found.cards:
        tickets = found.tickets.get(card.facts.item, ())
        fault = found.faults.get(card.facts.item)
        step, said = uat_next_step.card_step(card.verdict.group, card.decided_by, card.confirmed, tickets, fault)
        cards.append(
            UatSortedCardRead(
                item=card.facts.item,
                title=card.facts.title,
                version_number=card.facts.version_number,
                group=card.verdict.group,
                label=uat_next_step.label_of(card.verdict.group),
                why=card.verdict.why,
                decided_by=card.decided_by,
                confirmed=card.confirmed,
                step=step,
                said=said,
                tickets=list(tickets),
                fault=fault,
                may_decide=uat_card_decisions.left_to_a_person(card),
            )
        )
    return UatTriageRead(
        version_number=found.version_number,
        run=found.run,
        ready=found.ready,
        summary=sentence if found.run == uat_next_step.RUN_ENDED and not found.ready else None,
        cards=cards,
        untried=list(found.untried),
        groups=[UatGroupRead(group=group, label=label) for group, label in uat_next_step.GROUP_LABELS.items()],
    )


def _read(
    db: Session,
    customer: Customer,
    version: Version,
    scope: uat_checks.Scope,
    ticket_errors: Optional[dict[str, str]] = None,
) -> UatProgressRead:
    """The UAT checks of *version* at the customer as the page reads them: what was tried, DEV-1331 — of the version on
    UAT the cards in their groups, and the cards marked „Vyskúša sa v PROD“ (*ticket_errors*: why a ticket of one of
    them could not be filed just now)."""
    moved = [
        UatMoveRead(
            item=move.item,
            reason=move.reason,
            moved_by=move.moved_by,
            moved_at=move.moved_at,
            ticket=move.ticket,
            ticket_error=(ticket_errors or {}).get(move.item),
        )
        for move in uat_prod_moves.of_version(db, customer.id, version)
    ]
    return _progress_read(
        version,
        uat_checks.progress(db, customer.id, version, *scope),
        _triage_read(db, customer, version.version_number),
        moved,
    )


def _progress_read(
    version: Version,
    found: uat_checks.Progress,
    triage: Optional[UatTriageRead] = None,
    moved: Optional[list[UatMoveRead]] = None,
) -> UatProgressRead:
    return UatProgressRead(
        version_number=version.version_number,
        items=found.items,
        checks=[_check_read(c) for c in found.checks.values()],
        previous=[_check_read(c) for c in found.previous.values()],
        tested=found.tested,
        total=len(found.items),
        untested=found.untested,
        broken=found.broken,
        unclear=found.unclear,
        postponed=found.postponed,
        waiting=found.waiting,
        at_deploy=found.at_deploy,
        triage=triage,
        moved=moved or [],
    )


@router.get("/customers/{customer_id}/uat-checks", response_model=UatProgressRead)
@uat_tester.tester_may
def get_uat_checks(
    customer_id: UUID,
    version: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UatProgressRead:
    """DEV-91 — the changes to try in ``version`` for this customer and what was recorded for each; DEV-1331 — of the
    version on UAT, every card that did not pass after Tester UAT in its group, with why and its one step."""
    authz.assert_customer_access(db, current_user, customer_id)
    customer, row, scope = _uat_scope(db, customer_id, version)
    return _read(db, customer, row, scope)


@router.put("/customers/{customer_id}/uat-checks", response_model=UatProgressRead)
@uat_tester.tester_may
def put_uat_check(
    customer_id: UUID,
    payload: UatCheckWrite,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> UatProgressRead:
    """DEV-91 — record that a change was tried or does not work (with what happened), or take the record back."""
    authz.assert_customer_access(db, current_user, customer_id)
    customer, row, scope = _uat_scope(db, customer_id, payload.version_number)
    refused = _not_on_uat(db, customer, payload.version_number)
    # DEV-727: a change tried at the deployment is recorded at the deployment to PROD — of a version already accepted.
    # DEV-727: only a change tried at the deployment is recorded for an accepted version off UAT — not one waiting for
    # its day or replaced by a newer version (DEV-749, DEV-750).
    # DEV-941: of a version the newest acceptance or PROD carries — also after the deployment, when it is compared.
    at_prod = scope.waits.get(payload.item) == uat_checks.AT_DEPLOY_WAITS and deploy_service.covered_by_acceptance(
        db, customer_id, payload.version_number
    )
    if refused is not None and not at_prod:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=refused)
    if uat_tester.is_tester(current_user):
        why = uat_checks.tester_refusal(db, customer_id, row, payload.item, payload.status, current_user.id)
        if why is not None:
            raise uat_tester.refuse(why)
    try:
        uat_checks.record(
            db,
            customer_id,
            row,
            scope.changes,
            payload.item,
            payload.status,
            payload.note,
            current_user.id,
            clear=payload.clear,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    # DEV-1291: a card found not working — its open ticket leaves the finished version that did not fix it.
    if payload.status == UAT_BROKEN:
        unfixed_tickets.release_marked(
            db, customer_id=customer_id, version_id=row.id, item=payload.item, who=plane_tickets.person(current_user)
        )
    # DEV-1331: a card marked „Vyskúša sa v PROD“ that does not work at the deployment files its ticket.
    ticket_errors: dict[str, str] = {}
    if payload.status == UAT_BROKEN and at_prod and isinstance(scope.waits.get(payload.item), uat_checks.MovedToProd):
        _ticket, error = uat_prod_moves.file_broken(db, customer, row, payload.item, payload.note, current_user)
        if error is not None:
            ticket_errors[payload.item] = error
    db.commit()
    return _read(db, customer, row, scope, ticket_errors)


@router.put("/customers/{customer_id}/uat-checks/group", response_model=UatProgressRead)
def put_uat_card_group(
    customer_id: UUID,
    payload: UatCardGroupWrite,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> UatProgressRead:
    """DEV-1331 — a person's decision about the group of a card the rule leaves to the agent, in the customer's latest
    run of Tester UAT: confirm the agent's verdict (``group`` empty), or choose another group with why. The Manažér's —
    a UAT tester may not (the route is not marked for one). Answers the version on UAT, its cards in their groups."""
    customer = authz.assert_customer_access(db, current_user, customer_id)
    project = db.get(Project, customer.project_id)
    on_uat = deploy_service.current_version(db, customer.id, "uat")
    if on_uat is None or payload.version_number not in deploy_service.uat_versions_to_test(db, project, customer.id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=_not_on_uat(db, customer, payload.version_number) or uat_card_decisions.NO_SUCH_CARD,
        )
    try:
        uat_card_decisions.decide(
            db,
            customer,
            project,
            payload.version_number,
            payload.item,
            current_user.id,
            group=payload.group,
            reason=payload.reason,
        )
    except uat_card_decisions.DecisionRefused as exc:
        # Refused before anything is written (:func:`uat_card_decisions.decide`) — nothing to roll back.
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    db.commit()
    _customer, row, scope = _uat_scope(db, customer_id, on_uat)
    return _read(db, customer, row, scope)


@router.put("/customers/{customer_id}/uat-checks/to-prod", response_model=UatProgressRead)
def put_uat_card_to_prod(
    customer_id: UUID,
    payload: UatProdMoveWrite,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> UatProgressRead:
    """DEV-1331 — mark a card „Vyskúša sa v PROD“: only one that cannot be tried in UAT for a thing outside the app,
    always with why, before the acceptance. It stops holding the acceptance and is tried at the deployment to PROD.
    The Manažér's — a UAT tester may not. Answers the version on UAT."""
    customer = authz.assert_customer_access(db, current_user, customer_id)
    project = db.get(Project, customer.project_id)
    try:
        uat_prod_moves.mark(
            db, customer, project, payload.version_number, payload.item, payload.reason, current_user.id
        )
    except uat_prod_moves.MoveRefused as exc:
        # Refused before anything is written (:func:`uat_prod_moves.mark`) — nothing to roll back.
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    db.commit()
    return _on_uat_read(db, customer, payload.version_number)


@router.delete("/customers/{customer_id}/uat-checks/to-prod", response_model=UatProgressRead)
def delete_uat_card_to_prod(
    customer_id: UUID,
    version: str,
    item: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> UatProgressRead:
    """DEV-1331 — take „Vyskúša sa v PROD“ back before the acceptance: the card is tried in UAT again."""
    customer = authz.assert_customer_access(db, current_user, customer_id)
    project = db.get(Project, customer.project_id)
    try:
        uat_prod_moves.take_back(db, customer, project, version, item)
    except uat_prod_moves.MoveRefused as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    db.commit()
    return _on_uat_read(db, customer, version)


def _on_uat_read(db: Session, customer: Customer, fallback: str) -> UatProgressRead:
    """The UAT checks of the version on the customer's UAT — whose answer carries the cards in their groups."""
    on_uat = deploy_service.current_version(db, customer.id, "uat") or fallback
    _customer, row, scope = _uat_scope(db, customer.id, on_uat)
    return _read(db, customer, row, scope)


@router.post("/customers/{customer_id}/accept", response_model=DeployEventRead)
def accept_customer_uat(
    customer_id: UUID,
    payload: AcceptRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> DeployEvent:
    """Akceptovať — record a Manažér's UAT acceptance, opening PROD (§3.5).

    Logs who/when/version/customer. Requires the version to have been deployed to
    this customer's UAT first.

    Guarded by OWNERSHIP, which it was not before: the role dependency was the ONLY gate here, with no
    ownership call at all — so under the tier model any ``ri`` accepted any customer's UAT, and removing
    the role gate without adding ownership would have opened it to every authenticated user. This is the
    step that OPENS PROD, so it gets the same explicit check as the deploy above.
    """
    authz.assert_customer_access(db, current_user, customer_id)
    # DEV-91: the acceptance keeps what was tested — the same count the manager saw before confirming. DEV-276: of
    # every version the UAT carries that the customer has not accepted, as the guide and the question count them.
    found = _acceptance_progress(db, customer_id, payload.version_number)
    detail = uat_checks.acceptance_detail(found) if found is not None else None
    try:
        # DEV-1130: only when every card to try in UAT is „Vyskúšané“ — the button says the same before the click.
        event = deploy_service.accept(
            db,
            customer_id,
            payload.version_number,
            current_user.id,
            detail=detail,
            not_ready=uat_checks.acceptance_refusal(found),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(event)
    return event
