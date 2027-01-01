"""The cards of an acceptance after Tester UAT, each in its group with why (DEV-1331) — the facts the rule reads, the
decisions it could not make alone, and the sorting at the end of every run.

The rule is :func:`backend.services.uat_triage.classify`; this module gathers what it reads, one :class:`CardFacts` per
card of the acceptance (:func:`card_facts`), and lays the stored decisions over its verdicts (:func:`triage`). Director
on the plan, 01.01.2027: only the customer's latest run is sorted, nothing back in time — a card's result is the
latest of that run, a decision belongs to the run whose result it judged.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional
from uuid import UUID

from sqlalchemy import exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from backend.config.settings import settings
from backend.db.models.cockpit_fault import CockpitFault
from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.skusac import HUMAN, LIVE, REASON_OTHER, UNFINISHED, SkusacResult, SkusacRun
from backend.db.models.uat_card_decision import BY_AGENT, BY_PERSON, BY_RULE, UatCardDecision
from backend.db.models.uat_check import TICKET_BROKEN, TICKET_PREPARATION, UatTicket
from backend.db.models.versions import Version
from backend.services import (
    claude_agent,
    delivery_statement,
    deploy,
    uat_checks,
    uat_guide,
    uat_next_step,
    uat_triage_agent,
    vendor_report,
)
from backend.services.claude_agent import ClaudeAgentError
from backend.services.uat_checks import title_key
from backend.services.uat_triage import (
    GROUP_APP,
    GROUP_COCKPIT,
    GROUP_PREPARATION,
    GROUPS,
    RULE_COCKPIT_ERROR,
    RULE_NOT_IN_GUIDE,
    RULE_OUT_OF_TIME,
    RULE_PERSON,
    RULE_REFUSED_WRITE,
    RULE_TESTER_LIMIT,
    WHY_PERSON,
    CardFacts,
    Verdict,
    classify,
)

logger = logging.getLogger(__name__)

#: DEV-1331 — why a person's decision about the group of a card is refused (:func:`decide`).
NO_SUCH_CARD = "Karta po Testerovi UAT nečaká na zaradenie — obnov stránku."
NOT_THE_AGENTS = "Skupinu karty určilo pravidlo z výsledku Testera UAT — zmeniť ju nemožno."
NOTHING_TO_CONFIRM = "Agent kartu ešte neposúdil — nie je čo potvrdiť. Skupinu môžeš vybrať sám, s dôvodom."
OTHER_GROUP_WITHOUT_WHY = "Napíš, prečo karta patrí do tejto skupiny."
NO_SUCH_GROUP = (
    "Skupiny sú Chyba aplikácie, Chýba príprava, Skúška pre človeka, Mimo aplikácie a Chyba NEX Studio Visual."
)
AGENT_FAILED = "Agent, ktorý posudzuje skupinu karty po Testerovi UAT, neodpovedal: {error}"
NO_VERDICT = "Agent nezaradil kartu „{card}“ do žiadnej skupiny — skúsi sa znova."
#: How long a pass waits on gathering the cards to judge.
GATHER_CAP_SECONDS = 300

#: A fault of the cockpit as its vendor reads it (:mod:`backend.services.vendor_report`) — what happened, by the rule.
FAULT_TITLE = "Tester UAT: {what} — karta „{card}“"
FAULT_WHAT = {
    RULE_NOT_IN_GUIDE: "skúšal kartu, ktorú návod v UAT nemá",
    RULE_REFUSED_WRITE: "stráž zakázala krok karty",
    RULE_COCKPIT_ERROR: "karta sa nevyskúšala pre chybu NEX Studio Visual",
    RULE_OUT_OF_TIME: "došiel čas",
    RULE_TESTER_LIMIT: "nástroj Testera kartu neurobí",
}
FAULT_ANY = "chyba NEX Studio Visual"


@dataclass(frozen=True)
class SortedCard:
    """A card of the acceptance in its group — ``verdict.group`` is ``None`` while the agent is yet to judge it."""

    facts: CardFacts
    verdict: Verdict
    decided_by: str
    #: A person confirmed the group — always for a person's own choice; never yet for the agent's verdict.
    confirmed: bool


def card_facts(
    db: Session,
    customer: Customer,
    project: Project,
    version_number: str,
    parts: Optional[list[tuple[str, uat_checks.Progress]]] = None,
) -> list[CardFacts]:
    """What is known of each card of the acceptance of *version_number* at *customer* (:mod:`backend.services.
    uat_triage`): the acceptance's record and wait (:func:`backend.services.uat_checks.acceptance_parts`), the card's
    result in the customer's latest run of the version on UAT, and its steps in the guide as the code in UAT has it.

    A result of that run whose card no guide in the code in UAT has is a card too — one the cockpit should never have
    tried (``in_guide`` false); told only when the guide of the version on UAT can be read. *parts* — the acceptance
    read already (:func:`backend.services.uat_checks.acceptance_parts`), so it is not read twice."""
    if parts is None:
        parts = uat_checks.acceptance_parts(db, customer, project, version_number)
    if not parts:
        return []
    numbers = [number for number, _found in parts]
    versions = {
        v.version_number: v
        for v in db.execute(
            select(Version).where(Version.project_id == project.id, Version.version_number.in_(numbers))
        ).scalars()
    }
    on_uat = versions[numbers[-1]]
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, on_uat, repo)
    guides = {number: _sections(repo, number, sha) for number in numbers}
    run = _latest_run(db, customer.id, on_uat.id)
    results = _latest_results(db, run.id) if run is not None else {}
    still = (
        {title_key(card) for card in uat_checks.still_to_try(list(run.cards or []), _done(results), run.status)}
        if run is not None
        else set()
    )
    # The run tries a card of the version on UAT once, as the version's — the same title carried from an earlier one
    # is that card (``runner.cards_to_try``); so a result belongs to the latest version that has the card.
    owner: dict[str, str] = {}
    for number, found in reversed(parts):
        for title in found.items:
            owner.setdefault(title_key(title), number)

    def named(number: str, title: str) -> str:
        return f"{number}: {title}" if len(parts) > 1 else title

    out: list[CardFacts] = []
    for number, found in parts:
        sections = guides[number] or {}
        for title in found.items:
            key = title_key(title)
            result = results.get(key) if owner[key] == number else None
            check = found.checks.get(title)
            section = sections.get(key)
            out.append(
                CardFacts(
                    item=named(number, title),
                    title=title,
                    version_id=versions[number].id,
                    version_number=number,
                    record=check.status if check is not None else None,
                    by_person=check is not None and check.skusac_result_id is None,
                    note=check.note if check is not None else None,
                    waiting=found.waiting.get(title),
                    still_tried=key in still,
                    steps=tuple(section.steps) if section is not None else (),
                    expected=tuple(section.expected) if section is not None else (),
                    **_evidence(result),
                )
            )
    if run is not None and guides[numbers[-1]] is not None:
        known = set(owner) | {key for sections in guides.values() for key in sections or ()}
        if any(key not in known for key in results):
            known |= _other_guides(db, project, repo, sha, read=set(numbers))
        for key, result in results.items():
            if key not in known:
                out.append(
                    CardFacts(
                        item=named(numbers[-1], result.item),
                        title=result.item,
                        version_id=on_uat.id,
                        version_number=numbers[-1],
                        in_guide=False,
                        **_evidence(result),
                    )
                )
    return out


def triage(
    db: Session,
    customer: Customer,
    project: Project,
    version_number: str,
    parts: Optional[list[tuple[str, uat_checks.Progress]]] = None,
) -> list[SortedCard]:
    """The cards of the acceptance with nothing to sort left out, each in its group: a person's choice for the run
    first, then the rule — and the agent's verdict only for a card the rule leaves to it."""
    facts = card_facts(db, customer, project, version_number, parts)
    if not facts:
        return []
    stored: dict[tuple, dict[str, UatCardDecision]] = {}
    for row in db.execute(
        select(UatCardDecision).where(
            UatCardDecision.customer_id == customer.id,
            UatCardDecision.version_id.in_(list({f.version_id for f in facts})),
        )
    ).scalars():
        stored.setdefault((row.version_id, title_key(row.item), row.run_id), {})[row.decided_by] = row
    out: list[SortedCard] = []
    for card in facts:
        verdict = classify(card)
        if verdict is None:
            continue
        rows = stored.get((card.version_id, title_key(card.title), card.run_id), {})
        out.append(_decided(card, verdict, rows))
    return out


