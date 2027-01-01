"""After Tester UAT, every card that did not pass goes into one of five groups, each with its one next step (DEV-1331).

Director 01.01.2027: „Založím projekt, kokpit pekne vedie ma až do UAT testov. Potom však podľa výsledkov testov ja
neviem ako pokračovať. … Sprievodca bude musieť rozlíšiť, čo bude riešiť založením novej verzie a čo opravou kokpitu,
čo vlastne riešiš ty.“ Until now Dedo sorted the cards in the conversation; a person without him, or a firm with NEX
Studio Visual on its own server, had no one to do it. The groups, as the Director agreed to the plan:

1. a fault of the app — a new version with the ticket;
2. missing preparation — a new version fixes the test set (its data, a state UAT cannot make, Tester's own account);
3. a person's test — the steps and „Vyskúšané“;
4. outside the app — the customer's decision or setting, or „Vyskúša sa v PROD“ with a reason (Director 01.01.2027:
   „ok“ — only such a card, always with a reason);
5. a fault of the cockpit — reported to the cockpit's vendor by itself, and the person gets the person's test, so the
   cockpit's own error never holds the acceptance.

The rule is here and only here (:func:`classify`), pure — it reads the facts of one card and nothing else; where the
facts come from is :mod:`backend.services.uat_card_decisions`. A card whose only evidence is a result recorded before
Tester said the kind of its reason is left to the agent (``needs_agent``, :mod:`backend.services.uat_triage_agent`),
whose verdict a person confirms.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from backend.db.models.skusac import (
    BROKEN,
    HUMAN,
    PREPARATION_REASONS,
    REASON_COCKPIT,
    REASON_CONNECTION,
    REASON_DEVICE,
    REASON_JUDGEMENT,
    REASON_OUTSIDE,
    REASON_STOPPED,
    REASON_TESTER,
    REASON_TIME,
    UNFINISHED,
)
from backend.db.models.uat_check import POSTPONED, TESTED

GROUP_APP = 1
GROUP_PREPARATION = 2
GROUP_PERSON = 3
GROUP_OUTSIDE = 4
GROUP_COCKPIT = 5
GROUPS = (GROUP_APP, GROUP_PREPARATION, GROUP_PERSON, GROUP_OUTSIDE, GROUP_COCKPIT)

# The rules, by the names a stored decision keeps (``uat_card_decisions.rule``).
RULE_NOT_IN_GUIDE = "not_in_guide"
RULE_REFUSED_WRITE = "refused_write"
RULE_COCKPIT_ERROR = "cockpit_error"
RULE_OUT_OF_TIME = "out_of_time"
RULE_TESTER_LIMIT = "tester_limit"
RULE_PERSON_BROKEN = "person_broken"
RULE_TESTER_BROKEN = "tester_broken"
RULE_PREPARATION = "missing_preparation"
RULE_JUDGEMENT = "judgement"
RULE_DEVICE = "device"
RULE_CONNECTION = "connection"
RULE_OUTSIDE = "outside"
RULE_WAITS = "waits"
RULE_POSTPONED = "postponed"
#: A result recorded before Tester said the kind of its reason — the agent judges it, a person confirms.
RULE_OLD_RESULT = "old_result"
#: What the agent decided (:mod:`backend.services.uat_triage_agent`).
RULE_AGENT = "agent"
#: A person chose another group than the agent's, with why (:func:`backend.services.uat_card_decisions.decide`).
RULE_PERSON = "person"

# Why, in one sentence for the Manažér.
WHY_NOT_IN_GUIDE = "Tester skúšal kartu, ktorú návod verzie v UAT nemá — chyba NEX Studio Visual, nie aplikácie."
WHY_REFUSED_WRITE = "Stráž Testera zakázala krok karty — chyba NEX Studio Visual, nie aplikácie."
WHY_COCKPIT_ERROR = "Kartu sa nepodarilo vyskúšať pre chybu na strane NEX Studio Visual, nie aplikácie."
WHY_OUT_OF_TIME = "Testerovi došiel na kartu čas — chyba NEX Studio Visual, nie aplikácie."
WHY_TESTER_LIMIT = "Tester kartu svojím nástrojom či prehliadačom neurobí — chyba NEX Studio Visual, nie aplikácie."
WHY_PERSON_BROKEN = "Človek zapísal „Nefunguje“ — chybu opraví nová verzia."
WHY_TESTER_BROKEN = "Tester našiel chybu aplikácie — opraví ju nová verzia."
WHY_PREPARATION = "V UAT chýba príprava karty (údaje, stav či konto Testera) — doplní ju skúšobná sada novej verzie."
WHY_JUDGEMENT = "Kartu musí posúdiť človek — ako vyzerá, znie či pôsobí."
WHY_DEVICE = "Karta potrebuje zariadenie mimo prehliadača — vyskúša ju človek."
WHY_CONNECTION = "Karta potrebuje napojenie na iný systém — rozhodne alebo nastaví zákazník."
WHY_OUTSIDE = "Karta závisí od niečoho mimo aplikácie — rozhodne alebo nastaví zákazník."
WHY_WAITS = "Karta teraz čaká: {waiting}."
WHY_POSTPONED = "Skúšku odložil človek: {note}."
WHY_POSTPONED_SILENT = "Skúšku odložil človek."
WHY_OLD_RESULT = "Výsledok je zo skoršieho behu bez druhu dôvodu — posúdi ho agent a potvrdí človek."
WHY_PERSON = "Skupinu vybral človek: {reason}."


@dataclass(frozen=True)
class CardFacts:
    """What is known of one card of the acceptance at a customer after Tester UAT — the only input of the rule.

    The result is the card's latest of the customer's latest run (Director on the plan: only the latest run is sorted,
    nothing back in time); the record is the acceptance's (:func:`backend.services.uat_checks.acceptance_progress`)."""

    #: The card as the acceptance names it — „1.4.0: <nadpis>“ when it covers several versions.
    item: str
    #: The card as its guide titles it — what a result and a record carry.
    title: str
    #: The version whose guide the card is in.
    version_id: Optional[UUID] = None
    version_number: str = ""
    #: The guide in the code in UAT has the card — ``False`` only for a card the run tried that it does not have.
    in_guide: bool = True
    #: The acceptance's record: ``tested``, ``broken``, ``postponed``, or ``None`` without one.
    record: Optional[str] = None
    #: The record is a person's, not Tester's.
    by_person: bool = False
    #: The record's note — what broke, or why the person postponed the card.
    note: Optional[str] = None
    #: Why the card waits now (another app not yet in UAT, a day still ahead), ``None`` when it does not.
    waiting: Optional[str] = None
    #: The latest run's result of the card: ``tested``, ``broken``, ``human``, ``unfinished``; ``None`` without one.
    outcome: Optional[str] = None
    reason: Optional[str] = None
    #: The writes the guard of Tester's browser refused during the card.
    refused: tuple[str, ...] = ()
    said: Optional[str] = None
    quote: Optional[str] = None
    result_id: Optional[UUID] = None
    run_id: Optional[UUID] = None
    #: The ticket the result filed — „Nefunguje v UAT“ of a broken card, „Chýba príprava v UAT“ of an unprepared one.
    ticket: Optional[str] = None
    #: The live run has yet to try the card — nothing to sort until it has.
    still_tried: bool = False
    #: What the card asks, from its guide in UAT — the agent's evidence (:mod:`backend.services.uat_triage_agent`).
    steps: tuple[str, ...] = ()
    expected: tuple[str, ...] = ()


