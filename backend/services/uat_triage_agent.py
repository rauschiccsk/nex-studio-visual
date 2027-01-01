"""The agent's judgement of the group of a card the rule cannot sort alone (DEV-1331).

Director on the plan, 01.01.2027: the cards are sorted by fixed rules first, the agent's judgement only for the rest,
always with the evidence of the run and confirmed by a person. The rest are the results Tester recorded before it said
the kind of its reason („iné“, or none). The agent gets the card's evidence — what Tester said and quoted, the card's
steps and what is to happen — and nothing to act with, and answers the group and why in a form it cannot break
(:func:`backend.services.claude_agent.ask_once`). It never judges a card found broken: „Nefunguje“ gets no second
opinion. Its verdict is kept unconfirmed until a person confirms it (:mod:`backend.services.uat_card_decisions`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.config.settings import settings
from backend.db.models.skusac import BROKEN, HUMAN, UNFINISHED
from backend.services import claude_agent
from backend.services.uat_triage import GROUPS, RULE_AGENT, CardFacts, Verdict

CHARTER = Path(__file__).resolve().parents[2] / "templates" / "uat-triage-charter.md"

#: The answer the agent cannot break: one of the five groups and why.
SCHEMA = {
    "type": "object",
    "properties": {
        "group": {"type": "integer", "enum": list(GROUPS)},
        "why": {"type": "string", "minLength": 1},
    },
    "required": ["group", "why"],
    "additionalProperties": False,
}
#: The longest why kept — one sentence for the Manažér.
WHY_MAX_CHARS = 400
OUTCOME_WORDS = {HUMAN: "Tester ju vyskúšať nevedel", UNFINISHED: "Tester ju nedokončil"}


def question(facts: CardFacts) -> str:
    """What the agent reads about the card: its title, steps and what is to happen, and what Tester recorded."""
    lines = [f"Karta: {facts.title}"]
    if facts.steps:
        lines += ["Kroky:", *(f"{n}. {step}" for n, step in enumerate(facts.steps, 1))]
    if facts.expected:
        lines += ["Čo sa má stať:", *(f"- {line}" for line in facts.expected)]
    lines.append(f"Výsledok Testera: {OUTCOME_WORDS.get(facts.outcome or '', facts.outcome or 'žiadny')}.")
    if facts.said:
        lines.append(f"Čo Tester zapísal: {facts.said}")
    if facts.quote:
        lines.append(f"Citát z obrazovky: {facts.quote}")
    lines.append("Do ktorej skupiny karta patrí a prečo?")
    return "\n".join(lines)


async def judge(facts: CardFacts) -> Optional[Verdict]:
    """The agent's group of the card and why; ``None`` for a card found broken (never a second opinion on it) and when
    the agent's answer is not one of the groups with a why.

    Raises:
        ClaudeAgentError: the agent could not be asked (:func:`backend.services.claude_agent.ask_once`).
    """
    if facts.outcome == BROKEN or facts.record == BROKEN:
        return None
    answer, _usage = await claude_agent.ask_once(
        prompt=question(facts),
        system=CHARTER.read_text(encoding="utf-8"),
        json_schema=SCHEMA,
        model=settings.uat_triage_model,
        timeout=settings.uat_triage_timeout_seconds,
    )
    group = (answer or {}).get("group")
    why = " ".join(str((answer or {}).get("why") or "").split())
    if isinstance(group, bool) or group not in GROUPS or not why:
        return None
    return Verdict(group, RULE_AGENT, why[:WHY_MAX_CHARS])