def _decided(card: CardFacts, verdict: Verdict, rows: dict[str, UatCardDecision]) -> SortedCard:
    person, rule, agent = rows.get(BY_PERSON), rows.get(BY_RULE), rows.get(BY_AGENT)
    if person is not None:
        return SortedCard(card, Verdict(person.group, person.rule, person.why), BY_PERSON, True)
    if verdict.needs_agent and agent is not None:
        return SortedCard(card, Verdict(agent.group, agent.rule, agent.why), BY_AGENT, agent.confirmed_at is not None)
    confirmed = (
        rule is not None and (rule.group, rule.rule) == (verdict.group, verdict.rule) and bool(rule.confirmed_at)
    )
    return SortedCard(card, verdict, BY_AGENT if verdict.needs_agent else BY_RULE, confirmed)


@dataclass(frozen=True)
class AfterTester:
    """DEV-1331 — the acceptance at a customer after Tester UAT, as the UAT page and the Sprievodca read it: where the
    latest run stands, whether anything holds the acceptance, every sorted card with its tickets and the fault of the
    cockpit it reported, and the cards nothing was found about yet."""

    version_number: str
    #: :data:`backend.services.uat_next_step.RUN_NONE` / ``RUN_LIVE`` / ``RUN_ENDED``.
    run: str
    ready: bool
    cards: list[SortedCard]
    #: By the card's name in the acceptance (``facts.item``): the tickets a new version takes for it, oldest first.
    tickets: dict[str, tuple[str, ...]]
    #: By the card's name: what the cockpit's vendor calls its fault, once it has it.
    faults: dict[str, Optional[str]]
    untried: tuple[str, ...]


