"""DEV-538 — Sprievodca in the cockpit: a journey from the idea to PROD, the step it stands on read from the records.

Director 28.11.2026: „…myšlienku Sprievodca čo sme urobili do našich aplikácii by sme uplatnili aj v kokpite“ — a new
application (Nápady with the Projektant, the application founded, Riadiace centrum, UAT) and a change of one (Nápady,
Nová verzia, Riadiace centrum, UAT); on the proposal to lead all the way to PROD: „Súhlasím, je to vynikajúci nápad.“

A journey stores only its links (idea, project, version). Which step it stands on, the sentence what to do and the
screen to open are derived here from the cockpit's own records every time — the idea's state, the version's build
(phase and whose turn), the deploys and the acceptance — so the journey says what really happened. The person always
clicks; the cockpit only says where and opens the screen.

DEV-1331 — the Sprievodca is the only way from the founding of a version to PROD, no longer a choice: every version has
its journey, made with it (:func:`ensure_for_version`) and ended with it — in PROD, or cancelled with the version. After
the acceptance it leads through the order of the deploys to PROD (:mod:`backend.services.prod_order`), the deploy and
the checks tried at the deploy. Director 01.01.2027: „…skúsme to riešiť tak, že sprievodca nebude alternatívna voľba ale
jediná cesta od založenia verzie až do PROD.“
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import authz
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.idea import Idea
from backend.db.models.journeys import KIND_CHANGE_APP, KIND_NEW_APP, KINDS, Journey
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.uat_check import UatCheck
from backend.db.models.versions import Version
from backend.services import action_labels, prod_order, uat_next_step

NEW_APP_STEPS: tuple[tuple[str, str], ...] = (
    ("napad", "Projektant"),
    ("aplikacia", "Projekt"),
    ("priprava", "Príprava"),
    ("navrh", "Návrh"),
    ("vizual", "Vizuál"),
    ("programovanie", "Programovanie"),
    ("verifikacia", "Verifikácia"),
    ("uat", "UAT"),
    # DEV-1331 — after the acceptance: what must be in PROD before the version, the deploy, the checks tried at it.
    ("poradie", "Poradie nasadení"),
    ("prod", "PROD"),
    ("skusky", "Skúšky pri nasadení"),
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
PROJECT_NOT_YOURS = "Projekt patrí inému kontu — cestu jeho úpravy začať nemôžeš."
#: DEV-1331 — the journey of a version ends with it: in PROD, or when the version is cancelled.
ENDS_WITH_VERSION = (
    "Cesta verzie sa nedá zrušiť — skončí s verziou: keď je verzia v PROD, alebo keď verziu zrušíš na jej stránke."
)
VERSION_HAS_JOURNEY = "Verzia už má svoju cestu Sprievodcu — pokračuj v nej."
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
    #: DEV-1331 — the order of the deploys to PROD at each customer that accepted the version (:mod:`prod_order`).
    prod_orders: tuple[prod_order.Order, ...] = ()
    #: DEV-1331 — a newer version of the project is in PROD: this one never gets there (DEV-420), its journey ends.
    prod_newer: Optional[str] = None
    #: DEV-727 — the changes of the version's guide tried only at the moment of its deploy to PROD, and, once it is
    #: there, those whose result is not recorded yet at a customer that got it.
    at_deploy: tuple[str, ...] = ()
    at_deploy_open: tuple[str, ...] = ()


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


def _where(
    facts: Facts, uat: Optional[uat_next_step.Standing] = None
) -> tuple[str, str, Optional[str], Optional[Target]]:
    """``(step key, sentence, whose turn, screen)`` for the work as the records have it."""
    # DEV-1331: a journey made with its version has no talk with Projektant — the version is where it stands.
    if facts.version_id is not None:
        return _where_the_version_is(facts, uat)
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
    if new:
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
    return (
        "nova_verzia",
        f"Založ novú verziu aplikácie {facts.project_name} — tiket z rozhovoru s Projektantom do nej zaradím sám.",
        WAITS_MANAZER,
        _pinned(facts, f"/projects/{facts.project_slug}/versions/new", "Otvoriť Novú verziu"),
    )


def _where_the_version_is(
    facts: Facts, uat: Optional[uat_next_step.Standing] = None
) -> tuple[str, str, Optional[str], Optional[Target]]:
    """``(step key, sentence, whose turn, screen)`` of a journey with its version, from its build to PROD."""
    if facts.prod_newer is not None and not facts.prod_deployed:
        return (
            "",
            f"V PROD beží novšia verzia {facts.prod_newer} — verzia {facts.version_number} tam už nepôjde, cesta sa "
            "končí.",
            None,
            None,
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
        if uat is not None:
            # DEV-1331: after Tester UAT every card that did not pass is in its group — one sentence, one first step.
            sentence, idle = uat_next_step.standing_sentence(uat)
            return "uat", sentence, WAITS_AGENT if idle else WAITS_MANAZER, _pinned(facts, "/uat", "Otvoriť UAT")
        return (
            "uat",
            "Na záložke UAT spusti Testera UAT — vyskúša karty verzie sám; karty „Pre človeka“ vyskúšaj podľa ich "
            "popisu a keď všetko funguje, verziu akceptuj.",
            WAITS_MANAZER,
            _pinned(facts, "/uat", "Otvoriť UAT"),
        )
    return _after_acceptance(facts)


#: DEV-727 — what the PROD page offers of the changes tried at the deploy, said before the click.
AT_DEPLOY_BEFORE = (
    "Na stránke PROD pozri „Skúšky pri nasadení“ — čo návod chce „pred nasadením“, urob skôr, než stlačíš „Nasadiť“."
)


def _after_acceptance(facts: Facts) -> tuple[str, str, Optional[str], Optional[Target]]:
    """DEV-1331 — from the acceptance to „Hotovo“: the order of the deploys to PROD (what must be there first), the
    deploy with the installations it makes deploy again, the changes tried at the deploy."""
    orders = facts.prod_orders
    if not facts.prod_deployed:
        waiting = [order for order in orders if not order.ready]
        if orders and len(waiting) == len(orders):
            order = waiting[0]
            return "poradie", order.sentence, WAITS_MANAZER, _step_target(order.next_step)
        said = ["Verzia je akceptovaná — nasaď ju do PROD."]
        if facts.prod_missing:
            said = ["Verzia je akceptovaná — pred nasadením do PROD:", *facts.prod_missing]
        going = next((order for order in orders if order.ready), None)
        if going is not None and len(going.steps) > 1:
            said.append(going.sentence)
        if facts.at_deploy:
            said.append(AT_DEPLOY_BEFORE)
        return "prod", " ".join(said), WAITS_MANAZER, _pinned(facts, "/prod", "Otvoriť PROD")
    # The installations in PROD whose link to this version's app is empty — deployed before it came there.
    again = [s for order in orders for s in order.steps if s.kind == prod_order.AGAIN and s.cause == facts.project_slug]
    if again:
        step = again[0]
        return (
            "prod",
            f"Verzia {facts.version_number} je v PROD — teraz nasaď znova {step.name} {step.version} u zákazníka "
            f"{step.customer}: prepojenie na {facts.project_name} doplní NEX Studio Visual len pri nasadení.",
            WAITS_MANAZER,
            _step_target(step),
        )
    if facts.at_deploy_open:
        return (
            "skusky",
            "Verzia je v PROD — na stránke PROD v časti „Skúšky pri nasadení“ over zmeny, ktoré sa dajú vyskúšať len "
            "pri nasadení, a zapíš výsledok: " + ", ".join(f"„{title}“" for title in facts.at_deploy_open) + ".",
            WAITS_MANAZER,
            _pinned(facts, "/prod", "Otvoriť PROD"),
        )
    return "", f"Hotovo — verzia {facts.version_number} je v PROD.", None, None


def _step_target(step: prod_order.Step) -> Target:
    """The screen a step of the order is done on — the PROD page of its app, or its UAT page to accept it first."""
    if step.kind == prod_order.MISSING:
        return Target(path="/uat", label=f"Otvoriť UAT {step.name}", project_slug=step.app, project_name=step.name)
    return Target(path="/prod", label=f"Otvoriť PROD {step.name}", project_slug=step.app, project_name=step.name)


def derive(facts: Facts, uat_triage: Optional[uat_next_step.Standing] = None) -> View:
    """Pure: the journey's steps, the one it stands on, the sentence what to do and the screen to open.

    *uat_triage* — DEV-1331: where the acceptance stands at the customer the UAT step leads to (:func:`uat_standing`):
    no run of Tester UAT yet, one at work, or every card that did not pass sorted into its group; the UAT step says it
    in one sentence with the first step (:func:`backend.services.uat_next_step.standing_sentence`). ``None`` — no
    customer's UAT runs the version, the UAT step says what it always said."""
    labels = _labels(facts.kind)
    key, sentence, waits, target = _where(facts, uat_triage)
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
        # DEV-1331: the journey made with a project's first version is named by the project.
        title = facts.project_name or "Nový projekt"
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
        # DEV-1331: a journey of a project is read by the project's rights — only its owner or the admin starts one.
        if not authz.is_owner_or_admin(user, authz.project_owner_id(project)):
            raise JourneyRefused(PROJECT_NOT_YOURS)
    journey = Journey(user_id=user.id, kind=kind, project_id=project_id if kind == KIND_CHANGE_APP else None)
    db.add(journey)
    db.flush()
    return journey


