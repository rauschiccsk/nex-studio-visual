"""DEV-538 — Sprievodca in the cockpit: a journey from the idea to PROD, the step it stands on read from the records.

Director 28.11.2026: „…myšlienku Sprievodca čo sme urobili do našich aplikácii by sme uplatnili aj v kokpite“ — a new
application (Nápady with the Projektant, the application founded, Riadiace centrum, UAT) and a change of one (Nápady,
Nová verzia, Riadiace centrum, UAT); on the proposal to lead all the way to PROD: „Súhlasím, je to vynikajúci nápad.“

A journey stores only its links (idea, project, version). Which step it stands on, the sentence what to do and the
screen to open are derived here from the cockpit's own records every time — the idea's state, the version's build
(phase and whose turn), the deploys and the acceptance — so the journey says what really happened. The person always
clicks; the cockpit only says where and opens the screen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.idea import Idea
from backend.db.models.journeys import KIND_CHANGE_APP, KIND_NEW_APP, KINDS, Journey
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import action_labels

NEW_APP_STEPS: tuple[tuple[str, str], ...] = (
    ("napad", "Projektant"),
    ("aplikacia", "Projekt"),
    ("priprava", "Príprava"),
    ("navrh", "Návrh"),
    ("vizual", "Vizuál"),
    ("programovanie", "Programovanie"),
    ("verifikacia", "Verifikácia"),
    ("uat", "UAT"),
    ("prod", "PROD"),
)
CHANGE_APP_STEPS: tuple[tuple[str, str], ...] = (
    ("napad", "Projektant"),
    ("nova_verzia", "Nová verzia"),
    *NEW_APP_STEPS[2:],
)
BUILD_STAGES = ("priprava", "navrh", "vizual", "programovanie", "verifikacia")
WAITS_MANAZER = "manazer"
WAITS_AGENT = "agent"

NOT_YOURS = "Cesta patrí inému kontu."
NO_SUCH_KIND = "Sprievodca pozná cestu „Nový projekt“ a „Úprava existujúceho projektu“."
CHANGE_NEEDS_APP = "Pri úprave existujúceho projektu vyber projekt, ktorý chceš upraviť."
VERSION_OF_ANOTHER_APP = "Verzia patrí inej aplikácii než táto cesta."
IDEA_NOT_YOURS = "Rozhovor s Projektantom patrí inému kontu."
IDEA_OF_ANOTHER_APP = "Rozhovor s Projektantom je o zmene iného projektu než táto cesta."

_AWAITING_SENTENCES = {
    "priprava": "Staviteľ čaká na teba — odpovedz mu alebo schváľ Špecifikáciu.",
    "navrh": "Schváľ Návrh a plán úloh.",
    "vizual": "Pozri Vizuál v náhľade — schváľ ho alebo napíš, čo upraviť.",
    "programovanie": "Staviteľ čaká na teba v Riadiacom centre.",
    "verifikacia": "Verifikácia čaká na teba v Riadiacom centre.",
}


@dataclass(frozen=True)
class Facts:
    """What the cockpit's records say about the journey's work — the input of :func:`derive`."""

    kind: str
    idea_id: Optional[UUID] = None
    idea_title: Optional[str] = None
    #: ``open``, ``brief_ready``, ``founded`` or ``added`` (``ideas.state``); ``None`` before the idea exists.
    idea_state: Optional[str] = None
    project_slug: Optional[str] = None
    project_name: Optional[str] = None
    version_id: Optional[UUID] = None
    version_number: Optional[str] = None
    #: ``planned``, ``active``, ``done``, ``released``.
    version_status: Optional[str] = None
    stage: Optional[str] = None
    build_status: Optional[str] = None
    uat_deployed: bool = False
    accepted: bool = False
    prod_deployed: bool = False
    #: DEV-584/585 — what the customers lack before a deploy to UAT / PROD, as sentences (the row asks for it).
    uat_missing: tuple[str, ...] = ()
    prod_missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class Target:
    """The screen the current step is done on, and the project and version it is pinned to."""

    path: str
    #: DEV-596 — the button that opens the screen says which: „Otvoriť Riadiace centrum“. „Pokračovať“ is the build's.
    label: str
    project_slug: Optional[str] = None
    project_name: Optional[str] = None
    version_id: Optional[UUID] = None
    version_number: Optional[str] = None


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    #: ``done``, ``current`` or ``next``.
    state: str


@dataclass(frozen=True)
class View:
    title: str
    steps: list[Step]
    current: Optional[str]
    sentence: str
    waits: Optional[str]
    target: Optional[Target]
    finished: bool
    warnings: list[str] = field(default_factory=list)


def _labels(kind: str) -> tuple[tuple[str, str], ...]:
    return NEW_APP_STEPS if kind == KIND_NEW_APP else CHANGE_APP_STEPS


def _pinned(facts: Facts, path: str, label: str) -> Target:
    return Target(
        path=path,
        label=label,
        project_slug=facts.project_slug,
        project_name=facts.project_name,
        version_id=facts.version_id,
        version_number=facts.version_number,
    )


def _where(facts: Facts) -> tuple[str, str, Optional[str], Optional[Target]]:
    """``(step key, sentence, whose turn, screen)`` for the work as the records have it."""
    new = facts.kind == KIND_NEW_APP
    idea_path = f"/projektant/{facts.idea_id}" if facts.idea_id else "/projektant"
    designer = "Otvoriť Projektanta"
    if new and facts.idea_state not in ("founded",):
        if facts.idea_state == "brief_ready":
            return (
                "aplikacia",
                "Zadanie je hotové — klikni „Založiť projekt“ a aplikáciu vo formulári založ.",
                WAITS_MANAZER,
                Target(path=idea_path, label=designer),
            )
        sentence = (
            "Opíš Projektantovi, akú aplikáciu chceš — spolu z toho spravíte zadanie."
            if facts.idea_id is None
            else "Dopíš s Projektantom zadanie aplikácie. Keď bude hotové, ukážem ti, kde ju založiť."
        )
        return "napad", sentence, WAITS_MANAZER, Target(path=idea_path, label=designer)
    if not new and facts.idea_state != "added":
        if facts.idea_state == "brief_ready":
            sentence = "Zadanie je hotové — klikni „Pridať do projektu“."
        elif facts.idea_id is None:
            sentence = f"Opíš Projektantovi, čo chceš v aplikácii {facts.project_name} zmeniť."
        else:
            sentence = "Dopíš s Projektantom zadanie zmeny. Keď bude hotové, ukážem ti, kde ho pridať do projektu."
        # DEV-580: with the name too — the bar pins only a project it can name, and the menu kept the previous one.
        return "napad", sentence, WAITS_MANAZER, _pinned(facts, idea_path, designer)
    if facts.version_id is None and new:
        return (
            "aplikacia",
            "Aplikácia je založená, ale nemá prvú verziu — založ ju na stránke projektu.",
            WAITS_MANAZER,
            Target(
                path=f"/projects/{facts.project_slug}",
                label=f"Otvoriť projekt {facts.project_name}",
                project_slug=facts.project_slug,
            ),
        )
    if facts.version_id is None:
        return (
            "nova_verzia",
            f"Založ novú verziu aplikácie {facts.project_name} — tiket z rozhovoru s Projektantom do nej zaradím sám.",
            WAITS_MANAZER,
            _pinned(facts, f"/projects/{facts.project_slug}/versions/new", "Otvoriť Novú verziu"),
        )
    if facts.version_status == "planned":
        return (
            "priprava",
            action_labels.name_buttons(f"Klikni {action_labels.press('start')} — Staviteľ začne Prípravu.", {}),
            WAITS_MANAZER,
            _pinned(
                facts,
                f"/projects/{facts.project_slug}/versions/{facts.version_id}",
                f"Otvoriť verziu {facts.version_number}",
            ),
        )
    building = facts.stage in BUILD_STAGES and facts.version_status not in ("done", "released")
    if building:
        stage = facts.stage or "priprava"
        label = dict(_labels(facts.kind))[stage]
        if facts.build_status == "agent_working":
            who = "Audítor overuje verziu" if stage == "verifikacia" else f"Staviteľ pracuje na fáze {label}"
            sentence, waits = f"{who}. Nemusíš nič robiť — ozvem sa, keď budeš na rade.", WAITS_AGENT
        elif facts.build_status == "blocked":
            sentence, waits = "Stavba stojí — v Riadiacom centre je napísané prečo a čo urobiť.", WAITS_MANAZER
        elif facts.build_status == "paused":
            sentence, waits = "Stavba je pozastavená — v Riadiacom centre ju spustíš znova.", WAITS_MANAZER
        else:
            sentence, waits = _AWAITING_SENTENCES[stage], WAITS_MANAZER
        return stage, sentence, waits, _pinned(facts, "/riadiace-centrum", "Otvoriť Riadiace centrum")
    if not facts.uat_deployed:
        if facts.uat_missing:
            # DEV-584: what is missing is asked for right in the customer's row — never a trip to Zákazníci.
            sentence = "Verzia je hotová — pred nasadením do UAT: " + " ".join(facts.uat_missing)
            return "uat", sentence, WAITS_MANAZER, _pinned(facts, "/uat", "Otvoriť UAT")
        return (
            "uat",
            "Verzia je hotová — nasaď ju do UAT u zákazníka.",
            WAITS_MANAZER,
            _pinned(facts, "/uat", "Otvoriť UAT"),
        )
    if not facts.accepted:
        return (
            "uat",
            "Na záložke UAT spusti Skúšača UAT — vyskúša karty verzie sám; karty „Pre človeka“ vyskúšaj podľa ich "
            "popisu a keď všetko funguje, verziu akceptuj.",
            WAITS_MANAZER,
            _pinned(facts, "/uat", "Otvoriť UAT"),
        )
    if not facts.prod_deployed:
        if facts.prod_missing:
            sentence = "Verzia je akceptovaná — pred nasadením do PROD: " + " ".join(facts.prod_missing)
            return "prod", sentence, WAITS_MANAZER, _pinned(facts, "/prod", "Otvoriť PROD")
        return (
            "prod",
            "Verzia je akceptovaná — nasaď ju do PROD.",
            WAITS_MANAZER,
            _pinned(facts, "/prod", "Otvoriť PROD"),
        )
    return "", f"Hotovo — verzia {facts.version_number} je v PROD.", None, None


def derive(facts: Facts) -> View:
    """Pure: the journey's steps, the one it stands on, the sentence what to do and the screen to open."""
    labels = _labels(facts.kind)
    key, sentence, waits, target = _where(facts)
    keys = [k for k, _label in labels]
    at = keys.index(key) if key in keys else len(keys)
    steps = [
        Step(key=k, label=label, state="done" if i < at else "current" if i == at else "next")
        for i, (k, label) in enumerate(labels)
    ]
    if facts.kind == KIND_CHANGE_APP:
        # DEV-580: a change is named by its project first — the talk's own name is free text.
        title = f"Úprava projektu {facts.project_name or ''}".strip()
        if facts.idea_title:
            title = f"{title} · {facts.idea_title}"
    elif facts.idea_title:
        title = facts.idea_title
    else:
        title = "Nový projekt"
    return View(
        title=title,
        steps=steps,
        current=key or None,
        sentence=sentence,
        waits=waits,
        target=target,
        finished=at == len(keys),
    )