@dataclass(frozen=True)
class Verdict:
    """The group of a card, the rule that put it there and why; ``group`` is ``None`` only while the agent is to judge
    the card (``needs_agent``)."""

    group: Optional[int]
    rule: str
    why: str
    needs_agent: bool = False


def classify(facts: CardFacts) -> Optional[Verdict]:
    """The group of a card that did not pass; ``None`` for a card with nothing to sort — green, still to be tried by
    the live run, or with nothing found about it yet (no record, no wait, no result: the next step is a run of Tester).

    In this order, the first that holds:

    * a person's „Nefunguje“ — a fault of the app (1): a person tried the card, whatever the Tester met before;
    * a fault of the cockpit (5): a card the guide in UAT does not have, a write the guard refused, a card the cockpit
      could not try or whose time ran out, a step Tester's own tool cannot do;
    * Tester's „Nefunguje“ — a fault of the app (1); the agent never gets a second opinion on it;
    * missing preparation (2): its data, a state UAT cannot make, Tester's own account;
    * a person's test (3): a judgement that belongs to a person, a device;
    * outside the app (4): a connection to another system, something outside the app, a wait for another app or a
      day, a person's postponement — after missing preparation, so a card the test set lacks never leaves for PROD;
    * a result recorded before the kinds of reasons were kept — the agent (``needs_agent``).
    """
    if facts.still_tried or facts.record == TESTED:
        return None
    if facts.by_person and facts.record == BROKEN:
        return Verdict(GROUP_APP, RULE_PERSON_BROKEN, WHY_PERSON_BROKEN)
    cockpit = _cockpit_fault(facts)
    if cockpit is not None:
        return cockpit
    if facts.record == BROKEN or facts.outcome == BROKEN:
        return Verdict(GROUP_APP, RULE_TESTER_BROKEN, WHY_TESTER_BROKEN)
    if facts.reason in PREPARATION_REASONS:
        return Verdict(GROUP_PREPARATION, RULE_PREPARATION, WHY_PREPARATION)
    if facts.reason == REASON_JUDGEMENT:
        return Verdict(GROUP_PERSON, RULE_JUDGEMENT, WHY_JUDGEMENT)
    if facts.reason == REASON_DEVICE:
        return Verdict(GROUP_PERSON, RULE_DEVICE, WHY_DEVICE)
    if facts.reason == REASON_CONNECTION:
        return Verdict(GROUP_OUTSIDE, RULE_CONNECTION, WHY_CONNECTION)
    if facts.reason == REASON_OUTSIDE:
        return Verdict(GROUP_OUTSIDE, RULE_OUTSIDE, WHY_OUTSIDE)
    if facts.waiting:
        return Verdict(GROUP_OUTSIDE, RULE_WAITS, WHY_WAITS.format(waiting=_sentence(facts.waiting)))
    if facts.record == POSTPONED:
        why = WHY_POSTPONED.format(note=_sentence(facts.note)) if facts.note else WHY_POSTPONED_SILENT
        return Verdict(GROUP_OUTSIDE, RULE_POSTPONED, why)
    if facts.outcome in (HUMAN, UNFINISHED) and facts.reason != REASON_STOPPED:
        return Verdict(None, RULE_OLD_RESULT, WHY_OLD_RESULT, needs_agent=True)
    return None


def _cockpit_fault(facts: CardFacts) -> Optional[Verdict]:
    """Group 5 — the cockpit's own fault, which no new version of the app fixes."""
    if not facts.in_guide:
        return Verdict(GROUP_COCKPIT, RULE_NOT_IN_GUIDE, WHY_NOT_IN_GUIDE)
    if facts.refused:
        return Verdict(GROUP_COCKPIT, RULE_REFUSED_WRITE, WHY_REFUSED_WRITE)
    if facts.reason == REASON_COCKPIT:
        return Verdict(GROUP_COCKPIT, RULE_COCKPIT_ERROR, WHY_COCKPIT_ERROR)
    if facts.reason == REASON_TIME:
        return Verdict(GROUP_COCKPIT, RULE_OUT_OF_TIME, WHY_OUT_OF_TIME)
    if facts.reason == REASON_TESTER:
        return Verdict(GROUP_COCKPIT, RULE_TESTER_LIMIT, WHY_TESTER_LIMIT)
    return None


def _sentence(text: str) -> str:
    """*text* inside a sentence that ends with its own period."""
    return " ".join(text.split()).rstrip(".")