def may_see(db: Session, user: User, journey: Journey) -> bool:
    """DEV-1331 — a journey of a project is the project's: its owner and the admin see it, as every other thing of the
    project (:mod:`backend.core.authz`), whoever it was made for. A journey before its project (a talk with Projektant
    about a new application) is its person's."""
    project = db.get(Project, journey.project_id) if journey.project_id else None
    if project is None:
        return journey.user_id == user.id
    return authz.is_owner_or_admin(user, authz.project_owner_id(project))


def get_for(db: Session, user: User, journey_id: UUID) -> Journey:
    journey = db.get(Journey, journey_id)
    if journey is None or not may_see(db, user, journey):
        raise JourneyRefused(NOT_YOURS)
    return journey


def journey_for_version(db: Session, version_id: UUID) -> Optional[Journey]:
    """DEV-1331 — the version's journey (one at most, ``ux_journeys_version``); ``None`` only for a version that was in
    PROD before every version had one. The caller checks the project's rights (``authz.assert_version_access``)."""
    return db.execute(select(Journey).where(Journey.version_id == version_id)).scalar_one_or_none()


def open_of(db: Session, user: User) -> list[Journey]:
    """The person's journeys under way, the newest first. DEV-1331: not of a project that is not worked on (archived or
    paused, DEV-703/738) — every version there has its journey, and none of them waits on anybody."""
    from backend.services import project_archive  # the archive reads the deploys — asked only here

    return list(
        db.execute(
            select(Journey)
            .outerjoin(Project, Project.id == Journey.project_id)
            .where(Journey.user_id == user.id, Journey.finished_at.is_(None), Journey.cancelled_at.is_(None))
            .where(Journey.project_id.is_(None) | project_archive.worked_on())
            .order_by(Journey.created_at.desc())
        ).scalars()
    )


