"""After Tester UAT: the one next step of every card that did not pass, and of the whole acceptance (DEV-1331).

Director 01.01.2027: „Založím projekt, kokpit pekne vedie ma až do UAT testov. Potom však podľa výsledkov testov ja
neviem ako pokračovať.“ The rule sorts each card into its group (:func:`backend.services.uat_triage.classify`); this
module says, in the person's words, what the person does next — on each card (:func:`card_step`) and for the whole
acceptance at one customer in one sentence (:func:`standing_sentence`), the same sentence on the Sprievodca bar and
above the cards of the UAT page. Pure: it reads plain data, never the database. The person always clicks; nothing here
decides for them.

The order of the steps (:data:`STEP_ORDER`) is what brings the acceptance soonest without a second new version:

1. cards Tester left untried — a new run first, since only the latest run is sorted and a new one sorts every card
   anew (a group confirmed for the older run would be lost);
2. the agent's verdicts to confirm — the group decides the card's step;
3. a person's test (group 3) and a card the cockpit's fault left for a person (group 5) — a test can find another fault
   of the app, which must go into the same new version;
4. the cards outside the app (group 4) — the customer's decision or setting, or „Vyskúša sa v PROD“ with a reason;
5. the new version (groups 1 and 2) with every ticket found by then — one new version, not two;
6. the cards the agent has yet to judge — nothing for the person to do.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from backend.db.models.uat_card_decision import BY_AGENT
from backend.services.uat_triage import (
    GROUP_APP,
    GROUP_COCKPIT,
    GROUP_OUTSIDE,
    GROUP_PERSON,
    GROUP_PREPARATION,
)

#: The group of a card as the UAT page names it.
GROUP_LABELS: dict[int, str] = {
    GROUP_APP: "Chyba aplikácie",
    GROUP_PREPARATION: "Chýba príprava",
    GROUP_PERSON: "Skúška pre človeka",
    GROUP_OUTSIDE: "Mimo aplikácie",
    GROUP_COCKPIT: "Chyba NEX Studio Visual",
}
#: A card the agent has yet to judge.
AGENT_LABEL = "Posudzuje agent"

#: The kinds of the one step of a card — the UAT page draws its controls by them.
STEP_CONFIRM = "confirm"
STEP_PERSON = "person"
STEP_OUTSIDE = "outside"
STEP_NEW_VERSION = "new_version"
STEP_AGENT = "agent"
STEP_ORDER = (STEP_CONFIRM, STEP_PERSON, STEP_OUTSIDE, STEP_NEW_VERSION, STEP_AGENT)

#: Where a run of Tester UAT stands for the acceptance: none yet, one at work, the latest ended.
RUN_NONE = "none"
RUN_LIVE = "live"
RUN_ENDED = "ended"

# What each card's step says on the UAT page.
SAY_NEW_VERSION = "Založiť novú verziu s {tickets} — chybu opraví."
SAY_NEW_VERSION_PREPARATION = "Založiť novú verziu s {tickets} — prípravu doplní jej skúšobná sada."
SAY_NO_TICKET = "Pripraviť tiket „Nefunguje v UAT“ — chybu opraví nová verzia."
SAY_NO_PREPARATION_TICKET = (
    "Karta nemá tiket „Chýba príprava v UAT“ — založ novú verziu a do jej zadania napíš, čo karte v UAT chýba."
)
SAY_PERSON = "Vyskúšaj kartu podľa jej krokov a zapíš „Vyskúšané“ alebo „Nefunguje“."
SAY_COCKPIT = "Problém NEX Studio Visual je nahlásený{ref}. " + SAY_PERSON
SAY_OUTSIDE = (
    "Treba rozhodnúť alebo nastaviť u zákazníka. Keď sa karta v UAT vyskúšať nedá, označ ju „Vyskúša sa v PROD“ "
    "a napíš prečo."
)
SAY_CONFIRM = "Agent navrhol skupinu „{label}“ — potvrď ju alebo vyber inú."
SAY_AGENT = "Kartu ešte posudzuje agent — nemusíš nič robiť, skupinu navrhne sám."

# The sentence of the whole acceptance.
SAID_LIVE = (
    "Tester UAT práve skúša karty verzie {version} u zákazníka {customer}. Nemusíš nič robiť — ozvem sa, keď skončí."
)
SAID_READY = (
    "Všetky karty verzie {version} u zákazníka {customer} sú vyskúšané — akceptuj verziu tlačidlom „Akceptovať“."
)
SAID_NO_RUN = (
    "Na záložke UAT spusti Testera UAT u zákazníka {customer} — vyskúša karty verzie {version} sám a pri každej, ktorá "
    "neprejde, povie prečo a čo ďalej."
)
SAID_AFTER = "Po Testerovi UAT u zákazníka {customer}: {counts}. {first}"
UNTRIED_LABEL = "nevyskúšané"
#: Each group inside the sentence, where it counts its cards.
COUNT_LABELS: dict[int, str] = {
    GROUP_APP: "chyba aplikácie",
    GROUP_PREPARATION: "chýba príprava",
    GROUP_PERSON: "skúška pre človeka",
    GROUP_OUTSIDE: "mimo aplikácie",
    GROUP_COCKPIT: "chyba NEX Studio Visual",
}
AGENT_COUNT_LABEL = "posudzuje agent"
CONFIRM_LABEL = "čaká na tvoje potvrdenie"
FIRST_RUN_AGAIN = "Začni tým, že spustíš Testera UAT znova — nevyskúšané karty vyskúša a všetky zaradí nanovo."
FIRST_CONFIRM = "Začni kartou {card}: potvrď skupinu, ktorú navrhol agent, alebo vyber inú."
FIRST_PERSON = "Začni kartou {card}: vyskúšaj ju podľa jej krokov a zapíš „Vyskúšané“ alebo „Nefunguje“."
FIRST_OUTSIDE = (
    "Začni kartou {card}: rozhodni alebo nastav, čo treba u zákazníka — alebo ju označ „Vyskúša sa v PROD“ a napíš "
    "prečo."
)
FIRST_NEW_VERSION = "Založ novú verziu s {tickets} — tlačidlo je pri kartách na stránke UAT."
FIRST_NEW_VERSION_WITHOUT_TICKETS = (
    "Založ novú verziu a do jej zadania napíš, čo kartám v UAT chýba — tiket „Chýba príprava v UAT“ k nim nie je."
)
FIRST_NO_TICKET = "Začni kartou {card}: priprav tiket „Nefunguje v UAT“ — chybu opraví nová verzia."
FIRST_AGENT = "Agent ešte posudzuje karty, ktoré Tester nezaradil. Nemusíš nič robiť — ozvem sa, keď skončí."


def label_of(group: Optional[int]) -> str:
    """The group's name on the UAT page; the agent's while it is yet to judge the card."""
    return GROUP_LABELS[group] if group is not None else AGENT_LABEL


def step_of(group: Optional[int], decided_by: str, confirmed: bool) -> str:
    """The kind of the card's one step: the agent's verdict a person is yet to confirm, whatever its group, comes first;
    a card of the cockpit's fault gets the person's test, so that fault never holds the acceptance."""
    if group is None:
        return STEP_AGENT
    if decided_by == BY_AGENT and not confirmed:
        return STEP_CONFIRM
    if group in (GROUP_APP, GROUP_PREPARATION):
        return STEP_NEW_VERSION
    if group == GROUP_OUTSIDE:
        return STEP_OUTSIDE
    return STEP_PERSON


def card_step(
    group: Optional[int],
    decided_by: str,
    confirmed: bool,
    tickets: tuple[str, ...] = (),
    fault: Optional[str] = None,
) -> tuple[str, str]:
    """``(kind, sentence)`` of the card's one step (:func:`step_of`): the new version with its tickets, the person's
    test, the customer's decision, or the agent's verdict to confirm."""
    kind = step_of(group, decided_by, confirmed)
    if kind == STEP_AGENT:
        return kind, SAY_AGENT
    if kind == STEP_CONFIRM:
        return kind, SAY_CONFIRM.format(label=label_of(group))
    if kind == STEP_NEW_VERSION:
        if group == GROUP_PREPARATION:
            if not tickets:
                return kind, SAY_NO_PREPARATION_TICKET
            return kind, SAY_NEW_VERSION_PREPARATION.format(tickets=_tickets(tickets, preparation=True))
        return kind, SAY_NEW_VERSION.format(tickets=_tickets(tickets)) if tickets else SAY_NO_TICKET
    if kind == STEP_OUTSIDE:
        return kind, SAY_OUTSIDE
    if group == GROUP_COCKPIT:
        return kind, SAY_COCKPIT.format(ref=f" ({fault})" if fault else "")
    return kind, SAY_PERSON


@dataclass(frozen=True)
class StandingCard:
    """A sorted card as the sentence of the acceptance reads it."""

    title: str
    group: Optional[int]
    step: str
    tickets: tuple[str, ...] = ()
    #: The version whose guide the card is in — named when it is an earlier one the version on UAT carries.
    version_number: str = ""


@dataclass(frozen=True)
class Standing:
    """Where the acceptance of the version on UAT stands at one customer — plain data for :func:`standing_sentence`."""

    customer: str
    version_number: str
    #: :data:`RUN_NONE`, :data:`RUN_LIVE` or :data:`RUN_ENDED` — the customer's latest run of the version on UAT.
    run: str
    #: Nothing holds the acceptance (:func:`backend.services.uat_checks.acceptance_refusal`).
    ready: bool
    #: The sorted cards, in the acceptance's order.
    cards: tuple[StandingCard, ...] = ()
    #: The cards nothing was found about yet — no record, no wait, no result of the latest run.
    untried: tuple[str, ...] = ()


def standing_sentence(standing: Standing) -> tuple[str, bool]:
    """``(sentence, nothing to do)`` — the acceptance at the customer in one sentence with the first step to take
    (:data:`STEP_ORDER`); *nothing to do* while Tester or the agent works and the person only waits."""
    customer, version = standing.customer, standing.version_number
    if standing.run == RUN_LIVE:
        return SAID_LIVE.format(version=version, customer=customer), True
    if standing.ready:
        return SAID_READY.format(version=version, customer=customer), False
    if standing.run == RUN_NONE:
        return SAID_NO_RUN.format(version=version, customer=customer), False
    counts = _counts(standing)
    if not counts:
        # Nothing sorted and nothing untried, yet the acceptance is held — a wait the page names; a new run asks anew.
        return SAID_NO_RUN.format(version=version, customer=customer), False
    first, idle = _first(standing)
    return SAID_AFTER.format(customer=customer, counts=", ".join(counts), first=first), idle


def _counts(standing: Standing) -> list[str]:
    """„label n“ for the untried cards and each group, in the order of the steps."""
    out = [f"{UNTRIED_LABEL} {len(standing.untried)}"] if standing.untried else []
    confirm = sum(1 for card in standing.cards if card.step == STEP_CONFIRM)
    if confirm:
        out.append(f"{CONFIRM_LABEL} {confirm}")
    sorted_ = [card for card in standing.cards if card.step not in (STEP_CONFIRM, STEP_AGENT)]
    for group in (GROUP_PERSON, GROUP_COCKPIT, GROUP_OUTSIDE, GROUP_APP, GROUP_PREPARATION):
        n = sum(1 for card in sorted_ if card.group == group)
        if n:
            out.append(f"{COUNT_LABELS[group]} {n}")
    agent = sum(1 for card in standing.cards if card.step == STEP_AGENT)
    if agent:
        out.append(f"{AGENT_COUNT_LABEL} {agent}")
    return out


def _first(standing: Standing) -> tuple[str, bool]:
    """The first step and whether the person only waits."""
    if standing.untried:
        return FIRST_RUN_AGAIN, False
    by_step = {step: [card for card in standing.cards if card.step == step] for step in STEP_ORDER}
    if by_step[STEP_CONFIRM]:
        return FIRST_CONFIRM.format(card=_named(by_step[STEP_CONFIRM][0], standing)), False
    if by_step[STEP_PERSON]:
        # A person's test before a card the cockpit's fault left for a person — the same step, the app's own first.
        persons = sorted(by_step[STEP_PERSON], key=lambda card: card.group != GROUP_PERSON)
        return FIRST_PERSON.format(card=_named(persons[0], standing)), False
    if by_step[STEP_OUTSIDE]:
        return FIRST_OUTSIDE.format(card=_named(by_step[STEP_OUTSIDE][0], standing)), False
    if by_step[STEP_NEW_VERSION]:
        cards = by_step[STEP_NEW_VERSION]
        tickets = tuple(dict.fromkeys(t for card in cards for t in card.tickets))
        without = next((card for card in cards if not card.tickets and card.group == GROUP_APP), None)
        if without is not None:
            return FIRST_NO_TICKET.format(card=_named(without, standing)), False
        if tickets:
            return FIRST_NEW_VERSION.format(tickets=_tickets(tickets)), False
        return FIRST_NEW_VERSION_WITHOUT_TICKETS, False
    return FIRST_AGENT, True


def _named(card: StandingCard, standing: Standing) -> str:
    """„title“ — with the version whose guide it is in when the version on UAT carries it from an earlier one."""
    if card.version_number and card.version_number != standing.version_number:
        return f"„{card.title}“ z verzie {card.version_number}"
    return f"„{card.title}“"


def _tickets(tickets: tuple[str, ...], *, preparation: bool = False) -> str:
    """„tiketom DEV-1“ / „tiketmi DEV-1, DEV-2“ — the instrumental after „s“."""
    kind = " „Chýba príprava v UAT“" if preparation else ""
    if len(tickets) == 1:
        return f"tiketom{kind} {tickets[0]}"
    return f"tiketmi{kind} {', '.join(tickets)}"
