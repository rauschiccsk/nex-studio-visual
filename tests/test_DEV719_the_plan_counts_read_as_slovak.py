"""DEV-719 — the messages of a task plan count in Slovak: „1 úloha, 2 úlohy, 5 úloh“, epiky and funkcie — never „1 úloh“
nor „epicov, featov, taskov“.

10.12.2026: 144 messages of the last 14 days read „Plán — funkcia „…“: 1 úloh.“ The cockpit had the right form
(pipeline_activity) and a second helper beside it; the plan's messages built the count by hand. The Director approved
the fix with the first batch: „Súhlasím“.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.services import orchestrator, pipeline_activity

BACKEND = Path(__file__).resolve().parents[1] / "backend"


@pytest.mark.parametrize(
    ("n", "said"),
    [(0, "0 úloh"), (1, "1 úloha"), (2, "2 úlohy"), (4, "4 úlohy"), (5, "5 úloh"), (21, "21 úloh")],
)
def test_a_count_takes_the_slovak_form_of_its_number(n, said):
    assert pipeline_activity.count_words(n, "úloha", "úlohy", "úloh") == said


def test_the_plan_summary_and_messages_name_epiky_funkcie_ulohy():
    assert orchestrator.plan_counts(1, 1, 1) == "1 epika, 1 funkcia, 1 úloha"
    assert orchestrator.plan_counts(2, 3, 4) == "2 epiky, 3 funkcie, 4 úlohy"
    assert orchestrator.plan_counts(6, 16, 21) == "6 epík, 16 funkcií, 21 úloh"


def test_there_is_one_counting_helper():
    assert not hasattr(orchestrator, "_count_words"), "a second helper beside pipeline_activity.count_words"


#: A number put before a Slovak plural by hand: „{n} úloh“, „{len(x)} epík“ … — the form then ignores the number.
HAND_MADE = re.compile(r"\}\s*(úloh|úlohy|úlohu|epík|epiky|epicov|featov|taskov|funkcií|funkcie)\b")


def test_no_count_in_the_backend_is_put_together_by_hand():
    """The guard asks „is any count left that ignores its number?“ — over every module, not a list of known places."""
    found = [
        f"{path.relative_to(BACKEND)}:{n}: {line.strip()[:100]}"
        for path in sorted(BACKEND.rglob("*.py"))
        if "tests" not in path.parts
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if HAND_MADE.search(line)
    ]

    assert found == []


#: The Slovak plural rule itself — „2 až 4“ chooses the form. 10.12.2026 six copies of it stood beside count_words
#: (orchestrator, preview_switch, build_reminders, pipeline_activity's helpers); one of them is what wrote „1 úloh“.
PLURAL_RULE = re.compile(
    r"2\s*<=\s*[\w.()\[\]]+\s*<=\s*4|in\s*\(\s*2\s*,\s*3\s*,\s*4\s*\)|in\s+range\(\s*2\s*,\s*5\s*\)"
)


def test_the_plural_rule_lives_in_one_place():
    """Every count chooses its form through ``pipeline_activity.count_noun`` — no module keeps its own rule."""
    found = [
        f"{path.relative_to(BACKEND)}: {line.strip()[:100]}"
        for path in sorted(BACKEND.rglob("*.py"))
        if "tests" not in path.parts
        for line in path.read_text(encoding="utf-8").splitlines()
        if PLURAL_RULE.search(line)
    ]

    assert found == ["services/pipeline_activity.py: return one if n == 1 else few if 2 <= n <= 4 else many"], found