def ensure_for_version(db: Session, version: Version) -> Journey:
    """DEV-1331 — the journey of a version just founded, from every way a version is founded (``version.create``).

    The journey waiting for this version takes it: a journey under way on the project with no version yet, whose talk
    with Projektant ended in the project — „Založ novú verziu …“ is its step. Otherwise the version gets a journey of
    its own, the project owner's: of a new application for the project's first version, of a change for any later one.
    """
    found = journey_for_version(db, version.id)
    if found is not None:
        return found
    waiting = db.execute(
        select(Journey)
        .join(Idea, Idea.id == Journey.idea_id)
        .where(
            Journey.project_id == version.project_id,
            Journey.version_id.is_(None),
            Journey.finished_at.is_(None),
            Journey.cancelled_at.is_(None),
            Idea.outcome_project_id == version.project_id,
            Idea.deleted_at.is_(None),
        )
        .order_by(Journey.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if waiting is not None:
        waiting.version_id = version.id
        db.flush()
        return waiting
    project = db.get(Project, version.project_id)
    earlier = db.execute(
        select(Version.id).where(Version.project_id == version.project_id, Version.id != version.id).limit(1)
    ).first()
    journey = Journey(
        user_id=authz.project_owner_id(project),
        kind=KIND_CHANGE_APP if earlier is not None else KIND_NEW_APP,
        project_id=version.project_id,
        version_id=version.id,
    )
    db.add(journey)
    db.flush()
    return journey


def _take_version(db: Session, journey: Journey, version: Version) -> bool:
    """The journey takes the version it led to. The journey the version was founded with gives way when it carries no
    talk with Projektant — it held only the version, which this journey now leads. ``False`` when another journey with
    its own talk holds the version."""
    holder = journey_for_version(db, version.id)
    if holder is not None and holder.id != journey.id:
        if holder.idea_id is not None:
            return False
        db.delete(holder)
        db.flush()  # the unique index: the holder lets go before this journey takes the version
    journey.project_id = version.project_id
    journey.version_id = version.id
    db.flush()
    return True


def end_with_version(db: Session, version_id: UUID) -> None:
    """DEV-1331 — the version is cancelled (``version_cancel``): its journey ends with it, as cancelled."""
    journey = journey_for_version(db, version_id)
    if journey is not None and journey.cancelled_at is None:
        journey.cancelled_at = datetime.now(timezone.utc)
        db.flush()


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
    if not _take_version(db, journey, version):
        raise JourneyRefused(VERSION_HAS_JOURNEY)


def cancel(db: Session, journey: Journey) -> None:
    """A journey before its version is cancelled by its person; DEV-1331 — the journey of a version ends only with the
    version (:data:`ENDS_WITH_VERSION`)."""
    if journey.version_id is not None:
        raise JourneyRefused(ENDS_WITH_VERSION)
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
        # DEV-1331: the version was founded with a journey of its own — this journey, with the talk, takes it over.
        if version is not None and not _take_version(db, journey, version):
            version = None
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
    accepted = any(e.event_type == "accept" for e in events)
    prod_deployed = any(e.environment == "prod" and e.event_type == "deploy" for e in events)
    later = _after_acceptance_facts(db, project, version, events) if accepted and project is not None else {}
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
        accepted=accepted,
        prod_deployed=prod_deployed,
        uat_missing=uat_missing,
        prod_missing=prod_missing,
        prod_newer=_newer_in_prod(db, project, version) if project and version and not prod_deployed else None,
        **later,
    )


def _newer_in_prod(db: Session, project: Project, version: Version) -> Optional[str]:
    """DEV-1331 — the newest version of the project deployed to PROD when it is newer than *version*, else ``None``."""
    from backend.services.version import number_order_key

    numbers = db.execute(
        select(DeployEvent.version_number).where(
            DeployEvent.project_id == project.id,
            DeployEvent.environment == "prod",
            DeployEvent.event_type == "deploy",
            DeployEvent.status == "ok",
        )
    ).scalars()
    newest = max(numbers, key=number_order_key, default=None)
    mine = number_order_key(version.version_number)
    return newest if newest is not None and number_order_key(newest) > mine else None


def _after_acceptance_facts(db: Session, project: Project, version: Version, events: list[DeployEvent]) -> dict:
    """DEV-1331 — what the steps after the acceptance read: the order of the deploys to PROD at each customer that
    accepted the version, and (DEV-727) its changes tried at the deploy — open while a customer that got the version in
    PROD has no result of one."""
    from backend.services import claude_agent, delivery_statement, uat_guide

    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, version, repo)
    found = uat_guide.for_commit(repo, version.version_number, sha)
    at_deploy = tuple(s.title for s in found.guide.sections if s.at_deploy) if found.source == uat_guide.GUIDE else ()
    in_prod = {e.customer_id for e in events if e.environment == "prod" and e.event_type == "deploy"}
    recorded = set(
        db.execute(
            select(UatCheck.customer_id, UatCheck.item).where(
                UatCheck.version_id == version.id, UatCheck.customer_id.in_(in_prod)
            )
        ).all()
    )
    at_deploy_open = tuple(
        title for title in at_deploy if in_prod and any((customer, title) not in recorded for customer in in_prod)
    )
    moved, moved_open = _moved_to_prod(db, version, events)
    return {
        "prod_orders": prod_order.orders_of(db, project, version),
        "at_deploy": at_deploy + tuple(title for title in moved if title not in at_deploy),
        "at_deploy_open": at_deploy_open + tuple(title for title in moved_open if title not in at_deploy_open),
    }