def after_tester(db: Session, customer: Customer, project: Project, version_number: str) -> Optional[AfterTester]:
    """The acceptance of *version_number* — the version on the customer's UAT — after Tester UAT (:class:`AfterTester`);
    ``None`` when the customer's UAT does not try it. The acceptance is read once, for the sorting and its refusal."""
    parts = uat_checks.acceptance_parts(db, customer, project, version_number)
    if not parts:
        return None
    on_uat = db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == parts[-1][0])
    ).scalar_one_or_none()
    if on_uat is None:
        return None
    run = _latest_run(db, customer.id, on_uat.id)
    found = uat_checks.combine(parts)
    cards = triage(db, customer, project, version_number, parts)
    named = {card.facts.item for card in cards}
    return AfterTester(
        version_number=on_uat.version_number,
        run=uat_next_step.RUN_NONE
        if run is None
        else uat_next_step.RUN_LIVE
        if run.status in LIVE
        else uat_next_step.RUN_ENDED,
        ready=uat_checks.acceptance_refusal(found) is None,
        cards=cards,
        tickets=_tickets(db, customer.id, cards),
        faults=_faults(db, cards),
        untried=tuple(item for item in found.untested if item not in named),
    )


def standing_of(found: AfterTester, customer: str) -> uat_next_step.Standing:
    """What the sentence of the acceptance reads (:func:`backend.services.uat_next_step.standing_sentence`)."""
    return uat_next_step.Standing(
        customer=customer,
        version_number=found.version_number,
        run=found.run,
        ready=found.ready,
        cards=tuple(
            uat_next_step.StandingCard(
                title=card.facts.title,
                group=card.verdict.group,
                step=uat_next_step.step_of(card.verdict.group, card.decided_by, card.confirmed),
                tickets=found.tickets.get(card.facts.item, ()),
                version_number=card.facts.version_number,
            )
            for card in found.cards
        ),
        untried=found.untried,
    )


def _tickets(db: Session, customer_id: UUID, cards: list[SortedCard]) -> dict[str, tuple[str, ...]]:
    """The open tickets of each card of group 1 („Nefunguje v UAT“ — a person's or Tester's) and 2 („Chýba príprava v
    UAT“), and the one its result names, once each."""
    kinds = {GROUP_APP: TICKET_BROKEN, GROUP_PREPARATION: TICKET_PREPARATION}
    wanted = [card for card in cards if card.verdict.group in kinds]
    if not wanted:
        return {}
    open_: dict[tuple, list[str]] = {}
    for row in db.execute(
        select(UatTicket)
        .where(
            UatTicket.customer_id == customer_id,
            UatTicket.version_id.in_(list({card.facts.version_id for card in wanted})),
            UatTicket.followed_at.is_(None),
        )
        .order_by(UatTicket.created_at, UatTicket.id)
    ).scalars():
        open_.setdefault((row.version_id, title_key(row.item), row.kind), []).append(row.plane_identifier)
    out: dict[str, tuple[str, ...]] = {}
    for card in wanted:
        facts = card.facts
        found = open_.get((facts.version_id, title_key(facts.title), kinds[card.verdict.group]), [])
        named = [facts.ticket] if facts.ticket else []
        out[facts.item] = tuple(dict.fromkeys([*found, *named]))
    return out


