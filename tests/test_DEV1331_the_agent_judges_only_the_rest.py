"""DEV-1331 — the agent judges only the cards the rule leaves to it: results Tester recorded before it said the kind of
its reason. One question with nothing to act with (:func:`backend.services.claude_agent.ask_once`), the model by its
family, the evidence of the run and the card's guide; its verdict is kept unconfirmed, and never for a broken card
(:mod:`backend.services.uat_triage_agent`, :func:`backend.services.uat_card_decisions.judge_rest`).
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import timedelta

import pytest

from backend.config.settings import settings
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import HUMAN, REASON_DATA, REASON_OTHER, UNFINISHED
from backend.db.models.uat_card_decision import BY_AGENT, UatCardDecision
from backend.db.models.uat_check import BROKEN
from backend.services import claude_agent, uat_card_decisions, uat_triage, uat_triage_agent
from backend.services.claude_agent import ClaudeAgentError, ClaudeAgentTimeout
from backend.services.uat_triage import CardFacts
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import DETAIL, EXPORT, ISDOC
from tests.test_DEV1325_a_removed_card_is_not_carried import _world
from tests.test_DEV1331_the_latest_run_is_sorted import _run, _sorted

CARD = CardFacts(
    item="Export do CSV",
    title="Export do CSV",
    outcome=HUMAN,
    reason=REASON_OTHER,
    said="Tlačidlo Export sa nedá stlačiť — chýba faktúra v zozname.",
    quote="Žiadne faktúry",
    steps=("Otvor zoznam faktúr.", "Klikni Export."),
    expected=("Stiahne sa súbor CSV.",),
)
ANSWER = {"group": 2, "why": "V UAT chýba faktúra, ktorú karta exportuje."}


# --- one question with nothing to act with ---------------------------------------------------------------------------


def _cli(tmp_path, out: str, *, sleep: float = 0, code: int = 0):
    """A claude CLI that notes how it was called and answers *out*."""
    seen = tmp_path / "called.json"
    script = tmp_path / "claude"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys, time\n"
        f"json.dump({{'argv': sys.argv[1:], 'cwd': os.getcwd()}}, open({str(seen)!r}, 'w'))\n"
        f"time.sleep({sleep})\n"
        f"sys.stdout.write({out!r})\n"
        f"sys.exit({code})\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return seen, str(script)


def _ask(**given):
    return asyncio.run(
        claude_agent.ask_once(
            prompt="Karta?", system="Pravidlá.", json_schema=uat_triage_agent.SCHEMA, model="sonnet", **given
        )
    )


def test_the_agent_is_asked_once_with_no_tool_no_session_and_its_answer_in_the_schema(tmp_path, monkeypatch) -> None:
    envelope = {"type": "result", "is_error": False, "result": "", "structured_output": ANSWER, "usage": {}}
    seen, cli = _cli(tmp_path, json.dumps(envelope))
    monkeypatch.setattr(settings, "claude_cli_path", cli)

    answer, _usage = _ask(timeout=30)

    assert answer == ANSWER
    called = json.loads(seen.read_text())
    argv = called["argv"]
    assert argv[argv.index("--tools") + 1] == "", "nothing to act with"
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert json.loads(argv[argv.index("--json-schema") + 1]) == uat_triage_agent.SCHEMA
    assert argv[argv.index("--append-system-prompt") + 1] == "Pravidlá."
    assert {"--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"} <= set(argv)
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert argv[-1] == "Karta?"
    assert "ask-once-" in called["cwd"], "an empty folder of its own, not a project"


def test_an_answer_without_the_structured_output_is_read_from_its_text(tmp_path, monkeypatch) -> None:
    envelope = {"type": "result", "is_error": False, "result": f"Tu je: {json.dumps(ANSWER, ensure_ascii=False)}"}
    _seen, cli = _cli(tmp_path, json.dumps(envelope))
    monkeypatch.setattr(settings, "claude_cli_path", cli)

    assert _ask(timeout=30)[0] == ANSWER


@pytest.mark.parametrize(
    ("out", "code"),
    [
        (json.dumps({"type": "result", "is_error": True, "result": "limit"}), 0),
        ("nie JSON", 0),
        (json.dumps({"type": "result", "is_error": False, "structured_output": ANSWER}), 3),
    ],
    ids=["an error", "not json", "a failed process"],
)
def test_a_failed_question_raises(tmp_path, monkeypatch, out, code) -> None:
    _seen, cli = _cli(tmp_path, out, code=code)
    monkeypatch.setattr(settings, "claude_cli_path", cli)

    with pytest.raises(ClaudeAgentError):
        _ask(timeout=30)


def test_a_question_without_an_answer_in_time_raises(tmp_path, monkeypatch) -> None:
    _seen, cli = _cli(tmp_path, "{}", sleep=30)
    monkeypatch.setattr(settings, "claude_cli_path", cli)

    with pytest.raises(ClaudeAgentTimeout):
        _ask(timeout=0.5)


# --- the judgement ---------------------------------------------------------------------------------------------------


class _Agent:
    """The agent as :func:`claude_agent.ask_once` — what it was asked, and its answers in turn."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    async def __call__(self, **asked):
        self.asked.append(asked)
        answer = self.answers.pop(0) if self.answers else ANSWER
        if isinstance(answer, Exception):
            raise answer
        return answer, None


@pytest.fixture
def agent(monkeypatch):
    fake = _Agent()
    monkeypatch.setattr(uat_triage_agent.claude_agent, "ask_once", fake)
    return fake


