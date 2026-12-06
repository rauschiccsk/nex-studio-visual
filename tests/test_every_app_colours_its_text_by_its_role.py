"""DEV-642 — in every app the cockpit builds, text is coloured by what it is: a name, a version, a date and a time, a
path or a code, a number, the head of a column and a link each take their class ``text-role-*`` of nex-shared v0.47.0
(nex-app-kit v0.30.0). In the theme „Základná“ they look as before; in „Živá“ each has its own hue. The Staviteľ's
charter makes it the ICC standard, the Audítor fails an app that colours such text grey or its own way, the template's
skill shows the classes and says the person chooses the theme — the frame does it.

06.12.2026, the Director beside a screenshot of Claude Code and one of the cockpit: „chcel by som mať aj v kokpite ale
aj v našich aplikáciach toršku živšie farby, dajú totiž prehľadnešiu obrazzovku … nechcem zahodiť túto farebnú
kombináciu čo máme, len by som chcel pridať ako ďaľšie nastavenie (theme).“ On the ticket: „Súhlasím“.
"""

from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _rule(path: Path, heading: str, end: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(heading)
    return " ".join(text[start : text.index(end, start + len(heading))].split())


def test_the_stavitel_colours_text_by_its_role() -> None:
    rule = _rule(TEMPLATES / "ai-agent-charter.md", "**Farba textu podľa úlohy — štandard ICC (DEV-642).**", "\n- **")

    assert rule.endswith(
        "Názov, verziu, dátum a čas, cestu či kód, číslo, nadpis stĺpca a odkaz farbi triedou `text-role-*` "
        "(`nex-shared` od v0.47.0), nie sivou ani vlastnou farbou."
    )


def test_the_auditor_fails_such_text_in_grey_or_its_own_colour() -> None:
    rule = _rule(TEMPLATES / "auditor-charter.md", "**Farba textu podľa úlohy — štandard ICC (DEV-642):**", "\n  - **")

    assert "na každej obrazovke over" in rule
    assert "majú triedu `text-role-*` z `nex-shared` od v0.47.0" in rule
    assert rule.endswith("Taký text sfarbený sivou (`--color-text-*`) alebo vlastnou farbou je **FAIL**.")


def test_the_template_skill_lists_the_classes_and_leaves_the_theme_to_the_frame() -> None:
    skill = TEMPLATES / "skills" / "sablona-aplikacie" / "SKILL.md"
    step = _rule(skill, "## Farba textu podľa úlohy (štandard ICC, DEV-642;", "\n## ")

    for role in ("name", "version", "time", "code", "number", "heading", "link"):
        assert f"`text-role-{role}`" in step
    for part in (
        '<td className="text-role-name">{customer.name}</td>',
        "`nex-shared` od v0.47.0, `nex-app-kit` od v0.30.0",
        "rám to robí sám; vlastný výber témy ani farby nestavaj",
        "Audítor text týchto druhov sfarbený sivou alebo vlastnou farbou vráti",
    ):
        assert part in step
