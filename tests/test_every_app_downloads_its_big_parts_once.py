"""DEV-646 — a big download that does not change with an app's dependencies (a model, a data bundle, a library at a
pinned version such as PyTorch) stands in a step of its own BEFORE the copy of the dependency list, so a change of the
dependencies does not download it again. The Staviteľ's charter says so, the Audítor fails an image that does not, and
the template's skill shows the order.

06.12.2026, the PROD deploy of Orthodox Hermenia 2.1.0 to MAGER: the version changed only ``backend/pyproject.toml``,
the model BAAI/bge-m3 (2.29 GB) and PyTorch (1.6 GB) stood after ``COPY pyproject.toml`` and were downloaded again on a
line of ~1.1 MB/s — the build passed the cockpit's 45 minutes and the deploy failed. The Director, after Máger Dedo
found the cause, on this ticket: „Súhlasím“.
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _rule(path: Path, heading: str, end: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(heading)
    return " ".join(text[start : text.index(end, start + len(heading))].split())


def test_the_stavitel_puts_a_big_download_before_the_dependency_list() -> None:
    rule = _rule(TEMPLATES / "ai-agent-charter.md", "**Predpis stavby obrazu (DEV-646).**", "\n- **")

    for said in (
        "Veľké sťahovanie, ktoré sa nemení so závislosťami (model, dátový balík, knižnica v pevnej verzii ako PyTorch)",
        "stojí vo vlastnom kroku PRED kópiou `pyproject.toml` či `package.json`",
        "inak ho každá zmena závislostí stiahne znova.",
    ):
        assert said in rule


def test_the_auditor_fails_a_big_download_after_the_dependency_list() -> None:
    rule = _rule(TEMPLATES / "auditor-charter.md", "**Predpis stavby obrazu (DEV-646):**", "\n  - **")

    assert "v každom `Dockerfile` aplikácie over poradie krokov" in rule
    assert "pred kópiou `pyproject.toml`, `package.json` či ich zámku" in rule
    assert rule.endswith("Také sťahovanie za kópiou zoznamu závislostí je **FAIL**.")


def test_the_template_skill_shows_the_order() -> None:
    section = (TEMPLATES / "skills" / "sablona-aplikacie" / "SKILL.md").read_text(encoding="utf-8")
    section = section[section.index("## Veľké sťahovanie v obraze servera (DEV-646)") :]
    section = section[: section.index("\n## ", 1)]
    example = re.search(r"```dockerfile\n(.*?)```", section, re.S)
    assert example, "the skill shows the order in a Dockerfile"
    steps = example.group(1)

    dependency_list = steps.index("COPY pyproject.toml")
    assert steps.index('"torch==') < dependency_list
    assert steps.index("fetch_model.py") < dependency_list
    assert "pip install -r /tmp/requirements.txt" in steps[dependency_list:]
    assert "Audítor poradie kontroluje." in section