# ── the records ──────────────────────────────────────────────────────────────────────────────────────────────────────


class JourneyRefused(Exception):
    """Why the journey cannot do that — the Slovak sentence the person reads."""


def start(db: Session, user: User, kind: str, project_id: Optional[UUID] = None) -> Journey:
    if kind not in KINDS:
        raise JourneyRefused(NO_SUCH_KIND)
    if kind == KIND_CHANGE_APP:
        project = db.get(Project, project_id) if project_id else None
        if project is None:
            raise JourneyRefused(CHANGE_NEEDS_APP)
    journey = Journey(user_id=user.id, kind=kind, project_id=project_id if kind == KIND_CHANGE_APP else None)
    db.add(journey)
    db.flush()
    return journey


def get_for(db: Session, user: User, journey_id: UUID) -> Journey:
    journey = db.get(Journey, journey_id)
    if journey is None or journey.user_id != user.id:
        raise JourneyRefused(NOT_YOURS)
    return journey


def open_of(db: Session, user: User) -> list[Journey]:
    return list(
        db.execute(
            select(Journey)
            .where(Journey.user_id == user.id, Journey.finished_at.is_(None), Journey.cancelled_at.is_(None))
            .order_by(Journey.created_at.desc())
        ).scalars()
    )


def link_idea(db: Session, user: User, journey: Journey, idea_id: UUID) -> None:
    """The idea started on the journey. DEV-580: on „Úprava existujúceho projektu“ it gets the journey's project — the
    Manažér chose it when he started the journey — so the talk is about that project from its first answer."""
    idea = db.get(Idea, idea_id)
    if idea is None or idea.author_id != user.id:
        raise JourneyRefused(IDEA_NOT_YOURS)
    if journey.kind == KIND_CHANGE_APP and journey.project_id is not None and idea.outcome is None:
        if idea.project_id is not None and idea.project_id != journey.project_id:
            raise JourneyRefused(IDEA_OF_ANOTHER_APP)
        idea.project_id = journey.project_id
    journey.idea_id = idea.id
    db.flush()


