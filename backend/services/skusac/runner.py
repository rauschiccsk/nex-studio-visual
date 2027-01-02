"""A run of Tester UAT over a version's cards at one customer (DEV-980).

28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu … A každý projekt bude
testovať sám seba“. The Manažér starts a run on the UAT page; each card of the version's guide that can be tried now is
tried by its own short session of the agent (:mod:`.agent`) with a fresh fenced browser (:mod:`.browser`), signed in
with Tester's own accounts made for the run (:mod:`.accounts`). A card ends with its result and evidence
(:mod:`.tools`) — or, out of its time or steps, as unfinished with the reason; the run goes on with the next card and
stops after its own time. Akceptovať stays the Manažér's.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any, Callable, Collection, Mapping, Optional
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.core import authz
from backend.core.agent_env import agent_env
from backend.core.local_time import local_time
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import (
    FAILED,
    GOING,
    HUMAN,
    LIVE,
    PAUSED,
    PREPARATION_REASONS,
    QUEUED,
    REASON_COCKPIT,
    REASON_DATA,
    REASON_STOPPED,
    REASON_TESTER,
    REASON_TIME,
    RUNNING,
    STOPPED,
    UNFINISHED,
    SkusacMailbox,
    SkusacResult,
    SkusacRun,
)
from backend.db.models.uat_check import (
    BROKEN,
    POSTPONED,
    TESTED,
    TICKET_BROKEN,
    TICKET_PREPARATION,
    UatCheck,
    UatTicket,
)
from backend.db.models.versions import Version
from backend.db.session import SessionLocal
from backend.services import (
    build_db,
    build_sandbox,
    claude_agent,
    cockpit_update,
    delivery_statement,
    deploy_progress,
    env_contract,
    knowledge_link,
    launch_pairing,
    plane_tickets,
    prepared_tickets,
    subscription_usage,
    system_setting,
    uat_bank,
    uat_card_decisions,
    uat_checks,
    uat_guide,
    uat_mail_server,
    uat_mailbox,
    uat_plane,
    uat_preparation_tickets,
    uat_provisioner,
    uat_tickets,
    unfixed_tickets,
    usage_ledger,
    vendor_report,
    version_tickets,
)
from backend.services.claude_agent import UsageMetadata, merge_usage
from backend.services.people import person_name
from backend.services.plane_gateway import PlaneError, PlaneNotFound
from backend.services.poradca.context import known_secret_values
from backend.services.poradca.mcp_server import McpServer
from backend.services.poradca.secrets_filter import SecretFilter
from backend.services.skusac import accounts, agent, app_settings, data_program, entry, fence, personal_state, tools
from backend.services.skusac.browser import (
    CHROMIUM,
    ENGINE_WORDS,
    BrowserUnavailable,
    FencedBrowser,
    Guard,
    engine_for,
)
from backend.services.uat_triage import RULE_TESTER_LIMIT

logger = logging.getLogger(__name__)

CHARTER = Path(__file__).resolve().parents[3] / "templates" / "skusac-charter.md"
#: How many of the latest steps a run keeps for the Manažér to follow it.
STEPS_KEPT = 300
_STREAM_LINE_LIMIT = 16 * 1024 * 1024

ALREADY_RUNNING = "Tester už túto verziu u zákazníka skúša — počkaj na koniec, alebo ho zastav."
#: DEV-1112 — why a waiting run does not start yet, said beside it in the list of runs and on the UAT page: a run asked
#: for where one it may not go beside goes is not refused, it waits for it (Director 30.12.2026: „Súhlasím, aby do
#: tohto tiketu patrilo aj to, že beh u zákazníka…“). DEV-1126 — it waits only for a run at the same installation of the
#: same project, or of a project one of the two depends on there (:func:`meets`); the sentence names the run and why.
#: The Director 30.12.2026: „Takto je to komplikované, neprehľadné a mätúce.“ ``{blocker}`` — „NEX Knowledge 1.6.2“,
#: ``{tried}`` — the app the waiting run tries.
#: DEV-1126 — why a run meets another project at its installation (:func:`meets`): another version of the same app (its
#: Tester accounts are the same, :func:`accounts.for_project`), the customer's NEX Manager every run signs in through,
#: an app it links to in its contract, NEX Knowledge it reads.
SAME_APP = "same"
MEETS_MANAGER = "manager"
MEETS_LINK = "link"
MEETS_KNOWLEDGE = "knowledge"
#: ``(why, the waiting run is the one that depends on the run going)``: the sentence.
WAITS_FOR_RUN = {
    (SAME_APP, True): "čaká — beží {blocker}, tá istá aplikácia",
    (MEETS_MANAGER, True): "čaká — beží {blocker}, cez ktorú sa {tried} prihlasuje",
    (MEETS_MANAGER, False): "čaká — beží {blocker}, ktorá sa prihlasuje cez {tried}",
    (MEETS_LINK, True): "čaká — beží {blocker}, na ktorú sa {tried} pripája",
    (MEETS_LINK, False): "čaká — beží {blocker}, ktorá sa pripája na {tried}",
    (MEETS_KNOWLEDGE, True): "čaká — beží {blocker}, z ktorej {tried} číta",
    (MEETS_KNOWLEDGE, False): "čaká — beží {blocker}, ktorá číta z {tried}",
}
#: DEV-1112 — the run waited for is of a project the person has no access to: neither it nor why is named.
WAITS_FOR_CUSTOMER = "čaká na {customer} — beží {what}"
#: DEV-1112 — every place of the setting „Tester UAT — behy naraz“ is taken.
WAITS_FOR_PLACE = "čaká na voľné miesto ({taken} z {limit})"
#: DEV-1113 — the project the run tries, or one it depends on there (:func:`depends_on`), is being deployed to the
#: customer's UAT: the run would meet an app that restarts.
WAITS_FOR_DEPLOY = "čaká na {customer} — nasadzuje sa tam {project}"
#: DEV-1112 — an update of NEX Studio Visual is announced (DEV-998): a run started now would be cut off, a waiting one
#: outlives the restart and waits on.
WAITS_FOR_UPDATE = "čaká na koniec aktualizácie NEX Studio Visual"
#: DEV-1112 — first in the queue and meeting no run going (DEV-1126, :func:`meets`): the queue lets it in at its
#: next look.
STARTS_NOW = "spúšťa sa"
#: DEV-1112 — a run of a project the person has no access to: neither the project nor the customer is named.
OTHER_PROJECT = "beh iného projektu"
#: DEV-1112 — the admin's order named other runs than those waiting now (one started or was stopped meanwhile).
QUEUE_CHANGED = "Rad sa medzitým zmenil — poradie ostalo, aké bolo. Pozri zoznam znova a posuň beh ešte raz."
#: DEV-1113 — a deploy that would restart the UAT installation a run tries, or an app it depends on there
#: (:func:`depends_on`). Director 30.12.2026: „Netreba nič prerušiť, úplne stačí ak tlačidlo nebude aktívne, pokiaľ by
#: prerušil nejakú prácu.“
DEPLOY_WOULD_INTERRUPT = "Teraz sa nedá — Tester UAT práve skúša {what} u {customer}{card}; nasadenie by ho prerušilo."
DEPLOY_WOULD_INTERRUPT_OTHER = (
    "Teraz sa nedá — u {customer} práve skúša Tester UAT beh iného projektu; nasadenie by ho prerušilo."
)
#: DEV-998 — an announced update restarts the backend, which would cut a run off before its first card.
UPDATING = "NEX Studio Visual sa o chvíľu aktualizuje — Testera spusti, keď sa aktualizácia skončí."
#: DEV-999 — the setting in Nastavenia: how many runs go at once in the whole NEX Studio Visual.
MAX_RUNS_KEY = "skusac_max_runs"
NO_GUIDE = (
    "Verzia {version} nemá karty skúšky (UAT_SKUSKA.md overeného commitu) — Tester skúša len karty; zmeny z poznámok k "
    "vydaniu vyskúša človek."
)
NOTHING_NOW = "Žiadnu kartu verzie {version} sa teraz vyskúšať nedá — každá čaká; dôvod je pri karte."
INTERRUPTED = "Beh prerušil reštart NEX Studio Visual — výsledky kariet, ktoré stihol, ostávajú; spusti ho znovu."
RUN_OUT_OF_TIME = "Beh prekročil strop {minutes} minút — karta sa už neskúšala."
CARD_OUT_OF_TIME = "Karta prekročila strop {minutes} minút — Tester ju nedokončil."
NO_RESULT = "Tester skončil bez výsledku karty."
STOPPED_CARD = "Beh zastavil Manažér počas tejto karty."
#: DEV-1112 — a run let into the queue whose record no longer waits there.
GONE_FROM_QUEUE = "beh už v rade nečaká."
#: DEV-1088 — a card put off that the run could not come back to.
LATER_OUT_OF_TIME = (
    "Na odloženú kartu by beh musel čakať dlhšie, než je jeho strop {minutes} minút — Tester ju nedokončil."
)
LATER_LEFT = "Beh skončil skôr, než sa Tester k odloženej karte vrátil."
LATER_INTERRUPTED = (
    " Karta „{card}“ čakala na neskoršiu kontrolu — nastavenia aplikácie, ktoré zmenila, ostali zmenené: {labels}; "
    "skontroluj ich v Nastaveniach aplikácie."
)
#: DEV-981 — why a broken card has no ticket.
NO_MANAZER = "Tiket nie je — beh už nemá Manažéra, v mene ktorého by sa založil."
TICKET_FAILED = "Tiket sa nepodarilo založiť — založ ho z karty na stránke UAT."
#: DEV-1067 — the one ticket of a run that could not get into the app: kept under this name beside the cards' tickets,
#: never a card of the guide, so no card's record can close it — a run that gets in does (:func:`_entry_open`).
ENTRY_ITEM = "Vstup Testera do aplikácie"
ENTRY_TICKET_TITLE = "Tester sa do aplikácie nedostane — UAT {customer}, verzia {version}"
ENTRY_TICKET_TEXT = (
    "Tester UAT sa do aplikácie nedostal tak, ako sa do nej dostane človek.\n\n{sentence}\n\n"
    "Keď sa do aplikácie dostane ďalší beh Testera, tiket sa uzavrie sám."
)
ENTRY_TICKET_SAID = "Tiket {identifier}."
ENTRY_TICKET_SEEN = "Tiket {identifier} je otvorený od predošlého behu."
ENTRY_WORKS = (
    "Cancelled",
    "Tester UAT sa do aplikácie u zákazníka {customer} vo verzii {version} dostal {when} — tiket je preto uzavretý.",
)
#: DEV-1385 — a card took Tester's person the way into the app and its administrator could not give it back: the
#: cards after it would all meet the locked door. Director 02.01.2027: „…nepíšme, že karta je pre človeka, ale niečo
#: také, že pre opravu v novej verzii.“ — it is Tester's to learn, so it goes to the vendor of NEX Studio Visual, not
#: to the Manažér as a closed door of the app.
TAKEN = (
    "Karta „{card}“ vzala Testerovi prístup ku kontu {username} — {why} Tester ho vrátiť nevedel; je to na opravu v "
    "novej verzii NEX Studio Visual. Ďalšie karty preto neskúšal."
)
#: DEV-1385 — a card that failed after it took Tester's person the way in: its failure is Tester's, not the app's.
TAKEN_IN_CARD = (
    "Karta vzala Testerovi prístup ku kontu {username} — {why} Tester ju preto zatiaľ vyskúšať nevie; je to na "
    "opravu v novej verzii NEX Studio Visual."
)
TAKEN_FAULT = "vzal svojmu kontu prístup a nevrátil ho"
#: DEV-1385 — the short turn in which Tester's administrator gives its person the way in back.
GIVE_BACK_CARD = "Návrat prístupu kontu Testera"
GIVE_BACK_TASK = (
    "## Návrat prístupu tvojmu kontu\n"
    "Tvoje konto `user` ({username}) sa do aplikácie nedostane: {why}\n{cause}\n\n"
    "Prihlás sa kontom `admin` a vráť kontu `user` prístup, aký potrebuje na karty — napríklad ho znova pridaj do "
    "skupiny, vedenia či roly, z ktorej ho karta vyradila, alebo ho schváľ (pravidlá, oddiel 1). Nič iné v aplikácii "
    "nemeň a údaje iných ľudí nechaj tak. Potom sa prihlás kontom `user` a over, že vojde.\n\n"
    "Výsledok zapíš nástrojom record_result: „vyskusane“, keď konto `user` vojde; inak „pre_cloveka“ s dôvodom "
    "„tester“ a v said napíš, čo si skúsil a čo aplikácia povedala."
)
GIVE_BACK_AFTER = "Prístup mu vzala karta „{card}“ — Tester o nej zapísal: {said}"
GIVE_BACK_BEFORE = "Prístup nemá už pred prvou kartou tohto behu."
#: A card that does not do what its version's guide says is a fault of the delivered code: the Director 10.10.2026 —
#: a fix of what the approved specification says is never billed („Áno, súhlasím s pravidlom pre opravy chýb“).
TICKET_WORK_KIND = "fix"

_RESULT_WORDS = {TESTED: "Vyskúšané", BROKEN: "Nefunguje", POSTPONED: "Odložené"}
_OUTCOME_WORDS = {
    TESTED: "Vyskúšané",
    BROKEN: "Nefunguje",
    "human": "Pre človeka",
    UNFINISHED: "Nedokončené",
}
#: A ticket of UAT in a card's history: its name, how an open one stands, and what closed it (DEV-1129: two kinds).
_TICKET_WORDS = {
    TICKET_BROKEN: ("Nefunguje v UAT", "nefunguje dodnes", "opravené"),
    TICKET_PREPARATION: ("Chýba príprava v UAT", "príprava chýba dodnes", "karta prešla"),
}


class SkusacRefused(ValueError):
    """A run that cannot start — said to the Manažér as it is."""


class EntryClosed(RuntimeError):
    """DEV-1067 — Tester cannot get into the app; the run ends with this one sentence (:data:`entry.CLOSED`).
    ``usage``: what the card that met the closed door spent — the run still counts it."""

    def __init__(self, sentence: str, usage: Optional[UsageMetadata] = None) -> None:
        super().__init__(sentence)
        self.usage = usage


class AccessTaken(RuntimeError):
    """DEV-1385 — a card took Tester's person the way in and it did not come back; the run ends with this sentence
    (:data:`TAKEN`) and the fault goes to the vendor. ``usage``: what the card and the turn after it spent."""

    def __init__(self, sentence: str, card: str, said: str, usage: Optional[UsageMetadata] = None) -> None:
        super().__init__(sentence)
        self.card, self.said, self.usage = card, said, usage


@dataclass(frozen=True)
class _Lost:
    """DEV-1385 — Tester's person is locked out of the app (:class:`entry.Locked`): after the card ``card`` (what
    Tester wrote of it: ``said``), or before the first card (``card`` is ``None``)."""

    locked: entry.Locked
    card: Optional[str] = None
    said: str = ""


@dataclass
class _Live:
    task: Optional[asyncio.Task] = None
    stop: bool = False
    container: Optional[str] = None
    #: DEV-1333 — the run waits out an update at a card's boundary: a restart that ends this process meanwhile leaves
    #: it paused for the next backend, not stopped.
    paused: bool = False


_live: dict[UUID, _Live] = {}


def max_runs() -> int:
    """DEV-999 — how many runs may go at once now: the setting „Tester UAT — behy naraz“, at least one."""
    with SessionLocal() as db:
        return max(1, system_setting.get_int(db, MAX_RUNS_KEY))


@dataclass(frozen=True)
class Seat:
    """DEV-1112 — a live run as the queue reads it: the customer's UAT installation (its folder, :func:`_installation`)
    and the project it tries; DEV-1113 — the projects of the customer the run meets besides it, DEV-1126 — with why it
    meets each (:func:`depends_on`)."""

    run_id: UUID
    installation: str
    project_slug: str
    needs: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Wait:
    """DEV-1112 — why a waiting run does not start now: ``place`` (every place is taken), ``customer`` (the run
    *blocker* goes at its installation and the two may not go together — DEV-1126: *why* (:func:`meets`), and whether
    the waiting run is the one that *depends* on it), ``deploy`` (*project_slug* is being deployed there, DEV-1113) or
    ``update`` (an update of NEX Studio Visual is announced)."""

    kind: str
    blocker: Optional[UUID] = None
    project_slug: Optional[str] = None
    why: Optional[str] = None
    depends: bool = True


def meets(seat: Seat, other: Seat) -> Optional[tuple[str, bool]]:
    """DEV-1126 — why the run of *seat* may not go beside the run of *other*, and whether *seat*'s is the one that
    depends on the other; ``None`` when the two go together. The Director 30.12.2026: „Čo treba spraviť aby bolo možné
    paralelne testovať rôzne aplikácie pre tú istú firmu?“ — „súhlaím“ to: each run has its own Tester accounts
    (:func:`accounts.for_project`), and a run waits only for a run at the same installation of the same project (whose
    accounts are its own), or of a project one of the two depends on there (:func:`depends_on`): the cards of the one
    change what the other's cards use. The customer's NEX Manager is one every run depends on — a run
    of it goes alone at its installation."""
    if seat.installation != other.installation:
        return None
    if seat.project_slug == other.project_slug:
        return SAME_APP, True
    if other.project_slug in seat.needs:
        return seat.needs[other.project_slug], True
    if seat.project_slug in other.needs:
        return other.needs[seat.project_slug], False
    return None


def plan(
    going: list[Seat],
    waiting: list[Seat],
    limit: int,
    deploying: Callable[[Seat], Optional[str]],
    updating: bool = False,
) -> dict[UUID, Optional[Wait]]:
    """DEV-1112 — which waiting runs start now (``None``) and why each other one waits; *waiting* in the queue's
    order. The first waiting run in order that meets no run going (:func:`meets`, DEV-1126 — other apps of a customer
    go together) goes, as many as *limit* leaves places for; a run waiting for another does not hold back one behind
    it. DEV-1113 — nor does a run go while *deploying* says that its project, or one it depends on there, is being
    deployed at its installation.
    """
    busy = list(going)
    places = limit - len(going)
    out: dict[UUID, Optional[Wait]] = {}
    for seat in waiting:
        met = next(((other, why) for other in busy if (why := meets(seat, other)) is not None), None)
        if updating:
            out[seat.run_id] = Wait("update")
        elif met is not None:
            other, (why, depends) = met
            out[seat.run_id] = Wait("customer", blocker=other.run_id, why=why, depends=depends)
        elif (deployed := deploying(seat)) is not None:
            out[seat.run_id] = Wait("deploy", project_slug=deployed)
        elif places <= 0:
            out[seat.run_id] = Wait("place")
        else:
            out[seat.run_id] = None
            busy.append(seat)
            places -= 1
    return out


def deploying(seat: Seat) -> Optional[str]:
    """DEV-1113 — the project being deployed now to the seat's UAT installation that its run would meet: the project it
    tries, or one it depends on there (:attr:`Seat.needs`); ``None`` when none is. Read from the deploys' record of this
    process (:mod:`deploy_progress`), without waiting."""
    for slug in (seat.project_slug, *sorted(set(seat.needs) - {seat.project_slug})):
        folder = uat_provisioner.instance_dir_for(
            environment="uat", customer_slug=seat.installation, full_project_slug=slug
        )
        if deploy_progress.bezi(folder):
            return slug
    return None


def depends_on(db: Session, customer: Customer, project: Project, version: Version) -> dict[str, str]:
    """DEV-1113 — the projects of the customer's UAT a run of *version* of *project* there meets besides the app itself;
    DEV-1126 — each with why (:data:`MEETS_MANAGER`, :data:`MEETS_LINK`, :data:`MEETS_KNOWLEDGE`), which the queue says
    beside a run that waits (:data:`WAITS_FOR_RUN`).
    The Director: „Netreba nič prerušiť, úplne stačí ak tlačidlo nebude aktívne, pokiaľ by prerušil nejakú prácu.“ — a
    deploy of one of them would restart what the run's card is using. Read from what the cockpit knows of the links
    between the apps, never from names of apps:

    * the customer's NEX Manager, which every run signs in through;
    * the apps the tried version links to in its contract — ``# @app-url: <project>``, ``# @app-secret: <project>``
      (DEV-585, the links the provisioner fills from those apps' installations), as the version's commit has them;
    * NEX Knowledge when the installation reads it — the address the cockpit writes into it and checks after a deploy
      (:func:`knowledge_link.reads`, :data:`uat_provisioner.KNOWLEDGE_PROJECT`).

    The closest reason wins: an app that also links to the customer's NEX Manager signs in through it.
    """
    found = dict.fromkeys(sorted(_linked(db, project, version)), MEETS_LINK)
    if knowledge_link.reads(_app_dir(customer, project) / "docker-compose.yml"):
        found[uat_provisioner.KNOWLEDGE_PROJECT] = MEETS_KNOWLEDGE
    found[launch_pairing.MANAGER_PROJECT] = MEETS_MANAGER
    found.pop(project.slug, None)
    return found


#: DEV-1113 — the apps a commit's contract links to, by ``(repository, commit)``: a commit never changes, so it is read
#: from git once — the queue asks for every waiting run whenever it looks.
_LINKED_AT: dict[tuple[str, str], frozenset[str]] = {}


def _linked(db: Session, project: Project, version: Version) -> frozenset[str]:
    """The projects *version* links to in its contract (``@app-url`` / ``@app-secret``), as the commit it delivered has
    it (:func:`delivery_statement.delivered_commit` — the one its guide and its deploy come from); none when the version
    has no commit or no contract."""
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, version, repo)
    if not sha:
        return frozenset()
    key = (str(repo), sha)
    if key not in _LINKED_AT:
        text = uat_guide.read_at(repo, sha, env_contract.CONTRACT_FILE)
        if text is None:  # not in the commit, or git did not answer — asked again next time, never kept
            return frozenset()
        _LINKED_AT[key] = frozenset(link.project for link in env_contract.parse(text).app_links)
    return _LINKED_AT[key]


def _installation(customer: Customer) -> str:
    """DEV-1063 — the customer's UAT installation, by its folder ``/opt/uat/<customer>/``. The cockpit keeps a customer
    per project, but the customer's UAT is one installation for all of them (one folder and one NEX Manager, which every
    run signs in through) — DEV-1126: the runs there go together unless one meets another (:func:`meets`)."""
    from backend.services import deploy

    return deploy._customer_dir_slug(customer)


def _live_seats(
    db: Session, admitted: Collection[UUID], needs: bool = True
) -> tuple[list[tuple[SkusacRun, Seat]], list[tuple[SkusacRun, Seat]]]:
    """The live runs with their seats: those going (trying cards, paused for an update — DEV-1333, or let in by the
    queue and preparing — *admitted*) and those waiting, in the queue's order (:attr:`SkusacRun.queue_position`, then
    when they were asked for). Each seat carries what its run depends on (:func:`depends_on`) unless *needs* is false —
    DEV-1126: a going run's too, a run waits also for one that depends on it."""
    rows = db.execute(
        select(SkusacRun, Customer, Project, Version)
        .join(Customer, Customer.id == SkusacRun.customer_id)
        .join(Project, Project.id == Customer.project_id)
        .join(Version, Version.id == SkusacRun.version_id)
        .where(SkusacRun.status.in_(LIVE))
        .order_by(SkusacRun.queue_position.asc().nulls_last(), SkusacRun.created_at)
    ).all()
    going: list[tuple[SkusacRun, Seat]] = []
    waiting: list[tuple[SkusacRun, Seat]] = []
    for run, customer, project, version in rows:
        met = depends_on(db, customer, project, version) if needs else {}
        seat = Seat(run.id, _installation(customer), project.slug, met)
        (going if run.status in GOING or run.id in admitted else waiting).append((run, seat))
    return going, waiting