def _faults(db: Session, cards: list[SortedCard]) -> dict[str, Optional[str]]:
    """What the cockpit's vendor calls the fault each card of group 5 reported — ``None`` until it has it."""
    prints = {
        card.facts.item: vendor_report.fingerprint(card.verdict.rule, card.facts.version_id, card.facts.title)
        for card in cards
        if card.verdict.group == GROUP_COCKPIT
    }
    if not prints:
        return {}
    refs = dict(
        db.execute(
            select(CockpitFault.fingerprint, CockpitFault.vendor_ref).where(
                CockpitFault.fingerprint.in_(list(prints.values()))
            )
        ).all()
    )
    return {item: refs.get(print_) for item, print_ in prints.items()}


def left_to_a_person(card: SortedCard) -> bool:
    """The rule left the card to the agent — a person may confirm its verdict or choose another group (:func:`decide`);
    a group the rule gave is the rule's."""
    verdict = classify(card.facts)
    return verdict is not None and verdict.needs_agent


class DecisionRefused(ValueError):
    """Why a person's decision about a card's group is refused — the sentence the person reads."""


def decide(
    db: Session,
    customer: Customer,
    project: Project,
    card_version: str,
    title: str,
    user_id: UUID,
    *,
    group: Optional[int] = None,
    reason: Optional[str] = None,
) -> SortedCard:
    """DEV-1331 — a person's decision about the group of a card the rule leaves to the agent, in the customer's latest
    run: *group* ``None`` confirms the agent's verdict (and takes back the person's own other group), a group with
    *reason* is the person's choice — stored as the person's, confirmed. A card the rule sorted is the rule's. A fault
    of the cockpit decided so goes to the cockpit's vendor at once (:func:`_report`).

    Raises:
        DecisionRefused: the card is not the agent's, nothing to confirm, a group without why or no such group —
            always before anything is written."""
    if group is not None and group not in GROUPS:
        raise DecisionRefused(NO_SUCH_GROUP)
    on_uat = deploy.current_version(db, customer.id, "uat")
    card = next(
        (
            c
            for c in (triage(db, customer, project, on_uat) if on_uat else [])
            if c.facts.version_number == card_version and title_key(c.facts.title) == title_key(title)
        ),
        None,
    )
    if card is None:
        raise DecisionRefused(NO_SUCH_CARD)
    facts = card.facts
    if not left_to_a_person(card):
        raise DecisionRefused(NOT_THE_AGENTS)
    rows = {
        row.decided_by: row
        for row in db.execute(
            select(UatCardDecision).where(
                UatCardDecision.customer_id == customer.id,
                UatCardDecision.version_id == facts.version_id,
                UatCardDecision.run_id == facts.run_id,
            )
        ).scalars()
        if title_key(row.item) == title_key(facts.title)
    }
    now = datetime.now(timezone.utc)
    if group is None:
        agent = rows.get(BY_AGENT)
        if agent is None:
            raise DecisionRefused(NOTHING_TO_CONFIRM)
        agent.confirmed_by, agent.confirmed_at = user_id, now
        if BY_PERSON in rows:
            db.delete(rows[BY_PERSON])
    else:
        why = (reason or "").strip()
        if not why:
            raise DecisionRefused(OTHER_GROUP_WITHOUT_WHY)
        db.execute(
            insert(UatCardDecision)
            .values(
                customer_id=customer.id,
                version_id=facts.version_id,
                item=facts.title,
                run_id=facts.run_id,
                group=group,
                rule=RULE_PERSON,
                why=WHY_PERSON.format(reason=why.rstrip(".")),
                decided_by=BY_PERSON,
                confirmed_by=user_id,
                confirmed_at=now,
                override_reason=why,
            )
            .on_conflict_do_update(
                constraint="uq_uat_card_decisions_card",
                set_={
                    "group": group,
                    "why": WHY_PERSON.format(reason=why.rstrip(".")),
                    "confirmed_by": user_id,
                    "confirmed_at": now,
                    "override_reason": why,
                },
            )
        )
    db.flush()
    decided = next(
        c
        for c in triage(db, customer, project, on_uat)
        if c.facts.version_number == card_version and title_key(c.facts.title) == title_key(title)
    )
    run = db.get(SkusacRun, facts.run_id) if facts.run_id is not None else None
    _report(db, run, [decided])
    return decided