def link_version(db: Session, journey: Journey, version: Version) -> None:
    if journey.project_id is not None and version.project_id != journey.project_id:
        raise JourneyRefused(VERSION_OF_ANOTHER_APP)
    journey.project_id = version.project_id
    journey.version_id = version.id
    db.flush()


def cancel(db: Session, journey: Journey) -> None:
    journey.cancelled_at = datetime.now(timezone.utc)
    db.flush()


def _ok_events(db: Session, project_id: UUID, number: str) -> list[DeployEvent]:
    return list(
        db.execute(
            select(DeployEvent).where(
                DeployEvent.project_id == project_id,
                DeployEvent.version_number == number,
                DeployEvent.status == "ok",
            )
        ).scalars()
    )


def facts_of(db: Session, journey: Journey) -> Facts:
    """Read the journey's work from the records — and keep the links it finds (the project an idea founded, its first
    version; a version of the project founded after the idea ended)."""
    from backend.services.poradca import ideas  # the ideas service imports far; asked only here

    idea = db.get(Idea, journey.idea_id) if journey.idea_id else None
    if idea is not None and idea.deleted_at is not None:
        idea = None
    conversation = ideas.conversation_of(db, idea) if idea is not None else None
    state = ideas.state(db, idea, conversation) if idea is not None and conversation is not None else None
    if journey.kind == KIND_NEW_APP and state == "founded" and journey.project_id is None:
        journey.project_id = idea.outcome_project_id
    project = db.get(Project, journey.project_id) if journey.project_id else None
    version = db.get(Version, journey.version_id) if journey.version_id else None
    if version is None and project is not None and state in ("founded", "added"):
        since = idea.concluded_at if idea is not None and idea.concluded_at else journey.created_at
        query = select(Version).where(Version.project_id == project.id).order_by(Version.created_at)
        if journey.kind == KIND_CHANGE_APP:
            query = query.where(Version.created_at >= since)
        version = db.execute(query.limit(1)).scalar_one_or_none()
        if version is not None:
            journey.version_id = version.id
    db.flush()
    pipeline = (
        db.execute(select(PipelineState).where(PipelineState.version_id == version.id)).scalar_one_or_none()
        if version is not None
        else None
    )
    events = _ok_events(db, project.id, version.version_number) if project is not None and version is not None else []
    built = version is not None and (
        version.status in ("done", "released") or (pipeline is not None and pipeline.current_stage == "done")
    )
    uat_missing, prod_missing = _missing(db, project) if project is not None and built else ((), ())
    return Facts(
        kind=journey.kind,
        idea_id=idea.id if idea is not None else None,
        idea_title=conversation.title if conversation is not None else None,
        idea_state=state,
        project_slug=project.slug if project is not None else None,
        project_name=project.name if project is not None else None,
        version_id=version.id if version is not None else None,
        version_number=version.version_number if version is not None else None,
        version_status=version.status if version is not None else None,
        stage=pipeline.current_stage if pipeline is not None else None,
        build_status=pipeline.status if pipeline is not None else None,
        uat_deployed=any(e.environment == "uat" and e.event_type == "deploy" for e in events),
        accepted=any(e.event_type == "accept" for e in events),
        prod_deployed=any(e.environment == "prod" and e.event_type == "deploy" for e in events),
        uat_missing=uat_missing,
        prod_missing=prod_missing,
    )


def _missing(db: Session, project: Project) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """DEV-584/585 — what the project's customers lack before a deploy to UAT and to PROD, as the matrix reads it."""
    from backend.services import claude_agent, deploy_readiness, env_contract

    tree = claude_agent.PROJECTS_ROOT / project.slug
    contract = env_contract.for_project(tree)
    legacy_admin = env_contract.declares_legacy_admin(tree)
    customers = db.execute(select(Customer).where(Customer.project_id == project.id)).scalars().all()
    said: dict[str, list[str]] = {"uat": [], "prod": []}
    for environment, sentences in said.items():
        for customer in customers:
            readiness = deploy_readiness.of_customer(db, contract, customer, environment, legacy_admin=legacy_admin)
            sentences.extend(
                deploy_readiness.sentences(readiness, app=project.name, customer=customer.name, environment=environment)
            )
    return tuple(said["uat"]), tuple(said["prod"])


def view_of(db: Session, journey: Journey) -> View:
    """The journey as it stands now; a journey that reached PROD is marked finished."""
    view = derive(facts_of(db, journey))
    if view.finished and journey.finished_at is None:
        journey.finished_at = datetime.now(timezone.utc)
        db.flush()
    return view