def _moved_to_prod(db: Session, version: Version, events: list[DeployEvent]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """DEV-1331 — the cards marked „Vyskúša sa v PROD“ at a customer that accepted the version — of the version or an
    earlier one its acceptance carried —, and of them those still without a result („Funguje“ or „Nefunguje“) at a
    customer that got the version in PROD."""
    from backend.db.models.uat_check import BROKEN, TESTED
    from backend.db.models.uat_prod_move import UatProdMove
    from backend.services.version import number_order_key

    accepted = {e.customer_id for e in events if e.event_type == "accept"}
    if not accepted:
        return (), ()
    in_prod = {e.customer_id for e in events if e.environment == "prod" and e.event_type == "deploy"}
    mine = number_order_key(version.version_number)
    rows = [
        (move, number)
        for move, number in db.execute(
            select(UatProdMove, Version.version_number)
            .join(Version, Version.id == UatProdMove.version_id)
            .where(Version.project_id == version.project_id, UatProdMove.customer_id.in_(accepted))
            .order_by(UatProdMove.created_at, UatProdMove.id)
        ).all()
        if number_order_key(number) <= mine
    ]
    results = set(
        db.execute(
            select(UatCheck.customer_id, UatCheck.version_id, UatCheck.item).where(
                UatCheck.customer_id.in_(in_prod), UatCheck.status.in_((TESTED, BROKEN))
            )
        ).all()
    )
    moved = tuple(dict.fromkeys(move.item for move, _number in rows))
    still = tuple(
        dict.fromkeys(
            move.item
            for move, _number in rows
            if move.customer_id in in_prod and (move.customer_id, move.version_id, move.item) not in results
        )
    )
    return moved, still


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


def uat_standing(db: Session, facts: Facts) -> Optional[uat_next_step.Standing]:
    """DEV-1331 — where the acceptance stands at the customer the UAT step leads to, for a version in UAT that no
    customer accepted yet: of the project's customers whose UAT runs the version itself — its acceptance is the
    version's —, the first in the order of the UAT page (newest customer first, as its matrix lists them; the page opens
    the first not accepted). ``None`` when no customer's UAT runs it."""
    from backend.services import deploy, uat_card_decisions  # the sorting reads the deploys and the runs — asked here

    if facts.version_id is None or not facts.uat_deployed or facts.accepted or not facts.version_number:
        return None
    version = db.get(Version, facts.version_id)
    project = db.get(Project, version.project_id) if version is not None else None
    if project is None:
        return None
    customers = db.execute(
        select(Customer).where(Customer.project_id == project.id).order_by(Customer.created_at.desc())
    ).scalars()
    customer = next((c for c in customers if deploy.current_version(db, c.id, "uat") == version.version_number), None)
    if customer is None:
        return None
    found = uat_card_decisions.after_tester(db, customer, project, version.version_number)
    return uat_card_decisions.standing_of(found, customer.name) if found is not None else None


def view_of(db: Session, journey: Journey) -> View:
    """The journey as it stands now; a journey that reached PROD is marked finished."""
    facts = facts_of(db, journey)
    view = derive(facts, uat_standing(db, facts))
    if view.finished and journey.finished_at is None:
        journey.finished_at = datetime.now(timezone.utc)
        db.flush()
    return view