async def settle_run(run_id: UUID, session_factory: Callable[[], Session]) -> None:
    """At the end of a run of Tester UAT: its cards are sorted into their groups, and a fault of the cockpit among them
    is kept for the cockpit's vendor (:func:`_report`). Never raises — a run that ended must not fail for what comes
    after it."""
    try:
        await asyncio.to_thread(_sort, run_id, session_factory)
    except Exception:  # noqa: BLE001 — the run is over; the sorting is read again on the next
        logger.exception("skusac: the cards of run %s could not be sorted", run_id)


def _sort(run_id: UUID, session_factory: Callable[[], Session]) -> None:
    with session_factory() as db:
        sorted_ = _sorted_for_run(db, run_id)
        _report(db, db.get(SkusacRun, run_id), sorted_)
        db.commit()
        if sorted_:
            counts = Counter(card.verdict.group for card in sorted_)
            logger.info(
                "skusac: run %s sorted its cards into groups %s", run_id, dict(sorted(counts.items(), key=_group_order))
            )


def _report(db: Session, run: Optional[SkusacRun], sorted_: list[SortedCard]) -> None:
    """DEV-1331 — a fault of the cockpit (group 5) is kept for its vendor, once: decided by the rule or by a person, or
    the agent's verdict a person confirmed — never the agent's alone."""
    for card in sorted_:
        if card.verdict.group != GROUP_COCKPIT or (card.decided_by == BY_AGENT and not card.confirmed):
            continue
        facts = card.facts
        vendor_report.enqueue(
            db,
            kind=card.verdict.rule,
            version_id=facts.version_id,
            card=facts.title,
            title=FAULT_TITLE.format(what=FAULT_WHAT.get(card.verdict.rule, FAULT_ANY), card=facts.title),
            body=_fault_text(card),
            customer_id=run.customer_id if run is not None else None,
            reported_by=run.started_by if run is not None else None,
        )


def _fault_text(card: SortedCard) -> str:
    """What the vendor reads of a fault of the cockpit: why, the card and the version whose guide it is in, the
    cockpit's version and what Tester found — no installation, no customer."""
    facts = card.facts
    lines = [
        card.verdict.why,
        "",
        f"Karta: „{facts.title}“ z návodu verzie {facts.version_number}",
        f"NEX Studio Visual: {settings.app_version}",
    ]
    if facts.said:
        lines.append(f"Čo Tester zapísal: {facts.said}")
    if facts.quote:
        lines.append(f"Citát z obrazovky: {facts.quote}")
    if facts.refused:
        lines.append(f"Kroky, ktoré stráž zakázala: {', '.join(facts.refused)}")
    return "\n".join(lines)


def _sorted_for_run(db: Session, run_id: UUID) -> list[SortedCard]:
    """The cards of the acceptance the run tried — of the version on UAT it ran for — sorted; none when the run is no
    longer the customer's latest (a newer one sorts them)."""
    run = db.get(SkusacRun, run_id)
    if run is None:
        return []
    latest = _latest_run(db, run.customer_id, run.version_id)
    customer = db.get(Customer, run.customer_id)
    version = db.get(Version, run.version_id)
    if latest is None or latest.id != run.id or customer is None or version is None:
        return []
    return triage(db, customer, db.get(Project, customer.project_id), version.version_number)


async def judge_rest(db: Session) -> list[str]:
    """One pass of the agent over the cards the rule leaves to it (:func:`left_to_agent`): each verdict is kept for a
    person to confirm (``decided_by`` agent, not confirmed). A question the agent cannot answer ends the pass — the
    next tries again. The sentences of what did not go."""
    from backend.core.offload import run_blocking

    waiting = await run_blocking(left_to_agent, db, settings.uat_triage_cards_at_once, cap=GATHER_CAP_SECONDS)
    warnings: list[str] = []
    for customer_id, facts in waiting:
        try:
            verdict = await uat_triage_agent.judge(facts)
        except ClaudeAgentError as exc:
            warnings.append(AGENT_FAILED.format(error=exc))
            break
        if verdict is None:
            warnings.append(NO_VERDICT.format(card=facts.item))
            continue
        db.execute(
            insert(UatCardDecision)
            .values(
                customer_id=customer_id,
                version_id=facts.version_id,
                item=facts.title,
                run_id=facts.run_id,
                group=verdict.group,
                rule=verdict.rule,
                why=verdict.why,
                decided_by=BY_AGENT,
            )
            .on_conflict_do_nothing(constraint="uq_uat_card_decisions_card")
        )
        db.commit()
    return warnings