def _read_seats(admitted: Collection[UUID]) -> tuple[list[Seat], list[Seat]]:
    """The seats of the runs going and waiting (:func:`_live_seats`) — what the queue decides by."""
    with SessionLocal() as db:
        going, waiting = _live_seats(db, admitted)
        return [seat for _run, seat in going], [seat for _run, seat in waiting]


class _Gate:
    """DEV-999 — the runs going at once in the whole cockpit, at most :func:`max_runs`. Director 29.12.2026: „…musí to
    vedieť robiť paralelne ako sa robia aj ostatné úkoly.“ A change in Nastavenia applies without a restart, also to
    waiting runs.

    DEV-1112 — the waiting runs go in the queue's order, kept in the database (only the admin changes it): whenever a
    run ends, the order changes and every ``skusac_queue_recheck_seconds`` each waiting run looks again at :func:`plan`
    and goes when it starts now. The runs let in stay in :attr:`going` until they leave; a deploy asks them
    (:func:`trying_at`) on the same event loop, with no wait between its question and its start, and the queue reads the
    deploys' record with no wait between it and letting a run in — a run and a deploy never both start at one
    installation (DEV-1113).
    """

    def __init__(self) -> None:
        #: The runs let in, by their installation.
        self.going: dict[UUID, str] = {}
        self._cond: Optional[asyncio.Condition] = None

    @property
    def active(self) -> int:
        return len(self.going)

    def _condition(self) -> asyncio.Condition:
        if self._cond is None:
            self._cond = asyncio.Condition()
        return self._cond

    async def enter(self, run_id: UUID) -> None:
        cond = self._condition()
        async with cond:
            try:
                while True:
                    limit = await asyncio.to_thread(max_runs)
                    updating = await asyncio.to_thread(cockpit_update.announced)  # DEV-998, DEV-1333
                    going, queued = await asyncio.to_thread(_read_seats, self.going.copy())
                    seat = next((s for s in queued if s.run_id == run_id), None)
                    if seat is None:  # its record is gone, or no longer waits — nothing to let in
                        raise SkusacRefused(GONE_FROM_QUEUE)
                    # Nothing waits from here to letting the run in: the deploys' record is read now (DEV-1113).
                    if plan(going, queued, limit, deploying, updating)[run_id] is None:
                        self.going[run_id] = seat.installation
                        return
                    try:
                        await asyncio.wait_for(cond.wait(), timeout=settings.skusac_queue_recheck_seconds)
                    except asyncio.TimeoutError:
                        pass
            except asyncio.CancelledError:
                cond.notify_all()  # a run stopped while it waits leaves its turn to the runs behind it
                raise

    def admit(self, run_id: UUID, installation: str) -> None:
        """DEV-1333 — a run an update paused goes on in the place it held: the queue counted it as going all along."""
        self.going[run_id] = installation

    async def leave(self, run_id: UUID) -> None:
        cond = self._condition()
        async with cond:
            self.going.pop(run_id, None)
            cond.notify_all()

    async def poke(self) -> None:
        """DEV-1112 — the order changed: the waiting runs look again now."""
        cond = self._condition()
        async with cond:
            cond.notify_all()


_gate = _Gate()


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Cards:
    """What a run tries: the guide's cards that can be tried now, the verified commit and the project's repository."""

    sections: list[uat_guide.Section]
    sha: Optional[str]
    repo: Path
    #: DEV-995 — the version each card belongs to (by its title): the run's own, or the earlier version a card was
    #: carried from — its result is recorded there, with its ticket.
    origins: dict[str, UUID] = field(default_factory=dict)
    #: DEV-1064 — where each card's test set lies (by its title): the number and verified commit of the version whose
    #: guide the card was read from.
    files_at: dict[str, tuple[str, Optional[str]]] = field(default_factory=dict)

    def file_reader(self, title: str) -> Callable[[str], Optional[bytes]]:
        """The card's files for the upload tool — from the test set beside the guide the card came from."""
        number, sha = self.files_at[title]
        return partial(uat_guide.test_set_file, self.repo, number, sha)

    def test_set(self, title: str) -> Callable[[], dict[str, bytes]]:
        """DEV-1309 — the whole test set beside the guide the card came from, for its data program."""
        number, sha = self.files_at[title]
        return partial(uat_guide.test_set_files, self.repo, number, sha)


def cards_to_try(db: Session, customer: Customer, version: Version) -> Cards:
    """The cards of the version's guide (the verified commit's) that do not wait — not tried at the deployment, from a
    day ahead, replaced by a newer version, or for an app the customer's UAT does not run yet (one rule with the UAT
    page, :func:`uat_checks.carried_scope` and :func:`uat_checks.waiting_for`). DEV-1085 — nor a card a person marked
    „Vyskúšané“ (:func:`uat_checks.a_persons_green`, with the record the UAT page shows: :func:`uat_checks.progress`).

    Raises:
        SkusacRefused: the version has no guide.
    """
    project = db.get(Project, customer.project_id)
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, version, repo)
    found = uat_guide.for_commit(repo, version.version_number, sha, earlier=version.graduated_from)  # DEV-1336
    if found.source != uat_guide.GUIDE:
        raise SkusacRefused(NO_GUIDE.format(version=version.version_number))
    items, same, requires, waits, _since = uat_checks.carried_scope(db, customer.id, project, version, repo)
    waiting = {**waits, **uat_checks.waiting_for(db, customer.id, requires)}
    recorded = uat_checks.progress(db, customer.id, version, items, same).checks
    persons = {item for item, check in recorded.items() if uat_checks.a_persons_green(check)}
    postponed = set(
        db.execute(
            select(UatCheck.item).where(
                UatCheck.customer_id == customer.id, UatCheck.version_id == version.id, UatCheck.status == POSTPONED
            )
        ).scalars()
    )
    left = waiting.keys() | postponed | persons
    own = [s for s in found.guide.sections if s.title in items and s.title not in left]
    number = uat_guide.number_at(repo, sha, version.version_number, version.graduated_from)  # DEV-1336
    cards = Cards(
        own,
        sha,
        repo,
        {s.title: version.id for s in own},
        {s.title: (number, sha) for s in own},
    )
    for section, origin, origin_sha in _carried_cards(db, customer, project, version, repo, sha):
        # A card of the version itself with the same title is the same change — tried once, as the version's.
        if section.title not in cards.origins:
            cards.sections.append(section)
            cards.origins[section.title] = origin.id
            cards.files_at[section.title] = (
                uat_guide.number_at(repo, origin_sha, origin.version_number, origin.graduated_from),
                origin_sha,
            )
    return cards