def test_the_agent_gets_the_cards_evidence_and_its_charter_and_a_model_family(agent) -> None:
    verdict = asyncio.run(uat_triage_agent.judge(CARD))

    assert (verdict.group, verdict.rule, verdict.why) == (2, uat_triage.RULE_AGENT, ANSWER["why"])
    asked = agent.asked[0]
    for evidence in (CARD.title, CARD.said, CARD.quote, *CARD.steps, *CARD.expected):
        assert evidence in asked["prompt"]
    assert asked["system"] == uat_triage_agent.CHARTER.read_text(encoding="utf-8")
    assert asked["json_schema"] == uat_triage_agent.SCHEMA
    assert re.fullmatch(r"opus|sonnet|haiku", asked["model"]), "the family, never a version"
    assert asked["timeout"] == settings.uat_triage_timeout_seconds


def test_the_charter_names_the_five_groups() -> None:
    charter = uat_triage_agent.CHARTER.read_text(encoding="utf-8")

    for group in ("1. **Chyba aplikácie**", "2. **Chýba príprava**", "3. **Skúška pre človeka**"):
        assert group in charter
    assert "4. **Vec mimo aplikácie**" in charter and "5. **Chyba NEX Studio Visual**" in charter


@pytest.mark.parametrize(
    "facts",
    [
        CardFacts(item="A", title="A", outcome=SKUSAC_BROKEN, reason=None),
        CardFacts(item="A", title="A", outcome=HUMAN, reason=REASON_OTHER, record=BROKEN),
    ],
    ids=["tester found it broken", "the record is broken"],
)
def test_the_agent_never_judges_a_broken_card(agent, facts) -> None:
    assert asyncio.run(uat_triage_agent.judge(facts)) is None
    assert agent.asked == []


@pytest.mark.parametrize(
    "answer",
    [None, {"group": 6, "why": "x"}, {"group": True, "why": "x"}, {"group": 2, "why": "  "}, {"why": "x"}],
    ids=["none", "no such group", "a boolean", "no why", "no group"],
)
def test_an_answer_that_is_not_a_group_with_why_is_no_verdict(agent, answer) -> None:
    agent.answers = [answer]

    assert asyncio.run(uat_triage_agent.judge(CARD)) is None


# --- the pass over the latest runs ------------------------------------------------------------------------------------


def _judged(db) -> list[tuple]:
    return sorted((d.item, d.group, d.decided_by, d.confirmed_at) for d in db.query(UatCardDecision).all())


def test_a_pass_judges_the_old_results_of_the_latest_run_once(project, agent) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project, later_020=None)
    _run(
        db,
        customer,
        v030,
        [(EXPORT, HUMAN, REASON_OTHER), (DETAIL, HUMAN, REASON_DATA), (ISDOC, SKUSAC_BROKEN, None)],
    )

    assert asyncio.run(uat_card_decisions.judge_rest(db)) == []

    assert [a["prompt"].splitlines()[0] for a in agent.asked] == [f"Karta: {EXPORT}"], "only the old result"
    assert _judged(db) == [(EXPORT, 2, BY_AGENT, None)], "kept unconfirmed"
    assert _sorted(db, customer)[f"0.3.0: {EXPORT}"] == (2, uat_triage.RULE_AGENT, BY_AGENT, False)

    asyncio.run(uat_card_decisions.judge_rest(db))

    assert len(agent.asked) == 1, "a result is judged once"


def test_a_pass_leaves_an_older_run_and_a_version_no_longer_on_uat(project, agent) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, UNFINISHED, None)], hours=1)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)], hours=2)
    _run(db, customer, v020, [(DETAIL, HUMAN, None)], hours=3)

    asyncio.run(uat_card_decisions.judge_rest(db))

    assert agent.asked == []


def test_a_pass_asks_at_most_the_cards_at_once(project, agent, monkeypatch) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_OTHER), (DETAIL, UNFINISHED, None)])
    monkeypatch.setattr(settings, "uat_triage_cards_at_once", 1)

    asyncio.run(uat_card_decisions.judge_rest(db))
    assert len(agent.asked) == 1
    asyncio.run(uat_card_decisions.judge_rest(db))
    assert len(agent.asked) == 2 and len(_judged(db)) == 2


def test_an_agent_that_cannot_be_asked_stops_the_pass_and_keeps_nothing(project, agent) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_OTHER), (DETAIL, UNFINISHED, None)])
    agent.answers = [ClaudeAgentError("limit")]

    said = asyncio.run(uat_card_decisions.judge_rest(db))

    assert len(agent.asked) == 1 and _judged(db) == []
    assert said == [uat_card_decisions.AGENT_FAILED.format(error="limit")]


def test_an_answer_without_a_group_keeps_nothing_and_says_so(project, agent) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_OTHER)])
    agent.answers = [{"group": 9, "why": "?"}]

    said = asyncio.run(uat_card_decisions.judge_rest(db))

    assert _judged(db) == [] and said == [uat_card_decisions.NO_VERDICT.format(card=f"0.3.0: {EXPORT}")]


def test_the_model_is_a_setting_of_a_family() -> None:
    assert settings.uat_triage_model in ("opus", "sonnet", "haiku")
    assert settings.uat_triage_timeout_seconds > 0 and settings.uat_triage_cards_at_once > 0
    assert timedelta(seconds=settings.uat_triage_interval_seconds) > timedelta(0)
