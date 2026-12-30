"""DEV-1086 — the agent that tries the cards in UAT is the Tester (Tester UAT), never „Skúšač“; the switch at an account
that lets it only into UAT is „Prístup len do UAT“, never „UAT tester“, so the two are not mistaken for each other.

Director 29.12.2026: „nepáči sa mi pojem "Skúšač" nikde som nepočul, že testerov by tak volali, preto chcle by som to
premenovať na "Tester"“; to the switch's new name: „Súhlasím“. The rule is read from what exists — every sentence of
the backend, every rule an agent gets and what the cockpit's deploy says — not from a list of places renamed once.
Names in the code (``skusac``, ``uat_tester``) stay; release notes of earlier versions are history and stay too.
"""

from __future__ import annotations

import re
from pathlib import Path

from backend.services import system_setting, uat_checks
from backend.services.skusac import accounts
from tests.test_the_build_agent_is_the_stavitel import _sentences

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TEMPLATES = ROOT / "templates"
SCRIPTS = ROOT / "scripts"

#: The agent's old name in any form and case.
OLD_AGENT = re.compile(r"skúšač", re.IGNORECASE)
#: The switch's old name in any form — the agent is „Tester UAT“, with a capital T after its name.
OLD_SWITCH = re.compile(r"\bUAT tester")


def _old(text: str) -> bool:
    return bool(OLD_AGENT.search(text) or OLD_SWITCH.search(text))


def test_no_sentence_of_the_cockpit_uses_the_old_names():
    said = {
        f"{path.relative_to(ROOT)}: {text[:100]!r}"
        for path in BACKEND.rglob("*.py")
        if "tests" not in path.parts
        for text in _sentences(path)
        if _old(text)
    }
    assert said == set()


def test_no_rule_an_agent_gets_and_nothing_the_deploy_says_uses_the_old_names():
    said = {
        f"{path.relative_to(ROOT)}:{number}"
        for path in [*TEMPLATES.rglob("*.md"), *SCRIPTS.rglob("*.sh"), *SCRIPTS.rglob("*.py")]
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if _old(line)
    }
    assert said == set()


def test_the_rule_sees_each_form_of_the_old_names():
    """A pattern that matches nothing is green in a burning house."""
    for sentence in (
        "Skúšač UAT",
        "Spustiť Skúšača",
        "Skúšačovi",
        "so Skúšačom",
        "skúšač",
        "UAT tester",
        "Konto UAT testera",
        "Kontá UAT testerov",
        "UAT testerom byť nemôže",
    ):
        assert _old(sentence), sentence
    for sentence in ("Tester UAT", "Spustiť Testera", "Prístup len do UAT", "uat_tester", "/users/uat-tester"):
        assert not _old(sentence), sentence


def test_the_tester_introduces_itself_so_and_signs_its_records_so():
    rules = (TEMPLATES / "skusac-charter.md").read_text(encoding="utf-8")
    assert rules.startswith("# Tester UAT — pravidlá")
    assert uat_checks.SKUSAC == "Tester UAT"
    assert [a.first_name for a in accounts.for_project("nex-inbox")] == ["Tester", "Tester"]
    assert system_setting.DEFAULT_SETTINGS["skusac_max_runs"].label == "Tester UAT — behy naraz"