def _carried_cards(
    db: Session, customer: Customer, project: Project, version: Version, repo: Path, in_uat: Optional[str] = None
) -> list[tuple[uat_guide.Section, Version, Optional[str]]]:
    """DEV-995 — the cards of the earlier versions the customer's UAT carries that are carried into *version* (not green
    when it came) and can be tried now — not waiting, not postponed since; the oldest version's first, each in its
    guide's order. The UAT page shows and numbers them so, after the version's own cards (one rule,
    :func:`uat_checks.progress` with ``carried_since``; ``cards`` in ``components/deploy/UatCards.tsx``).

    DEV-1307 — which cards are carried is read from the earlier version, as the UAT page reads it; what each says and
    the commit its test set is read at come from the code in UAT (*in_uat*, the verified commit of *version*): a later
    version fixes an earlier card's preparation in that card's own guide (31.12.2026, NEX Archive 0.2.3 and 0.2.4 put
    the preparation of two cards of 0.2.2 into 0.2.2's guide and test set, and Tester, reading 0.2.2's commit, never
    saw it). DEV-1325 — a card the code in UAT no longer has in that guide was removed by a later version and is not
    carried (:func:`uat_checks.carried_scope`); only when the code in UAT has no such guide does a card keep its earlier
    version's text."""
    from backend.services import deploy

    numbers = deploy.uat_versions_to_test(db, project, customer.id)
    if not numbers or numbers[-1] != version.version_number:
        return []
    out: list[tuple[uat_guide.Section, Version, Optional[str]]] = []
    for number in numbers[:-1]:  # DEV-1039 — oldest first, as the UAT page numbers them
        earlier = db.execute(
            select(Version).where(Version.project_id == project.id, Version.version_number == number)
        ).scalar_one_or_none()
        if earlier is None:
            continue
        sha, _source = delivery_statement.delivered_commit(db, earlier, repo)
        found = uat_guide.for_commit(repo, number, sha, earlier=earlier.graduated_from)
        if found.source != uat_guide.GUIDE:
            continue
        now = (
            uat_guide.for_commit(repo, number, in_uat, earlier=earlier.graduated_from)
            if in_uat and in_uat != sha
            else None
        )
        current = {s.title: s for s in now.guide.sections} if now and now.source == uat_guide.GUIDE else {}
        carried = uat_checks.progress(
            db, customer.id, earlier, *uat_checks.carried_scope(db, customer.id, project, earlier, repo)
        )
        out.extend(
            (current[s.title], earlier, in_uat) if s.title in current else (s, earlier, sha)
            for s in found.guide.sections
            if s.title in carried.items
            and s.title not in carried.waiting
            and not (s.title in carried.checks and carried.checks[s.title].status == POSTPONED)
            and not (s.title in carried.checks and uat_checks.a_persons_green(carried.checks[s.title]))
        )
    return out


def not_on_uat(db: Session, customer: Customer, version: Version) -> Optional[str]:
    """Why the version cannot be tried at this customer — its UAT does not run it; ``None`` when it does."""
    from backend.services import deploy

    project = db.get(Project, customer.project_id)
    if version.version_number in deploy.uat_versions_to_test(db, project, customer.id):
        return None
    on_uat = deploy.current_version(db, customer.id, "uat")
    running = f" (beží tam {on_uat})" if on_uat else ""
    return uat_checks.NOT_ON_UAT.format(version=version.version_number, customer=customer.name, running=running)