def left_to_agent(db: Session, limit: int) -> list[tuple[UUID, CardFacts]]:
    """At most *limit* cards the agent is yet to judge, each with its customer: of a result Tester recorded before it
    said the kind of its reason, not judged yet, in the customer's latest run of the version on its UAT now."""
    newer = aliased(SkusacRun)
    unjudged = (
        select(SkusacResult.run_id)
        .where(
            SkusacResult.outcome.in_((HUMAN, UNFINISHED)),
            or_(SkusacResult.reason.is_(None), SkusacResult.reason == REASON_OTHER),
            ~exists().where(
                UatCardDecision.run_id == SkusacResult.run_id,
                UatCardDecision.item == SkusacResult.item,
                UatCardDecision.decided_by == BY_AGENT,
            ),
        )
        .distinct()
    )
    runs = db.execute(
        select(SkusacRun)
        .where(
            SkusacRun.id.in_(unjudged),
            SkusacRun.status.notin_(LIVE),
            ~exists().where(
                newer.customer_id == SkusacRun.customer_id,
                newer.version_id == SkusacRun.version_id,
                newer.created_at > SkusacRun.created_at,
            ),
        )
        .order_by(SkusacRun.created_at)
    ).scalars()
    out: list[tuple[UUID, CardFacts]] = []
    for run in runs:
        customer = db.get(Customer, run.customer_id)
        version = db.get(Version, run.version_id)
        project = db.get(Project, customer.project_id)
        on_uat = deploy.uat_versions_to_test(db, project, customer.id)
        if not on_uat or on_uat[-1] != version.version_number:
            continue
        for card in triage(db, customer, project, version.version_number):
            if card.verdict.needs_agent:
                out.append((customer.id, card.facts))
                if len(out) >= limit:
                    return out
    return out


def _group_order(counted: tuple) -> int:
    """The groups in their order, the cards the agent is yet to judge last."""
    return counted[0] or len(GROUPS) + 1


def _latest_run(db: Session, customer_id: UUID, version_id: UUID) -> Optional[SkusacRun]:
    return (
        db.execute(
            select(SkusacRun)
            .where(SkusacRun.customer_id == customer_id, SkusacRun.version_id == version_id)
            .order_by(SkusacRun.created_at.desc())
        )
        .scalars()
        .first()
    )


def _latest_results(db: Session, run_id: UUID) -> dict[str, SkusacResult]:
    """The run's latest result of each card, by its title."""
    out: dict[str, SkusacResult] = {}
    for result in db.execute(
        select(SkusacResult).where(SkusacResult.run_id == run_id).order_by(SkusacResult.created_at)
    ).scalars():
        out[title_key(result.item)] = result
    return out


def _done(results: dict[str, SkusacResult]) -> set[str]:
    return {result.item for result in results.values()}


def _other_guides(db: Session, project: Project, repo, sha: Optional[str], read: set[str]) -> set[str]:
    """The cards of the guides of the project's other versions — *read* are read already — as the code in UAT has them.

    Tester tries cards of the versions before the acceptance too (an earlier version's, accepted already); such a card
    is in a guide in the code in UAT, so it is not one the cockpit should never have tried. NEX Dualbook 0.8.5 at ICC,
    01.01.2027: 34 cards of 0.1.0 to 0.8.4 the run tried were sorted as the cockpit's fault, green ones too. Read only
    when a result's card is in none of the acceptance's guides — the UAT page reads no more for a run without one."""
    keys: set[str] = set()
    for version in db.execute(select(Version).where(Version.project_id == project.id)).scalars():
        if version.version_number in read:
            continue
        found = uat_guide.for_commit(repo, version.version_number, sha, earlier=version.graduated_from)
        if found.source == uat_guide.GUIDE:
            keys |= {title_key(section.title) for section in found.guide.sections}
    return keys


def _sections(repo, number: str, sha: Optional[str]) -> Optional[dict[str, uat_guide.Section]]:
    """The guide of *number* as the code in UAT has it, its cards by title; ``None`` when that code has none."""
    found = uat_guide.for_commit(repo, number, sha)
    if found.source != uat_guide.GUIDE:
        return None
    return {title_key(section.title): section for section in found.guide.sections}


def _evidence(result: Optional[SkusacResult]) -> dict:
    """What a card's result gives its facts."""
    if result is None:
        return {}
    return {
        "outcome": result.outcome,
        "reason": result.reason,
        "refused": tuple(result.refused or ()),
        "said": result.said,
        "quote": result.quote,
        "result_id": result.id,
        "run_id": result.run_id,
        "ticket": result.ticket,
    }
