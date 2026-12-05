"""DEV-630 — every app the cockpit builds shows a work that runs in the background: that it runs, how much of how much
is done, how long it runs and still takes, what it spent and how it ended. The Staviteľ's charter makes it the ICC
standard and points to nex-app-kit v0.27.0, whose BackgroundWork, useRefreshWhileWorking and the server's shape carry
it; the Audítor fails an app that does not show it; the template's skill says how to wire it.

05.12.2026, Orthodox Hermenia 2.0.0 (SKIT): the pairing of an etalon collection ran 19 minutes with 181 calls of Claude
while the screen said only „Párovanie“ and „100 / 100“. The Director: „Takto to nebude dobre, všetko musí byť jasné
a intuitívne, pozri snímok, ja tam nevidím, že prebieha niečo v pozadí.“
"""

from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _rule(path: Path, heading: str, end: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(heading)
    return " ".join(text[start : text.index(end, start + len(heading))].split())


def test_the_stavitel_shows_every_work_in_the_background() -> None:
    rule = _rule(TEMPLATES / "ai-agent-charter.md", "**Práca na pozadí — štandard ICC (DEV-630).**", "\n- **")

    for said in (
        "na obrazovke, kde ju človek spustil, aj na Prehľade",
        "že beží (pohyblivý znak)",
        "koľko je hotové z koľkých",
        "koľko asi zostáva",
        "pri chybe dôvod a ďalší krok",
        "Úloha priebežne hlási, koľko má hotové a z koľkých",
        "obrazovka sa obnovuje sama",
        "tlačidlo, ktoré ju spúšťa, sa neponúka",
        "Vo Vizuáli ukáž v náhľade aj stav „beží“",
    ):
        assert said in rule
    kit = ("`nex-app-kit` v0.27.0", "`BackgroundWork`", "`useRefreshWhileWorking`", "`nex_app_kit.BackgroundWork`")
    for part in kit:
        assert part in rule
    assert "vlastný ukazovateľ priebehu nestavaj" in rule


def test_the_auditor_fails_an_app_that_hides_its_work() -> None:
    rule = _rule(TEMPLATES / "auditor-charter.md", "**Práca na pozadí — štandard ICC (DEV-630):**", "\n  - **")

    assert "over v bežiacej aplikácii" in rule
    assert "koľko je hotové z koľkých a koľko asi zostáva" in rule
    for fails in (
        "Práca, ktorú obrazovka počas behu neukazuje",
        "úloha, ktorá nehlási, koľko má hotové",
        "tlačidlo, ktoré bežiacu prácu ponúka spustiť znova",
    ):
        assert fails in rule
    assert rule.endswith("je **FAIL**.")


def test_the_template_skill_wires_the_kits_element() -> None:
    skill = TEMPLATES / "skills" / "sablona-aplikacie" / "SKILL.md"
    section = _rule(skill, "## Práca na pozadí (nex-app-kit od 0.27.0; DEV-630)", "\n## ")

    for part in ("`nex_app_kit.BackgroundWork`", "`useRefreshWhileWorking(", "<BackgroundWork ", 'state: "running"'):
        assert part in section
