"""DEV-550 — clarity and intuitiveness of the apps for the customer is one of the main criteria of the work: six
questions in the agents' shared base, the Špecifikácia's part on it, Poradca's review, the Auditor's findings.

Director 29.11.2026: „zakomponujme do našej práce intuitívnosť a prehľadosť práce s našími aplikáciami pre zákazníka
ako jeden z najdôležitejších faktorov.“ The UAT question „Bolo to pre teba jasné?“ is tested in ``test_uat_checks``.
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
SECTION = "## 5. Prehľadnosť a intuitívnosť pre zákazníka (DEV-550)"


def _read(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _questions() -> list[str]:
    """The six questions as the shared base words them, each on one line."""
    section = _read("agent-shared-base.md").split(SECTION, 1)[1]
    items = re.split(r"\n(?=\d\. \*\*)", section.split("\n\n", 2)[2].strip())
    return [_flat(re.sub(r"^\d\. ", "", item)) for item in items]


def test_the_shared_base_of_the_staviteľ_and_the_auditor_asks_six_questions():
    questions = _questions()

    assert [q.split("**")[1] for q in questions] == [
        "Prvý krok bez návodu",
        "Najkratšia cesta",
        "Reč používateľa",
        "Vždy vie, čo sa deje a čo ďalej",
        "Žiadne slepé miesto",
        "Rovnaké veci rovnako",
    ]
    assert "jedno z hlavných kritérií" in _flat(_read("agent-shared-base.md"))


def test_poradca_reviews_by_the_very_same_questions():
    advisor = _flat(_read("poradca-charter.md"))

    for question in _questions():
        assert question in advisor, question
    assert "nie „očakávané správanie“" in advisor


def test_the_specification_has_its_part_and_the_staviteľ_weighs_it_as_working():
    builder = _flat(_read("ai-agent-charter.md"))

    assert "hraničné prípady, **prehľadnosť a intuitívnosť** — ako používateľ prejde hlavné úlohy" in builder
    assert "**Prehľadnosť a intuitívnosť má rovnakú váhu ako funkčnosť (DEV-550).**" in builder


def test_the_auditor_blocks_a_dead_end_and_recommends_the_rest():
    auditor = _flat(_read("auditor-charter.md"))

    assert "**Prehľadnosť a intuitívnosť (DEV-550)**" in auditor
    assert "**Blokujúci nález** je obrazovka bez cesty ďalej, tlačidlo, ktoré nič neurobí" in auditor
    assert "uveď vo verdikte ako odporúčanie" in auditor