def prepare(db: Session, customer: Customer, version: Version, user: User) -> SkusacRun:
    """Record a run of the version at the customer, queued after the last waiting run; :func:`launch` starts it — at
    once when a place is free and no other run goes at the customer's UAT installation, else when its turn comes
    (DEV-1112). The caller has checked access to the customer. Blocking (the guide is read from git) — the route runs
    it in a thread.

    Raises:
        SkusacRefused: the version does not run in the customer's UAT, a run of it is live (going or waiting), it has
            no guide, or every card waits.
    """
    if cockpit_update.announced(db):  # DEV-998, DEV-1333
        raise SkusacRefused(UPDATING)
    refused = not_on_uat(db, customer, version)
    if refused is not None:
        raise SkusacRefused(refused)
    live = db.scalar(
        select(SkusacRun.id).where(
            SkusacRun.customer_id == customer.id, SkusacRun.version_id == version.id, SkusacRun.status.in_(LIVE)
        )
    )
    if live is not None:  # DEV-1112 — the same run is never in the queue twice
        raise SkusacRefused(ALREADY_RUNNING)
    found = cards_to_try(db, customer, version)
    if not found.sections:
        raise SkusacRefused(NOTHING_NOW.format(version=version.version_number))
    last = db.scalar(select(func.max(SkusacRun.queue_position)).where(SkusacRun.status == QUEUED))
    run = SkusacRun(
        customer_id=customer.id,
        version_id=version.id,
        started_by=user.id,
        status=QUEUED,
        # What it would try now — read again when the run really starts (:func:`_load`).
        cards=[s.title for s in found.sections],
        steps=[],
        queue_position=(last or 0) + 1,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def launch(run_id: UUID) -> None:
    """Start a recorded run in the background of this process."""
    live = _Live()
    _live[run_id] = live
    live.task = asyncio.get_running_loop().create_task(_run(run_id), name=f"skusac-{run_id}")


async def stop(run_id: UUID) -> bool:
    """Stop a run — the card being tried ends unfinished. ``False`` when it no longer runs here."""
    live = _live.get(run_id)
    if live is None or live.task is None:
        return False
    live.stop = True
    live.task.cancel()
    return True


def interrupted(db: Session) -> int:
    """At startup: the runs a restart cut off are failed with why (their containers the startup sweeps remove). DEV-1112
    — only the runs that got going; a run that still waits in the queue keeps its place and waits on (:func:`waiting`).
    DEV-1333 — nor a run an update paused at a card's boundary: it goes on from its next card (:func:`paused`).
    """
    rows = db.scalars(select(SkusacRun).where(SkusacRun.status == RUNNING)).all()
    for run in rows:
        # DEV-1088 — what a card put off left changed in the app's settings cannot be put back after a restart (the
        # values were never kept outside the backend's memory) — the Manažér is told which.
        left = "".join(
            LATER_INTERRUPTED.format(card=c.get("card"), labels=", ".join(c.get("settings") or []))
            for c in (run.come_backs or [])
            if c.get("settings")
        )
        run.status, run.error, run.current, run.finished_at = FAILED, INTERRUPTED + left, None, _now()
        run.come_backs = []
    db.commit()
    return len(rows)


def paused(db: Session) -> list[UUID]:
    """DEV-1333 — the runs an update paused at a card's boundary: after the restart each is sent on (:func:`send_on`)
    and goes on from its next card, in the place it held."""
    return list(db.scalars(select(SkusacRun.id).where(SkusacRun.status == PAUSED).order_by(SkusacRun.started_at)))


def waiting(db: Session) -> list[UUID]:
    """DEV-1112 — the runs waiting in the queue, in its order: after a restart each is sent on again (:func:`launch`)
    and waits for its turn as before."""
    _going, queued = _live_seats(db, (), needs=False)
    return [run.id for run, _seat in queued]


def send_on(waiting_runs: list[UUID]) -> None:
    """DEV-1112 — after a restart: each run that waited in the queue is driven by this process again and waits for its
    turn (the queue's order is in the database, so the order they are sent on in does not matter). DEV-1333 — a run an
    update paused goes on at once, in the place it held (:func:`_run`)."""
    for run_id in waiting_runs:
        launch(run_id)


# --- the queue as people see it ------------------------------------------------------------------------------------


@dataclass
class Queue:
    """DEV-1112 — the live runs of the whole cockpit: the runs going, the runs waiting in order with why each waits, the
    places of the setting „Tester UAT — behy naraz“ and how many of them are taken (with the runs starting now)."""

    going: list[SkusacRun]
    waiting: list[tuple[SkusacRun, Optional[Wait]]]
    limit: int
    taken: int

    def place_of(self, run_id: UUID) -> Optional[tuple[int, Optional[Wait]]]:
        """The run's place in the queue (from 1) and why it waits; ``None`` when it does not wait."""
        return next(((i, wait) for i, (run, wait) in enumerate(self.waiting, 1) if run.id == run_id), None)


def queue(db: Session) -> Queue:
    """DEV-1112 — the queue now, read the way the queue decides (:func:`plan`)."""
    going, waiting_runs = _live_seats(db, _gate.going.copy())
    limit = max(1, system_setting.get_int(db, MAX_RUNS_KEY))
    waits = plan(
        [seat for _run, seat in going],
        [seat for _run, seat in waiting_runs],
        limit,
        deploying,
        cockpit_update.announced(db),
    )
    starting = sum(1 for wait in waits.values() if wait is None)
    return Queue(
        [run for run, _seat in going],
        [(run, waits[run.id]) for run, _seat in waiting_runs],
        limit,
        len(going) + starting,
    )


def sees(viewer: Optional[User], project: Project) -> bool:
    """DEV-1112 — whether *viewer* may see a run of *project*: the project check of every route
    (:func:`authz.authorize_project`) — its owner, the admin, a UAT tester."""
    if viewer is None:
        return False
    try:
        authz.authorize_project(viewer, project)
    except HTTPException:
        return False
    return True


def project_of(db: Session, run: SkusacRun) -> Project:
    return db.get(Project, db.get(Customer, run.customer_id).project_id)


def wait_said(db: Session, run: SkusacRun, wait: Optional[Wait], viewer: Optional[User], found: Queue) -> str:
    """DEV-1112 — why the run waits, in the words of the list of runs and of the UAT page; a run it waits for that
    *viewer* may not see is not named (:data:`OTHER_PROJECT`)."""
    if wait is None:
        return STARTS_NOW
    if wait.kind == "update":
        return WAITS_FOR_UPDATE
    if wait.kind == "place":
        return WAITS_FOR_PLACE.format(taken=found.taken, limit=found.limit)
    customer = db.get(Customer, run.customer_id)
    if wait.kind == "deploy":
        project = db.scalar(select(Project.name).where(Project.slug == wait.project_slug)) or wait.project_slug
        return WAITS_FOR_DEPLOY.format(customer=customer.name, project=project)
    blocker = db.get(SkusacRun, wait.blocker)
    tried = project_of(db, blocker)
    if not sees(viewer, tried):
        return WAITS_FOR_CUSTOMER.format(customer=customer.name, what=OTHER_PROJECT)
    number = db.get(Version, blocker.version_id).version_number
    # DEV-1126 — the run waited for, and why the two may not go together.
    sentence = WAITS_FOR_RUN[(wait.why, wait.depends)]
    return sentence.format(blocker=f"{tried.name} {number}", tried=project_of(db, run).name)


def reorder(db: Session, order: list[UUID]) -> None:
    """DEV-1112 — the admin's order of the waiting runs, the first first; the queue keeps it from the next look.

    Raises:
        SkusacRefused: *order* is not exactly the runs waiting now (:data:`QUEUE_CHANGED`) — nothing is changed.
    """
    _going, queued = _live_seats(db, _gate.going.copy(), needs=False)
    now = {run.id: run for run, _seat in queued}
    if len(order) != len(set(order)) or set(order) != set(now):
        raise SkusacRefused(QUEUE_CHANGED)
    for place, run_id in enumerate(order, 1):
        now[run_id].queue_position = place
    db.commit()


async def reordered() -> None:
    """DEV-1112 — the waiting runs look at the new order now, not at their next look."""
    await _gate.poke()


# --- DEV-1113: a deploy that would cut a run off ---------------------------------------------------------------------


def trying_at(db: Session, customer: Customer) -> list[tuple[SkusacRun, Seat]]:
    """DEV-1113 — the runs going now at the customer's UAT installation, whichever projects they try (DEV-1126 — the
    runs of other apps of a customer go together, :func:`meets`): trying cards, or let in by the queue and preparing;
    each with what it meets there (:attr:`Seat.needs`). A run that waits is not one — it waits for a deploy too
    (:func:`plan`)."""
    here = _installation(customer)
    going, _queued = _live_seats(db, _gate.going.copy(), needs=False)
    found = []
    for run, seat in going:
        if seat.installation == here:
            at = db.get(Customer, run.customer_id)
            met = depends_on(db, at, db.get(Project, at.project_id), db.get(Version, run.version_id))
            found.append((run, replace(seat, needs=met)))
    return found


def _card_said(db: Session, run: SkusacRun) -> str:
    """„ (karta 11 z 19)“ while the run tries a card — its place among the run's cards; nothing between cards."""
    if not run.current:
        return ""
    total = len(run.cards or [])
    done = db.scalar(select(func.count()).select_from(SkusacResult).where(SkusacResult.run_id == run.id)) or 0
    return f" (karta {min(done + 1, total)} z {total})"


def deploy_would_interrupt(db: Session, customer: Customer, project: Project, viewer: Optional[User]) -> Optional[str]:
    """DEV-1113 — why a deploy of *project* to the customer's UAT would cut a run of Tester off, said to *viewer*: the
    run going at the customer's installation tries *project*, or the app it tries depends on *project* there — the
    customer's NEX Manager every run signs in through, an app it links to, NEX Knowledge it reads (:func:`depends_on`).
    ``None`` when nothing would be cut off — a deploy of another app of the customer may go.
    The deploy refuses with it (:func:`backend.services.deploy.deploy`) and the UAT page greys its actions out with it
    (``build_matrix``); PROD never asks — Tester UAT tries only UAT. DEV-1126 — of the runs going there, the first that
    would be cut off."""
    run = next((run for run, seat in trying_at(db, customer) if project.slug in (seat.project_slug, *seat.needs)), None)
    if run is None:
        return None
    tried = project_of(db, run)
    if not sees(viewer, tried):
        return DEPLOY_WOULD_INTERRUPT_OTHER.format(customer=customer.name)
    what = f"{tried.name} {db.get(Version, run.version_id).version_number}"
    return DEPLOY_WOULD_INTERRUPT.format(what=what, customer=customer.name, card=_card_said(db, run))


# --- what a card's session is told ---------------------------------------------------------------------------------


def _placed(text: Optional[str], addresses: dict[str, str]) -> str:
    """The guide's placeholders of addresses with this customer's addresses (:data:`uat_guide.PLACEHOLDERS`)."""
    text = text or ""
    for placeholder, url in uat_guide.addresses(addresses).items():
        host = url.split("://", 1)[-1].rstrip("/")
        text = text.replace(f"https://{placeholder}", url.rstrip("/")).replace(placeholder, host)
    return text


def tried_in(version: str, origin: Optional[str] = None) -> str:
    """DEV-1119 — „vo verzii 1.12.1“: the version Tester tried in UAT, and of a card carried from an earlier version's
    guide (DEV-995) also which one — „vo verzii 1.12.1 (karta zo sprievodcu verzie 1.10.0)“. 30.12.2026 the ticket of
    a card carried into NEX Manager 1.12.1 at TIBOR said „vo verzii 1.10.0“, the version the card came from."""
    carried = f" (karta zo sprievodcu verzie {origin})" if origin and origin != version else ""
    return f"vo verzii {version}{carried}"


def ticket_text(
    customer: str, version: str, section: uat_guide.Section, result: SkusacResult, origin: Optional[str] = None
) -> tuple[str, str]:
    """DEV-981 — the name and text of the ticket „Nefunguje v UAT“ of a card Tester found broken: the shape of a
    person's (``frontend/src/lib/preparedTicket.ts``), with what Tester saw and where its screenshot is. *version* is
    the version tried in UAT, *origin* the version whose guide a carried card comes from (DEV-1119)."""
    lines = [f"V UAT u zákazníka {customer} {tried_in(version, origin)} nefunguje: {section.title}."]
    if section.steps:
        lines += ["Kroky:", *(f"{i}. {step}" for i, step in enumerate(section.steps, 1))]
    lines += [f"Očakávané: {e}" for e in section.expected]
    lines.append(f"Čo sa stalo: {result.said}")
    if result.quote:
        lines.append(f"Na obrazovke: „{result.quote}“")
    if result.url:
        lines.append(f"Adresa: {result.url}")
    lines.append("Zistil Tester UAT; snímka obrazovky je pri výsledku karty na stránke UAT v NEX Studio Visual.")
    lines.append("Oprav to tak, aby sa stalo očakávané.")
    return f"Nefunguje v UAT: {section.title}"[:255], "\n".join(lines)


def card_words(section: uat_guide.Section) -> str:
    """DEV-1071 — every word of a card, the ones that may name the browser it is for."""
    lines = [section.title, section.screen, section.data, section.when, section.requires]
    return " ".join(filter(None, [*lines, *section.preparation, *section.steps, *section.expected]))


def card_text(section: uat_guide.Section, addresses: dict[str, str], prepared: Optional[str] = None) -> str:
    lines = [f"## Karta: {section.title}"]
    engine = engine_for(card_words(section))
    if engine != CHROMIUM:
        lines.append(f"Prehliadač karty: {ENGINE_WORDS[engine]} — karta ho menuje, preto skúšaš v ňom.")
    for label, value in (("Obrazovka", section.screen), ("Údaje", section.data), ("Kedy", section.when)):
        if value:
            lines.append(f"{label}: {_placed(value, addresses)}")
    if section.requires:
        lines.append(f"Predpoklad: {section.requires}")
    for label, items in (
        ("Príprava", section.preparation),
        ("Kroky", section.steps),
        ("Čo sa má stať", section.expected),
    ):
        if items:
            lines.append(f"{label}:")
            lines += [
                f"{n}. {_placed(i, addresses)}" if label == "Kroky" else f"- {_placed(i, addresses)}"
                for n, i in enumerate(items, 1)
            ]
    if section.files:
        lines.append("Súbory zo skúšobnej sady (nástroj upload): " + ", ".join(section.files))
    if prepared is not None:
        lines.append(data_program.PREPARED.format(programs=", ".join(section.programs), said=prepared))
    return "\n".join(lines)


def history_text(db: Session, customer_id: UUID, version_id: UUID, item: str, run_id: UUID) -> str:
    """What is known about the card before this run: the person's result, its ticket, Tester's earlier results."""
    lines = []
    check = db.scalar(
        select(UatCheck).where(
            UatCheck.customer_id == customer_id, UatCheck.version_id == version_id, UatCheck.item == item
        )
    )
    if check is not None:
        who = person_name(db.get(User, check.checked_by)) if check.checked_by else None
        note = f" — {check.note}" if check.note else ""
        lines.append(
            f"- {check.updated_at:%d.%m.%Y %H:%M} {who or 'niekto'}: {_RESULT_WORDS.get(check.status, check.status)}"
            f"{note}"
        )
    for ticket in db.scalars(
        select(UatTicket)
        .where(UatTicket.customer_id == customer_id, UatTicket.version_id == version_id, UatTicket.item == item)
        .order_by(UatTicket.created_at)
    ):
        name, still, closed = _TICKET_WORDS[ticket.kind]
        state = still if ticket.followed_at is None else f"{closed} {ticket.followed_at:%d.%m.%Y}"
        lines.append(f"- Tiket „{name}“ {ticket.plane_identifier} z {ticket.created_at:%d.%m.%Y}: {state}")
    earlier = db.execute(
        select(SkusacResult, SkusacRun.started_at)
        .join(SkusacRun, SkusacRun.id == SkusacResult.run_id)
        .where(
            SkusacRun.customer_id == customer_id,
            SkusacRun.version_id == version_id,
            SkusacResult.item == item,
            SkusacRun.id != run_id,
        )
        .order_by(SkusacResult.created_at.desc())
        .limit(3)
    ).all()
    for result, _started in earlier:
        quote = f" Na obrazovke: „{result.quote}“" if result.quote else ""
        lines.append(
            f"- {result.created_at:%d.%m.%Y %H:%M} Tester UAT: {_OUTCOME_WORDS.get(result.outcome, result.outcome)} — "
            f"{result.said}{quote}"
        )
    return "\n".join(lines) if lines else "Kartu v tejto verzii u zákazníka ešte nikto neskúšal."


def doors_text(doors: list[accounts.Door], manager_address: Optional[str]) -> str:
    if not doors:
        return "Prihlásiť sa nedá — u zákazníka nie je v UAT NEX Manager ani aplikácia s vlastným heslom."
    lines = []
    for door in doors:
        what = (
            "NEX Manager zákazníka — aplikácie spúšťa tlačidlom „Spustiť“"
            if door.address == manager_address
            else "aplikácia s vlastným prihlásením"
        )
        lines.append(f"- {door.address} ({what})")
    return "\n".join(lines)


@dataclass
class _Context:
    run_id: UUID
    project_name: str
    version_number: str
    customer_name: str
    hosts: list[str]
    addresses: dict[str, str]
    manager_address: Optional[str]
    repo: Path
    sha: Optional[str]
    secret_values: list[str]
    #: DEV-1126 — the run's own Tester accounts (:func:`accounts.for_project`).
    run_accounts: accounts.Accounts
    doors: list[accounts.Door] = field(default_factory=list)
    secret_filter: SecretFilter = field(default_factory=SecretFilter)
    #: DEV-983 — the customer's other apps on UAT (:func:`fence.other_apps`), which the fence lets the browser open.
    other_apps: dict[str, dict[str, str]] = field(default_factory=dict)
    #: DEV-995 — the version each card belongs to (:attr:`Cards.origins`).
    origins: dict[str, UUID] = field(default_factory=dict)
    #: DEV-1064 — each card's files for the upload tool (:meth:`Cards.file_reader`).
    file_readers: dict[str, Callable[[str], Optional[bytes]]] = field(default_factory=dict)
    #: DEV-1309 — each card's whole test set for its data program (:meth:`Cards.test_set`).
    test_sets: dict[str, Callable[[], dict[str, bytes]]] = field(default_factory=dict)
    #: DEV-1067 — how a person gets into the app (:func:`entry.way`), asked before the first card.
    entry: Optional[entry.Way] = None
    #: DEV-1002 — the customer's NEX Manager, read-only for the browser unless it is the app tried (:class:`Guard`).
    guard: Optional[Guard] = None
    #: DEV-1002 — the app's backend container, whose settings are put back after each card; ``None`` when the app's
    #: installation keeps no settings of the template (:mod:`app_settings`).
    settings_container: Optional[str] = None
    #: DEV-1074 — the interface keys of the app's UAT installation (:func:`api_keys`), for the tool ``api``.
    api_keys: dict[str, str] = field(default_factory=dict)
    #: DEV-1075 — the app's backend container in the customer's UAT, where a card's data program runs; ``None`` when
    #: the installation has none.
    backend_container: Optional[str] = None
    #: DEV-1017 — the e-mail addresses of Tester's accounts in the test mailbox of UAT for this run, by username; empty
    #: when the mailbox is not ready, and then why (:func:`uat_mailbox.ensure`).
    mail_addresses: dict[str, str] = field(default_factory=dict)
    mailbox_problem: str = ""
    #: DEV-1128 — why the mail server of UAT did not run before the run (:func:`uat_mail_server.ensure`); empty when it
    #: did. The tool ``send_mail`` tries again before each e-mail.
    mail_server_problem: str = ""
    #: DEV-1088 — when the run's time ends (UTC): a card put off comes back before it.
    ends_at: Optional[datetime] = None
    #: DEV-1279 — what the app's own program said it did to make Tester's accounts valid (:func:`accounts.prepare`);
    #: empty when the app has none.
    accounts_prepared: str = ""
    #: DEV-1390 — that program and the installation it runs in, kept to run again when a card took Tester's person the
    #: way in (:func:`_prepared_again`); ``None`` when the app has none.
    prepare_program: Optional[bytes] = None
    app_dir: Optional[Path] = None
    #: DEV-1073 — the installation's technical user in the test bank of UAT (:func:`uat_bank.user_for`) when the
    #: verified commit points the app's bank at it (``@uat-bank``); empty otherwise.
    bank_user: str = ""
    #: DEV-1304 — the installation's connection to the test Plane of UAT (:func:`uat_plane.connection`) when a card of
    #: the run is about Plane (:func:`about_plane`); empty otherwise, and then why when the test Plane did not give it.
    plane: dict[str, str] = field(default_factory=dict)
    plane_problem: str = ""
    #: DEV-1333 — of a run that goes on after an update: each card's number among the run's cards (its own list, as it
    #: started) and how many there are; ``None`` for a run from its start, which numbers the cards it tries.
    numbers: Optional[dict[str, int]] = None
    #: DEV-1333 — the seconds of the run's time it had spent before it paused; what it spent meanwhile.
    spent_before: float = 0.0
    usage_before: Optional[UsageMetadata] = None

    @property
    def plane_asked(self) -> bool:
        """DEV-1304 — whether the run asked the test Plane of UAT for the installation's connection."""
        return bool(self.plane or self.plane_problem)

    @property
    def passwords(self) -> list[str]:
        """What the run's records never show: the passwords of Tester's accounts and the key of the test Plane, which
        the agent types into the app."""
        return [p for door in self.doors for p in door.passwords.values()] + (
            [self.plane["api_key"]] if self.plane.get("api_key") else []
        )


def other_apps_text(apps: dict[str, dict[str, str]]) -> str:
    """DEV-983 — the customer's other apps on UAT as the agent reads them: a card that goes across apps opens them."""
    lines = [f"- {name}: {', '.join(sorted(set(addresses.values())))}" for name, addresses in apps.items()]
    return (
        "Ďalšie aplikácie zákazníka v UAT — karta ich môže potrebovať; aplikáciu so spúšťaním z NEX Managera otvoríš "
        "v ňom tlačidlom „Spustiť“:\n" + "\n".join(lines)
    )


def mail_text(
    addresses: dict[str, str],
    problem: str,
    run_accounts: accounts.Accounts,
    server_problem: str = "",
    mailbox: Optional[tools.Mailbox] = None,
) -> str:
    """DEV-1017 — the e-mail of the run as the agent reads it: its accounts' (*run_accounts*) addresses in the test
    mailbox of UAT and how an app is pointed at it; or why there is none. DEV-1128 — and why the mail server of UAT,
    which the tool ``send_mail`` sends to, did not run before the run (*server_problem*). DEV-1286 — and the mailbox
    the installation downloads, as a card proved it (*mailbox*), which ``send_mail`` sends to by itself."""
    sending = (
        [
            f"Poslanie e-mailu aplikácii (nástroj send_mail) pred behom nešlo — {server_problem.rstrip('. ')}; "
            "nástroj server skúsi spustiť znova."
        ]
        if server_problem
        else []
    )
    if mailbox is not None:
        sending.append(
            f"Schránka, ktorú aplikácia v tejto inštalácii sťahuje: {mailbox.address} ({mailbox.proved()}) — nástroj "
            "send_mail pošle tam, keď adresu nezadáš."
        )
    if not addresses:
        why = problem.rstrip(". ") or "skúšobná schránka pošty UAT nie je pripravená"
        return "\n".join(
            [
                f"Pošta: kontá Testera v tomto behu e-mailovú adresu nemajú — {why}. Kartu, ktorá chce overiť e-mail, "
                "zapíš „pre_cloveka“ s týmto dôvodom.",
                *sending,
            ]
        )
    words = {accounts.ADMIN_ROLE: "konto správcu (admin)", accounts.USER_ROLE: "konto používateľa (user)"}
    lines = ["Pošta (nástroj mail) — e-maily z UAT chodia do skúšobnej schránky pošty UAT, nikomu inému:"]
    lines += [
        f"- {words.get(run_accounts.role_of(name) or '', name)}: {address}" for name, address in addresses.items()
    ]
    lines.append(f"- server pošty UAT, keď ho karta v aplikácii nastavuje: {uat_mailbox.server_said()}")
    return "\n".join([*lines, *sending])


#: DEV-1073 — the bank of the run as the agent reads it, when the app is pointed at the test bank of UAT.
BANK_TEXT = (
    "Banka (nástroje bank_statement a bank_sign) — aplikácia je v UAT napojená na skúšobnú banku UAT, nie na skutočnú; "
    "správa sa ako UniCredit BusinessNet Connect a nepohne žiadnymi peniazmi:\n"
    "- výpis z karty (riadok Súbor) vložíš nástrojom bank_statement do dnešného priečinka banky — aplikácia ho stiahne "
    "pri najbližšom sťahovaní z banky;\n"
    "- príkaz, ktorý aplikácia odovzdá, banka hneď potvrdí stavovým súborom „302 (To sign)“ s počtom a súčtom platieb; "
    "podpis človeka v BusinessNet urobíš nástrojom bank_sign;\n"
    "- číslo klienta BusinessNet Connect v nastaveniach aplikácie môže byť ľubovoľné — keď ho karta potrebuje a "
    "chýba, zadaj napríklad 7958."
)


#: DEV-1304 — a card about Plane names it (Chat Desk „Overenie spojenia s Plane“, „Claude založí tiket v Plane“).
PLANE_WORD = re.compile(r"\bPlane\b")


def about_plane(section: uat_guide.Section) -> bool:
    """DEV-1304 — whether the card is about Plane: the word in any of its lines."""
    lines = [
        section.title,
        section.screen or "",
        section.data or "",
        section.requires or "",
        *section.preparation,
        *section.steps,
        *section.expected,
    ]
    return any(PLANE_WORD.search(line) for line in lines)


def plane_text(connection: dict[str, str], problem: str) -> str:
    """DEV-1304 — the test Plane of UAT as the agent of a card about Plane reads it: the connection it enters in the app
    wherever the card asks for its Plane, and how it checks what the app wrote; or why there is none."""
    if not connection:
        return (
            f"Plane — skúšobný Plane UAT pred behom nešiel: {problem.rstrip('. ')}. Kartu, ktorá potrebuje prepojenie "
            "na Plane, zapíš „pre_cloveka“ s týmto dôvodom; skutočný Plane nepoužívaj."
        )
    url, workspace = connection["url"], connection["workspace"]
    return (
        "Plane (nástroj plane) — v UAT je pre túto inštaláciu skúšobný Plane UAT, nie skutočný; tikety, ktoré v ňom "
        "aplikácia založí, nikdy neodídu do skutočného Plane:\n"
        "- keď karta chce tvoje prepojenie na Plane (adresa, pracovný priestor, projekt, kľúč API), zadaj v aplikácii "
        "tieto údaje, aj keď karta menuje skutočný Plane alebo iný projekt:\n"
        f"  Adresa Plane: {url}\n"
        f"  Pracovný priestor: {workspace}\n"
        f"  Projekt: {connection['project']}\n"
        f"  Kľúč API: {connection['api_key']}\n"
        "- čo aplikácia v Plane naozaj založila či zmenila (tikety, stav, štítky, komentáre), prečítaš nástrojom "
        "plane;\n"
        "- odkaz na tiket v skúšobnom Plane prehliadač neotvorí (smie len na adresy aplikácií) — over, že vedie na "
        f"{url}/{workspace}/browse/<kľúč tiketu>/, a tiket prečítaj nástrojom plane."
    )


def finishing_text(parts: list[tools.ComeBack]) -> str:
    """DEV-1088 — what the session that finishes a card put off is told: what it did and found, and what it checks.
    DEV-1094 — every earlier part of the card, each put off, and whether it may put the card off again."""
    *_, last = parts
    if len(parts) == 1:
        done = f"Túto kartu si odložil do {tools.clock(last.at)}. Čo si v nej dovtedy urobil a zistil:\n{last.so_far}"
    else:
        done = f"Túto kartu si odložil {len(parts)}-krát. Čo si v nej urobil a zistil, po častiach:\n" + "\n".join(
            f"{i}. časť (odložená do {tools.clock(part.at)}, potom si mal overiť: {part.check}):\n{part.so_far}"
            for i, part in enumerate(parts, 1)
        )
    left = settings.skusac_come_backs_per_card - len(parts)
    again = (
        f"Keď sa to, čo overuješ, ukáže až pri ďalšej udalosti (ďalšie spustenie rozvrhu), kartu odlož znova nástrojom "
        f"come_back — ešte {left}-krát."
        if left > 0
        else "Znova ju odložiť sa už nedá."
    )
    return (
        f"## Dokončenie odloženej karty\n{done}\n\nTeraz over: {last.check}\nPotom zapíš výsledok celej karty "
        f"nástrojom record_result. {again} Nastavenia aplikácie, ktoré si v karte zmenil, sú stále zmenené; po karte "
        "ich NEX Studio Visual vráti."
    )


#: DEV-1288 — what every other card is told while a card put off holds what it changed in the app. 31.12.2026, NEX
#: Legal Watch 0.2.2 at ICC: the card „Nočná kontrola a varovania“ switched off both sources of regulations and was put
#: off till the night run; meanwhile „Predpis, ktorý sa nepodarilo posúdiť…“ met „Nie je zapnutý žiadny zdroj.“ and
#: wrote down missing preparation — only the card put off was told its settings stay changed.
HELD_TEXT = (
    "## Čo drží odložená karta\n"
    "Karta toho istého behu čaká na neskoršiu udalosť a dovtedy nechala v aplikácii zmenené toto; NEX Studio Visual "
    "to vráti, keď sa tá karta dokončí:\n{cards}\n"
    "Keď tvoja karta potrebuje niečo z toho v pôvodnom stave, odlož ju nástrojom come_back na čas po návrate tej "
    "karty — chýbajúcu prípravu ani chybu aplikácie pre to nezapisuj."
)
HELD_CARD = "- karta „{card}“, vráti sa o {at}: {held}"


def held_text(come_backs: Collection[Mapping[str, Any]], item: str) -> str:
    """DEV-1288 — the cards put off (*come_backs* of the run) that hold something changed, told to the card *item*;
    ``""`` when none does."""
    cards = [
        HELD_CARD.format(
            card=c["card"], at=tools.clock(datetime.fromisoformat(str(c["at"]))), held=", ".join(c["settings"])
        )
        for c in come_backs
        if c.get("card") != item and c.get("settings")
    ]
    return HELD_TEXT.format(cards="\n".join(cards)) if cards else ""


def _held(run_id: UUID, item: str) -> str:
    """DEV-1288 — :func:`held_text` of the run as it stands."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        return held_text((run.come_backs or []) if run is not None else [], item)


def card_prompt(
    ctx: _Context,
    section: uat_guide.Section,
    index: int,
    total: int,
    history: str,
    prepared: Optional[str] = None,
    parts: Optional[list[tools.ComeBack]] = None,
    mailbox: Optional[tools.Mailbox] = None,
    held: str = "",
) -> str:
    addresses = "\n".join(
        f"- {url}" for url in sorted(set(ctx.addresses.values()) | {ctx.manager_address or ""}) if url
    )
    now = _now()
    return "\n\n".join(
        [
            "[Kontext z NEX Studio Visual]\n"
            f"Projekt {ctx.project_name} · verzia {ctx.version_number} · zákazník {ctx.customer_name} · karta {index} "
            f"z {total} · dnes {local_time(now).strftime('%d.%m.%Y')} · teraz {tools.clock(now)}",
            f"Adresy UAT tohto zákazníka, ktoré prehliadač otvorí:\n{addresses}",
            *([other_apps_text(ctx.other_apps)] if ctx.other_apps else []),
            f"Prihlásenie (nástroj sign_in):\n{doors_text(ctx.doors, ctx.manager_address)}"
            + (
                f"\nKontá Testera pripravila aplikácia vlastným programom: {ctx.secret_filter(ctx.accounts_prepared)}"
                if ctx.accounts_prepared
                else ""
            ),
            mail_text(ctx.mail_addresses, ctx.mailbox_problem, ctx.run_accounts, ctx.mail_server_problem, mailbox),
            *([BANK_TEXT] if ctx.bank_user else []),
            *([plane_text(ctx.plane, ctx.plane_problem)] if ctx.plane_asked and about_plane(section) else []),
            card_text(section, ctx.addresses, ctx.secret_filter(prepared) if prepared is not None else None),
            *([ctx.secret_filter(finishing_text(parts))] if parts else []),
            *([ctx.secret_filter(held)] if held else []),
            f"## História karty\n{history}",
            "Vyskúšaj kartu podľa pravidiel Testera UAT a zapíš výsledok nástrojom record_result.",
        ]
    )


# --- the run -------------------------------------------------------------------------------------------------------


def _card_session(
    browser: Any, ctx: _Context, section: uat_guide.Section, mailbox: Optional[tools.Mailbox] = None
) -> tools.CardSession:
    """The card's tools: the browser, the doors and the card's files — from the test set beside the guide the card
    came from, an earlier version's for a carried card (DEV-1064); DEV-1286 — the mailbox the installation downloads,
    as a card proved it."""
    return tools.CardSession(
        browser,
        ctx.doors,
        list(section.files),
        ctx.file_readers[section.title],
        api_keys=ctx.api_keys,
        app_addresses=list(dict.fromkeys(ctx.addresses.values())),
        mail_addresses=ctx.mail_addresses,
        mailbox_problem=ctx.mailbox_problem,
        run_accounts=ctx.run_accounts,
        mailbox=mailbox,
        bank_user=ctx.bank_user,
        plane_workspace=ctx.plane.get("workspace", ""),
    )


def _guard(project: Project, doors: list[accounts.Door], manager_address: Optional[str]) -> Optional[Guard]:
    """DEV-1002 — trying an app other than NEX Manager, the browser leaves the customer's NEX Manager as it was, but for
    Tester's own two accounts (their ids there) — DEV-1126: the run's own, never another run's."""
    if project.slug == launch_pairing.MANAGER_PROJECT or not manager_address:
        return None
    door = next((d for d in doors if d.address.rstrip("/") == manager_address.rstrip("/")), None)
    return Guard(urlsplit(manager_address).hostname or "", tuple(door.ids.values()) if door else ())


#: DEV-1074 — a setting of an installation that holds the key of a machine interface.
API_KEY_SETTING = re.compile(r"[A-Z0-9_]*API_KEY")


def api_keys(customer: Customer, project: Project) -> dict[str, str]:
    """DEV-1074 — the interface keys the customer's UAT installation of *project* runs with, by their setting's name:
    each set ``*_API_KEY`` of its ``.env``. 29.12.2026, NEX DualBook 0.8.2 at MÁGERSTAV: the card „Začiatok evidencie
    pre NEX Inbox a NEX Finance“ calls the interfaces with the keys of NEX Inbox and NEX Finance and ended for a person
    — the browser could not put a key in a header and had none. The values are already in the run's secret filter
    (:func:`known_secret_values` reads the same files)."""

    env_file = _app_dir(customer, project) / ".env"
    env = uat_provisioner._parse_env_file(env_file) if env_file.is_file() else {}
    return {name: value for name, value in env.items() if API_KEY_SETTING.fullmatch(name) and value}


def _app_dir(customer: Customer, project: Project) -> Path:
    """The folder of the customer's UAT installation of *project*."""
    from backend.services import deploy

    return uat_provisioner.instance_dir_for(
        environment="uat", customer_slug=deploy._customer_dir_slug(customer), full_project_slug=project.slug
    )


def _settings_container(customer: Customer, project: Project) -> Optional[str]:
    """DEV-1002 — the app's backend container when its installation keeps the template's settings (asked once a run);
    an installation of an older version without them gets no putting back, and the log says why."""
    app_dir = _app_dir(customer, project)
    container = accounts.backend_container(app_dir)
    if container is None:
        logger.warning("skusac: no backend container in %s — the settings are not put back after cards", app_dir)
        return None
    try:
        app_settings.read(container)
    except accounts.AccountsUnavailable as exc:
        logger.warning("skusac: the settings of %s cannot be read — not put back after cards: %s", container, exc)
        return None
    return container


def _load(run_id: UUID) -> tuple[_Context, list[tuple[str, uat_guide.Section]]]:
    """The run starts: what it needs to try its cards. DEV-1112 — a run may have waited in the queue for long: whether
    its version still runs in the customer's UAT and which cards can be tried are read now, not when it was asked for
    (results may have come meanwhile — from the run it waited for, or from a person).

    DEV-1333 — a run an update paused goes on: its accounts, mailbox and way in are prepared again as for a start, and
    it tries the cards of its own list it has no result of yet, in its order — the finished ones keep their results, a
    card that cannot be tried now (a person marked it meanwhile, it waits) is left as a new run would leave it."""
    from backend.services import deploy

    # DEV-1017 — before the accounts: their addresses are in the mailbox only when it takes e-mail.
    mailbox_ready, mailbox_problem = uat_mailbox.ensure()
    # DEV-1128 — the mail server of UAT, which an app pointed at it downloads from and the tool ``send_mail`` sends to;
    # reported to the agent, never fatal.
    _sending, mail_server_problem = uat_mail_server.ensure()
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        customer = db.get(Customer, run.customer_id)
        version = db.get(Version, run.version_id)
        project = db.get(Project, customer.project_id)
        refused = not_on_uat(db, customer, version)
        if refused is not None:
            raise SkusacRefused(refused)
        resumed = run.status == PAUSED
        found = cards_to_try(db, customer, version)
        if resumed:
            done = set(db.scalars(select(SkusacResult.item).where(SkusacResult.run_id == run_id)))
            sections = {s.title: s for s in found.sections}
            tried = [(title, sections[title]) for title in run.cards or [] if title not in done and title in sections]
        else:
            if not found.sections:
                raise SkusacRefused(NOTHING_NOW.format(version=version.version_number))
            run.cards = [s.title for s in found.sections]
            tried = [(s.title, s) for s in found.sections]
        ctx = _Context(
            run_id=run_id,
            project_name=project.name,
            version_number=version.version_number,
            customer_name=customer.name,
            hosts=fence.allowed_hosts(db, customer, project),
            addresses=deploy.uat_addresses(customer, project),
            manager_address=deploy.manager_urls(db, "uat").get(deploy._customer_dir_slug(customer)),
            repo=found.repo,
            sha=found.sha,
            secret_values=known_secret_values(db, project),
            run_accounts=accounts.for_project(project.slug),
            other_apps=fence.other_apps(db, customer, project),
            origins=found.origins,
            file_readers={title: found.file_reader(title) for title in found.files_at},
            test_sets={title: found.test_set(title) for title in found.files_at},
        )
        if mailbox_ready:
            folder = deploy._customer_dir_slug(customer)
            ctx.mail_addresses = {
                a.username: uat_mailbox.address(a.mail_name, folder, run_id) for a in ctx.run_accounts
            }
        else:
            ctx.mailbox_problem = mailbox_problem
        ctx.mail_server_problem = mail_server_problem
        ctx.doors = accounts.doors(db, customer, project, ctx.mail_addresses or None)
        # DEV-1279 — after the accounts are made: the app's own program makes them valid by the app's rules.
        program = uat_guide.repo_file(found.repo, found.sha, accounts.PREPARE_PROGRAM)
        if program is not None and ctx.doors:
            ctx.prepare_program, ctx.app_dir = program, _app_dir(customer, project)
            ctx.accounts_prepared = accounts.prepare(ctx.app_dir, ctx.run_accounts, program)
        # DEV-1131 — the app as Tester's accounts reach it: the administration of a project with a public web.
        ctx.entry = entry.way(
            project.name,
            project.slug,
            project.auth_mode,
            ctx.doors,
            accounts.app_address(customer, project),
            ctx.manager_address,
        )
        ctx.guard = _guard(project, ctx.doors, ctx.manager_address)
        ctx.backend_container = accounts.backend_container(_app_dir(customer, project))
        ctx.settings_container = _settings_container(customer, project)
        ctx.api_keys = api_keys(customer, project)
        ctx.bank_user = _bank_user(found.repo, found.sha, customer, project)
        if any(about_plane(s) for _title, s in tried):
            ctx.plane, ctx.plane_problem = _plane(customer, project)
        if resumed:
            ctx.numbers = {title: number for number, title in enumerate(run.cards or [], 1)}
            ctx.spent_before, ctx.usage_before = run.spent_seconds or 0.0, _usage_read(run.usage)
            run.spent_seconds = None
        else:
            run.started_at = _now()
        run.status = RUNNING
        db.commit()
        return ctx, tried


def _plane(customer: Customer, project: Project) -> tuple[dict[str, str], str]:
    """DEV-1304 — the installation's connection to the test Plane of UAT and, when there is none, why; never fatal — the
    cards about Plane then end for a person with the reason."""
    from backend.services import deploy

    try:
        return uat_plane.connection(uat_plane.workspace_for(deploy._customer_dir_slug(customer), project.slug)), ""
    except uat_plane.PlaneUnavailable as exc:
        return {}, str(exc)


def _bank_user(repo: Path, sha: Optional[str], customer: Customer, project: Project) -> str:
    """DEV-1073 — the installation's technical user in the test bank of UAT when the verified commit points the app's
    bank at it (``@uat-bank`` in its ``.env.example``, which the deploy into UAT wrote); empty otherwise."""
    from backend.services import deploy

    text = uat_guide.read_at(repo, sha, env_contract.CONTRACT_FILE) if sha else None
    if text is None or not env_contract.parse(text).uat_bank:
        return ""
    return uat_bank.user_for(deploy._customer_dir_slug(customer), project.slug)


def _history(ctx: _Context, item: str) -> str:
    with SessionLocal() as db:
        run = db.get(SkusacRun, ctx.run_id)
        return history_text(db, run.customer_id, ctx.origins.get(item, run.version_id), item, ctx.run_id)


def _set_current(run_id: UUID, item: Optional[str]) -> None:
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        run.current = item
        db.commit()


def _mailbox(run_id: UUID) -> Optional[tools.Mailbox]:
    """DEV-1286 — the mailbox the run's installation downloads, as a card proved it; read before every card, so the
    card after the one that proved it knows it."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        row = db.get(SkusacMailbox, run.customer_id) if run is not None else None
        return tools.Mailbox(row.address, row.item, row.updated_at) if row is not None else None


def _remember_mailbox(db: Any, run_id: UUID, item: str, address: str) -> None:
    """DEV-1286 — a card that sent a file to *address* passed: the installation downloads that mailbox."""
    run = db.get(SkusacRun, run_id)
    row = db.get(SkusacMailbox, run.customer_id)
    if row is None:
        db.add(SkusacMailbox(customer_id=run.customer_id, address=address, item=item, run_id=run_id))
    else:
        row.address, row.item, row.run_id, row.updated_at = address, item, run_id, _now()


def _note_step(run_id: UUID, item: str, tool: str, target: str) -> None:
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        step = {"card": item, "tool": tool, "target": target, "at": _now().isoformat()}
        run.steps = [*(run.steps or []), step][-STEPS_KEPT:]
        db.commit()


def _save(
    run_id: UUID,
    item: str,
    result: Optional[tools.CardResult],
    reason: str,
    card: Any,
    seconds: float,
    usage: Optional[UsageMetadata],
    secret_filter: SecretFilter,
    section: Optional[uat_guide.Section] = None,
    origin: Optional[UUID] = None,
    put_back: str = "",
    steps_before: int = 0,
    *,
    kind: Optional[str] = None,
    refused: Collection[str] = (),
) -> None:
    """Keep a card's result; *put_back* — what Tester put back in the app's settings after it (DEV-1002), said after
    the card's own words; *steps_before* — the steps of a card put off before it was finished (DEV-1088). DEV-1331 —
    *kind*: the kind of reason of a card left unfinished (:data:`REASON_COCKPIT`, :data:`REASON_TIME`,
    :data:`REASON_STOPPED`); *refused*: the writes the guard of Tester's browser refused during the card."""
    with SessionLocal() as db:
        if result is None:
            said = " ".join(filter(None, [reason, put_back]))
            row = SkusacResult(run_id=run_id, item=item, outcome=UNFINISHED, said=secret_filter(said), reason=kind)
        else:
            row = SkusacResult(
                run_id=run_id,
                item=item,
                outcome=result.outcome,
                said=secret_filter(" ".join(filter(None, [result.said, put_back]))),
                quote=secret_filter(result.quote) if result.quote else None,
                screenshot=result.screenshot,
                url=result.url,
                reason=result.reason,
            )
        row.refused = [secret_filter(write) for write in dict.fromkeys(refused)] or None
        row.steps = (card.steps if card is not None else 0) + steps_before
        row.seconds = round(seconds, 1)
        row.usage = _usage_payload(usage)
        db.add(row)
        db.commit()
        mailed_to = getattr(card, "mailed_to", None)
        if result is not None and result.outcome == TESTED and mailed_to:
            _remember_mailbox(db, run_id, item, mailed_to)
            db.commit()
        if section is None:
            return
        try:
            _into_uat(db, run_id, row, section, origin)
        except Exception:  # noqa: BLE001 — the result is kept; what failed after it is said beside it
            logger.exception("skusac: the result of %r could not be recorded in the UAT checks", item)
            db.rollback()
            row.ticket_error = TICKET_FAILED
        db.commit()


def _into_uat(
    db: Session, run_id: UUID, row: SkusacResult, section: uat_guide.Section, origin: Optional[UUID] = None
) -> None:
    """DEV-981 — the card's result where a person's goes (:func:`uat_checks.record_skusac`); a broken card files the
    ticket „Nefunguje v UAT“ in the name of the Manažér who started the run — unless the card has one open — and the
    ticket is followed like a person's: once the card works, it is closed (DEV-624). DEV-995 — a card carried from an
    earlier version is recorded at that version (*origin*), where its earlier record and ticket are; DEV-1119 — its
    ticket's sentence still names the version tried in UAT, and the guide the card comes from. DEV-1129 — a card for a
    person whose test data or file is missing files the ticket „Chýba príprava v UAT“ the same way
    (:func:`_ticket_kind`), so that the preparation gets into the project's fast fix; one of each kind may be open for
    a card. DEV-1270 — one ticket „Chýba príprava v UAT“ per installation and version: the card joins the open one, the
    first card files it (:func:`uat_preparation_tickets.add`)."""
    run = db.get(SkusacRun, run_id)
    version = db.get(Version, origin or run.version_id)
    recorded = uat_checks.record_skusac(db, run.customer_id, version, row)
    kind = _ticket_kind(db, run.customer_id, version, row, recorded)
    if kind is None:
        return
    if kind == TICKET_PREPARATION:
        uat_preparation_tickets.add(db, run, row, section, version, work_kind=TICKET_WORK_KIND, nobody=NO_MANAZER)
        return
    open_ticket = _still_open(
        db,
        db.execute(
            select(UatTicket)
            .where(
                UatTicket.customer_id == run.customer_id,
                UatTicket.version_id == version.id,
                UatTicket.item == row.item,
                UatTicket.kind == kind,
                UatTicket.followed_at.is_(None),
            )
            .order_by(UatTicket.created_at)
        )
        .scalars()
        .first(),
    )
    if open_ticket is not None:
        # DEV-1291: the card is broken again — a finished version that was to fix it did not; the ticket leaves it.
        unfixed_tickets.release(
            db,
            issue_id=open_ticket.plane_issue_id,
            identifier=open_ticket.plane_identifier,
            customer_id=run.customer_id,
            tried_version_id=run.version_id,
            item=row.item,
            kind=kind,
            found_by=uat_checks.SKUSAC,
        )
        row.ticket = open_ticket.plane_identifier
        return
    user = db.get(User, run.started_by) if run.started_by is not None else None
    if user is None:
        row.ticket_error = NO_MANAZER
        return
    customer = db.get(Customer, run.customer_id)
    project = db.get(Project, customer.project_id)
    tried = db.get(Version, run.version_id)
    title, text = ticket_text(customer.name, tried.version_number, section, row, version.version_number)
    try:
        ref = prepared_tickets.file(
            db,
            plane_tickets.gateway(),
            user,
            project,
            title=title,
            description=text,
            work_kind=TICKET_WORK_KIND,
            source="uat",
        )
    except PlaneError as exc:
        row.ticket_error = f"Tiket sa nepodarilo založiť: {exc}"
        return
    uat_tickets.link(
        db,
        project=project,
        ticket=ref,
        customer_id=customer.id,
        version_number=version.version_number,
        item=row.item,
        user=user,
        kind=kind,
    )
    row.ticket = ref.identifier


def _still_open(db: Session, ticket: Optional[UatTicket]) -> Optional[UatTicket]:
    """DEV-1291 — the card's open ticket, ``None`` when it has none or a PROD deploy closed it: that ticket is done and
    follows the card no more (``followed_at``), the card found not working again files a new one."""
    if ticket is not None and unfixed_tickets.closed_by_prod(db, ticket.plane_issue_id):
        ticket.followed_at = _now()
        db.flush()
        return None
    return ticket


def _ticket_kind(db: Session, customer_id: UUID, version: Version, row: SkusacResult, recorded: bool) -> Optional[str]:
    """The kind of ticket the card's result files, ``None`` for none: a broken card recorded as Tester's (DEV-981)
    „Nefunguje v UAT“; DEV-1129 — a card for a person whose test data or file is missing „Chýba príprava v UAT“, unless
    the card is green already (the follow would close the ticket at once) or the Manažér's postponement stands (his
    decision, which Tester does not overwrite either). Any other kind of reason is not the project's to prepare.
    DEV-1331 — a state UAT cannot make and Tester's own account that cannot do the card are
    (:data:`backend.db.models.skusac.PREPARATION_REASONS`)."""
    if row.outcome == BROKEN:
        return TICKET_BROKEN if recorded else None
    if row.outcome != HUMAN or row.reason not in PREPARATION_REASONS:
        return None
    check = db.execute(
        select(UatCheck).where(
            UatCheck.customer_id == customer_id, UatCheck.version_id == version.id, UatCheck.item == row.item
        )
    ).scalar_one_or_none()
    if check is not None and (check.status == TESTED or uat_checks.postponed_stands(db, customer_id, version, check)):
        return None
    return TICKET_PREPARATION


def _finish(run_id: UUID, status: str, error: Optional[str], usage: Optional[UsageMetadata]) -> None:
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        if run is None:  # DEV-1112 — deleted with its customer while it waited
            return
        run.status, run.error, run.current, run.finished_at = status, error, None, _now()
        run.come_backs = []
        run.usage = _usage_payload(usage)
        db.commit()


def _usage_payload(meta: Optional[UsageMetadata]) -> Optional[dict]:
    """Usage in the shape a build turn carries — Náklady price it by the same path."""
    if meta is None:
        return None
    payload: dict = {"input_tokens": meta.input_tokens, "output_tokens": meta.output_tokens, "model": meta.model}
    if meta.parts:
        payload["parts"] = [p.to_payload() for p in meta.parts]
    return payload


async def _get_in(ctx: _Context, live: _Live) -> Optional[UsageMetadata]:
    """DEV-1067 — before the first card: both accounts get into the app the way a person does, in a browser of its
    own; a ticket left by an earlier run that could not is closed. Raises :class:`EntryClosed` when they cannot —
    DEV-1385: Tester's person alone locked out is given the way in back by its administrator first (:func:`_give_back`).
    Returns what that turn spent."""
    usage = None
    found = await _asked_in(ctx)
    if found is not None and found.given_back_by_admin:
        usage = await _give_back(ctx, live, _Lost(found))
    elif found is not None:
        raise EntryClosed(ctx.secret_filter(entry.CLOSED.format(why=found.why)))
    await asyncio.to_thread(_entry_open, ctx.run_id)
    return usage


async def _asked_in(ctx: _Context) -> Optional[entry.Locked]:
    """Which of Tester's accounts the app does not let in, asked in a browser of its own (``None``: both get in)."""
    if ctx.entry is None:
        return entry.Locked(None, entry.NO_DOOR)
    browser = FencedBrowser(ctx.hosts, run=build_sandbox.turn_token(), guard=ctx.guard)
    try:
        await browser.start()
        browser.hide(*ctx.passwords)
        return await entry.locked(browser, ctx.entry, ctx.run_accounts)
    finally:
        await browser.close()


async def _give_back(ctx: _Context, live: _Live, lost: _Lost) -> Optional[UsageMetadata]:
    """DEV-1385 — Tester's person lost the way into the app: its administrator gives it back in a turn of its own, and
    the way in is asked again. Raises :class:`EntryClosed` when it does not come back before the first card (who took
    it is not known) or the administrator is locked out now, :class:`AccessTaken` when a card took it. Returns what
    the turn spent."""
    if await _prepared_again(ctx, lost):
        return None
    usage = await _give_back_turn(ctx, live, lost)
    found = await _asked_in(ctx)
    if found is None:
        logger.info("skusac: run %s — Tester's person got the way into the app back (%s)", ctx.run_id, lost.card)
        return usage
    if lost.card is None:
        raise EntryClosed(ctx.secret_filter(entry.CLOSED.format(why=found.why)), usage)
    if not found.given_back_by_admin:
        raise EntryClosed(ctx.secret_filter(entry.CLOSED_AFTER.format(card=lost.card, why=found.why)), usage)
    assert found.account is not None
    sentence = TAKEN.format(card=lost.card, username=found.account.username, why=found.why)
    raise AccessTaken(ctx.secret_filter(sentence), lost.card, ctx.secret_filter(lost.said), usage)


async def _prepared_again(ctx: _Context, lost: _Lost) -> bool:
    """DEV-1390 — a card took Tester's person the way in: the app's own program that made the accounts valid before the
    first card runs again, by the app's rules — 02.01.2027 Orthodox Register 0.4.0: the administrator's turn added
    the person to the management, the membership waited for the management's approval and the run ended; the program
    approves it the deployment's way. Whether the way in came back, asked again. ``False`` before the first card (the
    program has just run), without a program, when it fails or the way in is still closed — then the turn."""
    if lost.card is None or ctx.prepare_program is None or ctx.app_dir is None:
        return False
    try:
        await asyncio.to_thread(accounts.prepare, ctx.app_dir, ctx.run_accounts, ctx.prepare_program)
    except accounts.AccountsUnavailable as exc:
        logger.warning("skusac: run %s — the app's program did not give the way in back: %s", ctx.run_id, exc)
        return False
    if await _asked_in(ctx) is not None:
        return False
    logger.info("skusac: run %s — the app's program gave Tester's person the way in back (%s)", ctx.run_id, lost.card)
    return True


def give_back_prompt(ctx: _Context, lost: _Lost) -> str:
    """What the turn that gives Tester's person the way in back is told — the run's context, the account and why."""
    addresses = "\n".join(
        f"- {url}" for url in sorted(set(ctx.addresses.values()) | {ctx.manager_address or ""}) if url
    )
    account = lost.locked.account
    cause = GIVE_BACK_AFTER.format(card=lost.card, said=lost.said or "nič") if lost.card else GIVE_BACK_BEFORE
    now = _now()
    return "\n\n".join(
        [
            "[Kontext z NEX Studio Visual]\n"
            f"Projekt {ctx.project_name} · verzia {ctx.version_number} · zákazník {ctx.customer_name} · dnes "
            f"{local_time(now).strftime('%d.%m.%Y')} · teraz {tools.clock(now)}",
            f"Adresy UAT tohto zákazníka, ktoré prehliadač otvorí:\n{addresses}",
            f"Prihlásenie (nástroj sign_in):\n{doors_text(ctx.doors, ctx.manager_address)}",
            ctx.secret_filter(
                GIVE_BACK_TASK.format(username=account.username if account else "", why=lost.locked.why, cause=cause)
            ),
        ]
    )


async def _give_back_turn(ctx: _Context, live: _Live, lost: _Lost) -> Optional[UsageMetadata]:
    """The turn of :func:`_give_back`: an agent of Tester in a browser, network and container of its own, as a card's;
    nothing of it is a card's result — whether the way in came back, the check after it says."""
    token = build_sandbox.turn_token()
    browser = FencedBrowser(ctx.hosts, run=token, guard=ctx.guard)
    server: Optional[McpServer] = None
    run_path: Optional[Path] = None
    network = agent.network_name(token)
    network_made = False
    usage: Optional[UsageMetadata] = None
    # The run's strip says what Tester does between the cards (no card of the run has this name).
    await asyncio.to_thread(_set_current, ctx.run_id, GIVE_BACK_CARD)
    try:
        await browser.start()
        browser.hide(*ctx.passwords)
        session = tools.CardSession(
            browser,
            ctx.doors,
            [],
            lambda _name: None,
            app_addresses=list(dict.fromkeys(ctx.addresses.values())),
            run_accounts=ctx.run_accounts,
        )
        run_path = await asyncio.to_thread(agent.prepare_run_dir, token)

        async def on_step(tool: str, target: str) -> None:
            await asyncio.to_thread(_note_step, ctx.run_id, GIVE_BACK_CARD, tool, target)

        server = McpServer(str(run_path / agent.SOCKET_NAME), tools.build_tools(session), ctx.secret_filter, on_step)
        await server.start()
        await build_db.create_fenced_network(network, agent.OWNER, token)
        network_made = True
        call = agent.CardCall(
            prompt=give_back_prompt(ctx, lost),
            charter=CHARTER.read_text(encoding="utf-8"),
            session_id=uuid4(),
            model=settings.skusac_model or None,
            effort=settings.skusac_effort or None,
        )
        live.container = agent.container_name(token)
        try:
            usage, _ended = await asyncio.wait_for(
                _stream(agent.run_argv(token=token, network=network, call=call), ctx.secret_filter),
                timeout=settings.skusac_card_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning("skusac: run %s — the turn giving the way in back ran out of time", ctx.run_id)
    finally:
        if server is not None:
            await server.close()
        if live.container:
            await build_sandbox.reap_container(live.container)
            live.container = None
        if network_made:
            await build_db.remove_network(network)
        await browser.close()
        if run_path is not None:
            shutil.rmtree(run_path, ignore_errors=True)
    await asyncio.to_thread(_set_current, ctx.run_id, None)
    return usage


def _access_fault(run_id: UUID, taken: AccessTaken) -> None:
    """DEV-1385 — a card took Tester's person the way in for good: the vendor of NEX Studio Visual gets it, once per
    card and version (:func:`vendor_report.enqueue`) — before the run's cards are sorted, whose fault of the same card
    it is; the Manažér has nothing to do in the app."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        version = db.get(Version, run.version_id) if run is not None else None
        if run is None or version is None:
            return
        lines = [
            str(taken),
            "",
            f"Karta: „{taken.card}“ z návodu verzie {version.version_number}",
            f"NEX Studio Visual: {settings.app_version}",
        ]
        if taken.said:
            lines.append(f"Čo Tester zapísal: {taken.said}")
        vendor_report.enqueue(
            db,
            # Tester's limit, as the card's own result says when it failed: one fault of the card, kept once.
            kind=RULE_TESTER_LIMIT,
            version_id=version.id,
            card=taken.card,
            title=uat_card_decisions.FAULT_TITLE.format(what=TAKEN_FAULT, card=taken.card),
            body="\n".join(lines),
            customer_id=run.customer_id,
            reported_by=run.started_by,
        )
        db.commit()


def _entry_link(db: Session, run: SkusacRun) -> Optional[UatTicket]:
    return db.execute(
        select(UatTicket).where(
            UatTicket.customer_id == run.customer_id,
            UatTicket.version_id == run.version_id,
            UatTicket.item == ENTRY_ITEM,
            UatTicket.followed_at.is_(None),
        )
    ).scalar_one_or_none()


def _entry_ticket(run_id: UUID, sentence: str) -> str:
    """DEV-1067 — the one ticket of a run that could not get into the app, filed like a card's in the name of the
    Manažér who started it; one open ticket per customer and version, however many runs meet the closed door. The
    sentence that says which ticket it is, or why there is none."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        open_link = _still_open(db, _entry_link(db, run))
        if open_link is not None:
            # DEV-1291: still closed — a finished version that was to open the door did not; the ticket leaves it.
            unfixed_tickets.release(
                db,
                issue_id=open_link.plane_issue_id,
                identifier=open_link.plane_identifier,
                customer_id=run.customer_id,
                tried_version_id=run.version_id,
                item=ENTRY_ITEM,
                kind=TICKET_BROKEN,
                found_by=uat_checks.SKUSAC,
            )
            db.commit()
            return ENTRY_TICKET_SEEN.format(identifier=open_link.plane_identifier)
        user = db.get(User, run.started_by) if run.started_by is not None else None
        if user is None:
            return NO_MANAZER
        customer = db.get(Customer, run.customer_id)
        project = db.get(Project, customer.project_id)
        version = db.get(Version, run.version_id)
        try:
            ref = prepared_tickets.file(
                db,
                plane_tickets.gateway(),
                user,
                project,
                title=ENTRY_TICKET_TITLE.format(customer=customer.name, version=version.version_number),
                description=ENTRY_TICKET_TEXT.format(sentence=sentence),
                work_kind=TICKET_WORK_KIND,
                source="uat",
            )
        except PlaneError as exc:
            return f"Tiket sa nepodarilo založiť: {exc}"
        uat_tickets.link(
            db,
            project=project,
            ticket=ref,
            customer_id=customer.id,
            version_number=version.version_number,
            item=ENTRY_ITEM,
            user=user,
        )
        db.commit()
        return ENTRY_TICKET_SAID.format(identifier=ref.identifier)


def _entry_open(run_id: UUID) -> None:
    """DEV-1067 — Tester got in: the ticket an earlier run filed because it could not is closed in Plane, with when.
    One put into a version meanwhile is that version's; one Plane cannot close now stays open for the next run."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        open_link = _entry_link(db, run)
        if open_link is None:
            return
        if version_tickets.of_issue(db, open_link.plane_issue_id) is None:
            customer = db.get(Customer, run.customer_id)
            version = db.get(Version, run.version_id)
            state, sentence = ENTRY_WORKS
            try:
                plane = plane_tickets.gateway()
                if not version_tickets.closed_in_plane(plane, open_link.plane_issue_id, {}):
                    when = local_time(_now()).strftime("%d.%m.%Y o %H:%M")
                    plane.comment(
                        open_link.plane_issue_id,
                        sentence.format(customer=customer.name, version=version.version_number, when=when),
                    )
                    plane.set_state(open_link.plane_issue_id, state)
            except PlaneNotFound:
                pass
            except PlaneError:
                logger.warning("skusac: the entry ticket %s could not be closed", open_link.plane_identifier)
                return
        uat_tickets.mark_followed(db, [open_link.id])
        db.commit()


async def _run(run_id: UUID) -> None:
    live = _live[run_id]
    status, error, usage = FAILED, None, None
    ctx: Optional[_Context] = None
    later: list[_Later] = []
    try:
        # DEV-1333 — a run an update paused goes on in the place it held; any other waits for its turn (DEV-1112).
        held_at = await asyncio.to_thread(_paused_at, run_id)
        if held_at is None:
            await _gate.enter(run_id)
        else:
            _gate.admit(run_id, held_at)
        try:
            ctx, cards = await asyncio.to_thread(_load, run_id)
            ctx.secret_filter = SecretFilter([*ctx.secret_values, *ctx.passwords])
            usage = ctx.usage_before
            total = len(ctx.numbers) if ctx.numbers is not None else len(cards)
            if cards:
                usage = merge_usage(usage, await _get_in(ctx, live))
            # DEV-1333 — a run that goes on after an update has the rest of its time.
            budget = settings.skusac_run_seconds - ctx.spent_before
            deadline = time.monotonic() + budget
            ctx.ends_at = _now() + timedelta(seconds=budget)
            for index, (item, section) in enumerate(cards, 1):
                usage = merge_usage(usage, await _due(ctx, live, later, total, deadline, wait=False))
                # DEV-1333 — at a card's boundary the run pauses for an update; never while a card put off waits with
                # the app's settings it changed, which live only in this process (DEV-1088) — the update waits for it.
                if not later:
                    spent_so_far = settings.skusac_run_seconds - (deadline - time.monotonic())
                    held = await _pause_for_update(live, run_id, spent_so_far, usage)
                    deadline += held
                    ctx.ends_at += timedelta(seconds=held)
                if time.monotonic() > deadline:
                    reason = RUN_OUT_OF_TIME.format(minutes=settings.skusac_run_seconds // 60)
                    await asyncio.to_thread(
                        partial(_save, kind=REASON_TIME), run_id, item, None, reason, None, 0.0, None, ctx.secret_filter
                    )
                    continue
                await asyncio.to_thread(_set_current, run_id, item)
                number = ctx.numbers.get(item, index) if ctx.numbers is not None else index
                spent, put_off = await _card(ctx, live, section, number, total)
                usage = merge_usage(usage, spent)
                if put_off is not None:
                    later.append(put_off)
            usage = merge_usage(usage, await _due(ctx, live, later, total, deadline, wait=True))
        finally:
            await _gate.leave(run_id)
        status = RUN_DONE
    except asyncio.CancelledError:
        status = STOPPED
    except EntryClosed as exc:
        usage = merge_usage(usage, exc.usage)
        said = await asyncio.to_thread(_entry_ticket, run_id, str(exc))
        status, error = FAILED, f"{exc} {said}"
    except AccessTaken as exc:
        usage, status, error = merge_usage(usage, exc.usage), FAILED, str(exc)
        try:
            await asyncio.to_thread(_access_fault, run_id, exc)
        except Exception:  # noqa: BLE001 — the run still ends with its sentence
            logger.exception("skusac: run %s — the fault for the vendor could not be kept", run_id)
    except (BrowserUnavailable, accounts.AccountsUnavailable, agent.AgentUnavailable, SkusacRefused) as exc:
        status, error = FAILED, f"Tester nemôže pokračovať: {exc}"
    except build_db.BuildDatabaseUnavailable as exc:
        status, error = FAILED, f"Tester nemôže pokračovať: sieť karty sa nedá založiť ({exc})"
    except Exception:  # noqa: BLE001 — a run must not stay hanging
        logger.exception("skusac: run %s failed", run_id)
        status, error = FAILED, "Tester zlyhal na strane NEX Studio Visual. Podrobnosti sú v logu backendu."
    finally:
        if live.stop:
            status = STOPPED
        # DEV-1088 — a card put off the run did not come back to: its settings go back, it ends unfinished — DEV-1331:
        # as stopped when the Manažér stopped the run, else for the cockpit's fault that ended it.
        left_kind = REASON_STOPPED if status == STOPPED else REASON_COCKPIT
        for left in later:
            await asyncio.shield(_give_up(ctx, left, LATER_LEFT, left_kind))
        # DEV-1333 — the restart of an update ended this process while the run waited it out: it stays paused, and the
        # next backend lets it go on (:func:`paused`). A run the Manažér stopped meanwhile is stopped.
        if not live.paused or live.stop:
            await asyncio.to_thread(_finish, run_id, status, error, usage)
            # DEV-1331 — every card that did not pass goes into its group, with its one next step.
            await uat_card_decisions.settle_run(run_id, SessionLocal)
        _live.pop(run_id, None)


def _paused_at(run_id: UUID) -> Optional[str]:
    """DEV-1333 — the installation of a run an update paused (:func:`_installation`); ``None`` for any other run."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        if run is None or run.status != PAUSED:
            return None
        return _installation(db.get(Customer, run.customer_id))


async def _pause_for_update(live: _Live, run_id: UUID, spent: float, usage: Optional[UsageMetadata]) -> float:
    """DEV-1333 — at a card's boundary, while an update of NEX Studio Visual is under way: the run pauses — ``paused``
    with the time of its own it had spent and what its cards spent — and waits the update out here. The restart the
    update brings ends this process meanwhile and the next backend lets the run go on from its next card; an update
    withdrawn lets it go on here. Returns the seconds it waited (0 when no update is under way)."""
    if not await asyncio.to_thread(cockpit_update.announced):
        return 0.0
    live.paused = True  # before the record: a restart while it is written leaves the run to the next backend
    await _written(_mark, run_id, PAUSED, spent, usage)
    held = await cockpit_update.wait_out()
    live.paused = False
    await _written(_mark, run_id, RUNNING, None, usage)
    return held


async def _written(write: Callable[..., None], *args: Any) -> None:
    """DEV-1333 — a record of the run written off the loop is written before the run goes on, or ends: a run stopped or
    cut off while it is written waits for it, so what it ends with (:func:`_finish`) comes after it, never before."""
    job = asyncio.ensure_future(asyncio.to_thread(write, *args))
    try:
        await asyncio.shield(job)
    except asyncio.CancelledError:
        await job
        raise


def _mark(run_id: UUID, status: str, spent: Optional[float], usage: Optional[UsageMetadata]) -> None:
    """DEV-1333 — the run pauses (*spent* seconds of its time, *usage* of its cards so far) or goes on."""
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        run.status, run.current, run.spent_seconds = status, None, spent
        run.usage = _usage_payload(usage)
        db.commit()


def _usage_read(payload: Optional[Mapping[str, Any]]) -> Optional[UsageMetadata]:
    """DEV-1333 — what a paused run's cards had spent, read back from its record (:func:`_usage_payload`)."""
    if not payload:
        return None
    parts = [part for part in map(usage_ledger.UsagePart.from_payload, payload.get("parts") or []) if part is not None]
    if parts:
        return UsageMetadata.from_parts(parts)
    return UsageMetadata(
        input_tokens=int(payload.get("input_tokens") or 0),
        output_tokens=int(payload.get("output_tokens") or 0),
        model=payload.get("model"),
    )


@dataclass
class _Later:
    """DEV-1088 — a card put off: what the run needs to finish it, and the app's settings before it, which go back
    only when the card ends — what it waits for (the next run of a schedule, say) may need them. DEV-1094 — every part
    of the card, each put off, the latest last; the time, steps and spending of all of them."""

    section: uat_guide.Section
    index: int
    parts: list[tools.ComeBack]
    settings_before: Optional[dict[str, app_settings.Setting]]
    seconds: float
    steps: int
    usage: Optional[UsageMetadata]
    #: DEV-1286 — where the card sent a file before it was put off: remembered when the card passes at the end.
    mailed_to: Optional[str] = None
    #: DEV-1289 — the personal data of Tester's accounts before the card, which go back when it ends as its settings
    #: do; what to say when they could not be read.
    personal_before: Optional[dict[str, personal_state.Table]] = None
    personal_unread: str = ""
    #: DEV-1299 — the card switched the language of Tester's own account: it goes back when the card ends.
    language_changed: bool = False
    #: DEV-1331 — the writes the guard refused in the parts before, kept with the card's result when it ends.
    refused: tuple[str, ...] = ()

    @property
    def come_back(self) -> tools.ComeBack:
        return self.parts[-1]


def _changed_labels(
    container: Optional[str], before: Optional[dict[str, app_settings.Setting]], run_accounts: accounts.Accounts
) -> list[str]:
    """DEV-1088 — the labels of the app's settings a card put off left changed (never their values); ``[]`` when the
    app cannot say."""
    if container is None or before is None:
        return []
    try:
        changed = app_settings.changed(before, app_settings.read(container), run_accounts)
        return [was.label for was in changed.values()]
    except accounts.AccountsUnavailable:
        return []


def _note_come_back(run_id: UUID, item: str, come_back: tools.ComeBack, labels: list[str], times: int = 1) -> None:
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        mark = {
            "card": item,
            "at": come_back.at.isoformat(),
            "check": come_back.check,
            "settings": labels,
            "times": times,
        }
        run.come_backs = [*(c for c in (run.come_backs or []) if c.get("card") != item), mark]
        db.commit()


def _drop_come_back(run_id: UUID, item: str) -> None:
    with SessionLocal() as db:
        run = db.get(SkusacRun, run_id)
        run.come_backs = [c for c in (run.come_backs or []) if c.get("card") != item]
        db.commit()


async def _sleep(seconds: float) -> None:
    """A seam for the tests: how a run waits for a card put off."""
    await asyncio.sleep(seconds)


async def _give_up(ctx: _Context, later: _Later, reason: str, kind: str) -> None:
    """DEV-1088 — a card put off the run does not come back to: its settings go back, it is saved unfinished.
    DEV-1289 — its personal data too. DEV-1331 — *kind*: the kind of its reason."""
    put_back = ""
    if later.settings_before is not None and ctx.settings_container is not None:
        put_back = await asyncio.to_thread(
            app_settings.put_back, ctx.settings_container, later.settings_before, ctx.run_accounts
        )
    personal = await asyncio.to_thread(
        personal_state.put_back, ctx.settings_container, later.personal_before, ctx.run_accounts
    )
    put_back = " ".join(filter(None, [put_back, personal, later.personal_unread]))
    await asyncio.to_thread(_drop_come_back, ctx.run_id, later.section.title)
    await asyncio.to_thread(
        partial(_save, kind=kind, refused=later.refused),
        ctx.run_id,
        later.section.title,
        None,
        reason,
        None,
        later.seconds,
        later.usage,
        ctx.secret_filter,
        later.section,
        ctx.origins.get(later.section.title),
        put_back,
        later.steps,
    )


async def _due(
    ctx: _Context, live: _Live, later: list[_Later], total: int, deadline: float, wait: bool
) -> Optional[UsageMetadata]:
    """DEV-1088 — finish the cards put off whose time has come; with *wait*, every one, each at its time — one the run
    would wait for past its time is given up. Returns what they spent."""
    spent: Optional[UsageMetadata] = None
    while later:
        later.sort(key=lambda d: d.come_back.at)
        first = later[0]
        delay = (first.come_back.at - _now()).total_seconds()
        if delay > 0:
            if not wait:
                break
            if time.monotonic() + delay > deadline:
                later.pop(0)
                await _give_up(
                    ctx, first, LATER_OUT_OF_TIME.format(minutes=settings.skusac_run_seconds // 60), REASON_TIME
                )
                continue
            await asyncio.to_thread(_set_current, ctx.run_id, None)
            await _sleep(delay)
        later.pop(0)
        await asyncio.to_thread(_drop_come_back, ctx.run_id, first.section.title)
        await asyncio.to_thread(_set_current, ctx.run_id, first.section.title)
        used, again = await _card(ctx, live, first.section, first.index, total, first)
        spent = merge_usage(spent, used)
        if again is not None:
            # DEV-1094 — put off again when it was finished: the run comes back to it once more.
            later.append(again)
    return spent


async def _card(
    ctx: _Context,
    live: _Live,
    section: uat_guide.Section,
    index: int,
    total: int,
    finishing: Optional[_Later] = None,
) -> tuple[Optional[UsageMetadata], Optional[_Later]]:
    """Try one card and save its result — a card cut off is saved unfinished with why. DEV-1088 — a card the agent put
    off is not saved and its settings stay: it is returned, and the run finishes it later (*finishing*). Returns what
    it spent and the card put off."""
    started = time.monotonic()
    token = build_sandbox.turn_token()
    browser = FencedBrowser(ctx.hosts, run=token, guard=ctx.guard, engine=engine_for(card_words(section)))
    card: Optional[tools.CardSession] = None
    usage: Optional[UsageMetadata] = None
    reason = NO_RESULT
    # DEV-1331 — the kind of reason of a card left unfinished: an agent that ended without a result is the cockpit's.
    kind = REASON_COCKPIT
    server: Optional[McpServer] = None
    run_path: Optional[Path] = None
    network = agent.network_name(token)
    network_made = False
    closed: Optional[str] = None
    # DEV-1385 — Tester's person locked out after this card, while its administrator still gets in.
    lost: Optional[_Lost] = None
    # DEV-1067 — a card that failed and met a door closed to Tester was never tried: it gets no result.
    untried = False
    settings_before: Optional[dict[str, app_settings.Setting]] = finishing.settings_before if finishing else None
    personal_before = finishing.personal_before if finishing else None
    personal_unread = finishing.personal_unread if finishing else ""
    unprepared: Optional[tools.CardResult] = None
    prepared: Optional[str] = None
    failed = False
    later: Optional[_Later] = None
    try:
        if ctx.settings_container is not None and finishing is None:
            settings_before = await asyncio.to_thread(app_settings.read, ctx.settings_container)
        if finishing is None:
            # DEV-1289 — Tester's accounts' personal data, read before the program as the settings are.
            personal_before, personal_unread = await asyncio.to_thread(
                personal_state.read_before, ctx.settings_container, ctx.run_accounts
            )
        if section.programs and finishing is None:
            # DEV-1075 — after the settings are read: what the program changes in them goes back with the card's own.
            try:
                prepared = await asyncio.to_thread(
                    data_program.prepare,
                    ctx.backend_container,
                    section.programs,
                    ctx.test_sets[section.title],
                    section.title,
                )
            except data_program.DataNotPrepared as exc:
                # DEV-1129 — a program that failed is the project's preparation to fix, no backend the installation's
                # — DEV-1331: the cockpit's, which installed it.
                reason = REASON_COCKPIT if isinstance(exc, data_program.NoBackend) else REASON_DATA
                not_prepared = data_program.NOT_PREPARED.format(why=exc)
                unprepared = tools.CardResult(HUMAN, not_prepared, None, None, None, reason)
                return None, None
        history = await asyncio.to_thread(_history, ctx, section.title)
        held = await asyncio.to_thread(_held, ctx.run_id, section.title)
        await browser.start()
        browser.hide(*ctx.passwords)
        card = _card_session(browser, ctx, section, await asyncio.to_thread(_mailbox, ctx.run_id))
        card.parts = list(finishing.parts) if finishing else []
        card.mailed_to = finishing.mailed_to if finishing else None
        if ctx.ends_at is not None:
            card.come_back_until = min(_now() + timedelta(minutes=settings.skusac_come_back_minutes), ctx.ends_at)
        run_path = await asyncio.to_thread(agent.prepare_run_dir, token)

        async def on_step(tool: str, target: str) -> None:
            await asyncio.to_thread(_note_step, ctx.run_id, section.title, tool, target)

        server = McpServer(str(run_path / agent.SOCKET_NAME), tools.build_tools(card), ctx.secret_filter, on_step)
        await server.start()
        await build_db.create_fenced_network(network, agent.OWNER, token)
        network_made = True
        call = agent.CardCall(
            prompt=card_prompt(
                ctx,
                section,
                index,
                total,
                history,
                prepared,
                finishing.parts if finishing else None,
                card.mailbox,
                held,
            ),
            charter=CHARTER.read_text(encoding="utf-8"),
            session_id=uuid4(),
            model=settings.skusac_model or None,
            effort=settings.skusac_effort or None,
        )
        live.container = agent.container_name(token)
        try:
            usage, ended = await asyncio.wait_for(
                _stream(agent.run_argv(token=token, network=network, call=call), ctx.secret_filter),
                timeout=settings.skusac_card_seconds,
            )
            if card.result is None and ended:
                reason = f"{NO_RESULT} ({ended})"
        except asyncio.TimeoutError:
            reason, kind = CARD_OUT_OF_TIME.format(minutes=settings.skusac_card_seconds // 60), REASON_TIME
    except asyncio.CancelledError:
        reason, kind, failed = STOPPED_CARD, REASON_STOPPED, True
        raise
    except Exception as exc:
        failed = True
        said_plainly = (BrowserUnavailable, accounts.AccountsUnavailable, agent.AgentUnavailable)
        reason = f"Kartu sa nepodarilo vyskúšať: {exc if isinstance(exc, said_plainly) else 'chyba NEX Studio Visual'}"
        raise
    finally:
        if server is not None:
            await server.close()
        if live.container:
            await build_sandbox.reap_container(live.container)
            live.container = None
        if network_made:
            await build_db.remove_network(network)
        if run_path is not None:
            shutil.rmtree(run_path, ignore_errors=True)
        # DEV-1385 — the card's browser stays open past the put-back: the way in is asked in it after the card.
        try:
            result = card.result if card is not None else unprepared
            # DEV-1331 — what the guard refused in this part and in the parts before it.
            refused = (*(finishing.refused if finishing else ()), *browser.refused_writes)
            if not failed and card is not None and result is None and card.come_back is not None:
                # DEV-1088 — put off: not saved, its settings stay until it is finished.
                come_back = tools.ComeBack(
                    card.come_back.at, ctx.secret_filter(card.come_back.check), ctx.secret_filter(card.come_back.so_far)
                )
                # DEV-1094 — put off again when it was finished: all its parts so far go on with it.
                later = _Later(
                    section,
                    index,
                    [*(finishing.parts if finishing else []), come_back],
                    settings_before,
                    time.monotonic() - started + (finishing.seconds if finishing else 0.0),
                    card.steps + (finishing.steps if finishing else 0),
                    merge_usage(finishing.usage, usage) if finishing else usage,
                    card.mailed_to,
                    personal_before,
                    personal_unread,
                    language_changed=browser.language_changed or bool(finishing and finishing.language_changed),
                    refused=refused,
                )
                labels = await asyncio.to_thread(
                    _changed_labels, ctx.settings_container, settings_before, ctx.run_accounts
                )
                labels += await asyncio.to_thread(
                    personal_state.held, ctx.settings_container, personal_before, ctx.run_accounts
                )
                await asyncio.to_thread(_note_come_back, ctx.run_id, section.title, come_back, labels, len(later.parts))
            else:
                put_back = ""
                if settings_before is not None:
                    # DEV-1002 — whatever ended the card, what it changed in the app's settings goes back.
                    put_back = await asyncio.shield(
                        asyncio.to_thread(
                            app_settings.put_back, ctx.settings_container, settings_before, ctx.run_accounts
                        )
                    )
                # DEV-1289 — and what it changed in the personal data of Tester's accounts.
                personal = await asyncio.shield(
                    asyncio.to_thread(
                        personal_state.put_back, ctx.settings_container, personal_before, ctx.run_accounts
                    )
                )
                # DEV-1299 — and the language of Tester's own account, when the card switched it.
                language = ""
                if browser.language_changed or (finishing is not None and finishing.language_changed):
                    language = await asyncio.shield(
                        asyncio.to_thread(accounts.restore_language, ctx.doors, ctx.run_accounts)
                    )
                put_back = " ".join(filter(None, [put_back, personal, personal_unread, language]))
                if not failed and card is not None and ctx.entry is not None:
                    # DEV-1385 — after every card, once what it changed is put back: is Tester still let in? The door
                    # asked after a failed card only (DEV-1067) let a card that took the way in pass unseen.
                    closed, lost, untried, result = await _asked_after(ctx, browser, section.title, result)
                if not untried:
                    await asyncio.shield(
                        asyncio.to_thread(
                            partial(_save, kind=kind, refused=refused),
                            ctx.run_id,
                            section.title,
                            result,
                            reason,
                            card,
                            time.monotonic() - started + (finishing.seconds if finishing else 0.0),
                            merge_usage(finishing.usage, usage) if finishing else usage,
                            ctx.secret_filter,
                            section,
                            ctx.origins.get(section.title),
                            put_back,
                            finishing.steps if finishing else 0,
                        )
                    )
        finally:
            await browser.close()
    if closed is not None:
        raise EntryClosed(ctx.secret_filter(closed), usage)
    if lost is not None:
        # DEV-1385 — its administrator gives it back before the next card; AccessTaken when it cannot.
        try:
            usage = merge_usage(usage, await _give_back(ctx, live, lost))
        except (EntryClosed, AccessTaken) as exc:
            exc.usage = merge_usage(usage, exc.usage)
            raise
    return usage, later


async def _asked_after(
    ctx: _Context, browser: Any, title: str, result: Optional[tools.CardResult]
) -> tuple[Optional[str], Optional[_Lost], bool, Optional[tools.CardResult]]:
    """DEV-1385 — the way in asked after the card *title*, in its browser. Returns the run's sentence when the door is
    closed to Tester's administrator, whether the card met it untried (it failed: it gets no result), Tester's person
    the card locked out, and the card's result — a card that failed after it took the way in failed for Tester, never
    for the app."""
    assert ctx.entry is not None
    found = await entry.locked(browser, ctx.entry, ctx.run_accounts)
    failed_card = result is None or result.outcome == BROKEN
    if found is None:
        return None, None, False, result
    if not found.given_back_by_admin:
        return entry.CLOSED_AFTER.format(card=title, why=found.why), None, failed_card, result
    assert found.account is not None
    lost = _Lost(found, title, result.said if result is not None else "")
    if failed_card:
        taken = TAKEN_IN_CARD.format(username=found.account.username, why=found.why)
        result = tools.CardResult(HUMAN, f"{taken} {lost.said}".strip(), None, None, None, REASON_TESTER)
    return None, lost, False, result


async def _stream(argv: list[str], secret_filter: SecretFilter) -> tuple[Optional[UsageMetadata], str]:
    """Run the card's container and read its ``stream-json``. Returns what it spent and — when it ended badly — why,
    in a few words (the agent's own words stay with it; the result is what the tools recorded)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=agent_env(),
            limit=_STREAM_LINE_LIMIT,
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        raise agent.AgentUnavailable(f"docker CLI nie je k dispozícii ({exc})") from exc
    assert proc.stdout is not None and proc.stderr is not None
    stderr_task = asyncio.ensure_future(proc.stderr.read())
    usage: Optional[UsageMetadata] = None
    is_error, result_text = False, None
    try:
        async for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("{"):
                continue
            try:
                evt = json.loads(line)
            except ValueError:
                continue
            if not isinstance(evt, dict):
                continue
            await subscription_usage.note_event(evt)  # Tester spends the same subscription as the builds
            if evt.get("type") == "result":
                result_text = evt.get("result")
                is_error = bool(evt.get("is_error"))
                usage = claude_agent._usage_from(evt)
        await proc.wait()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    stderr_text = (await stderr_task).decode("utf-8", errors="replace").strip()
    if proc.returncode == 0 and not is_error:
        return usage, ""
    if build_sandbox.looks_unavailable(stderr_text):
        raise agent.AgentUnavailable(secret_filter(stderr_text)[:300])
    logger.warning("skusac: card session ended rc=%s stderr=%s", proc.returncode, secret_filter(stderr_text)[:500])
    detail = secret_filter(str(result_text or "")).strip()[:200] if is_error else ""
    return usage, detail or f"kód {proc.returncode}"
