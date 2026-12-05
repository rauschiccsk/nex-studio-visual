"""DEV-641 — in every app the cockpit builds, edit and delete at the end of a table row are the pencil and the bin of
Používatelia; any other action of a row is a short text. The Staviteľ's charter makes it the ICC standard and points to
nex-shared v0.46.0 (nex-app-kit v0.29.0), whose RowEditButton and RowDeleteButton carry it; the Audítor fails an app
that draws them otherwise; the template's skill says how to wire them.

05.12.2026, NEX Manager 1.9.0 in the Vizuál: its Moduly screen drew „Upraviť“ and „Vymazať“ as text links. The Director:
„úpravy a mazanie vždy dávame ako malé ikony. Chcem mať jednotný dizajn, preto všade chcem mať rovnako - pozri druhý
snímok, ako sme to riešili pri používateľov.“ On the ticket: „Súhlasím“.
"""

from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
BUTTONS = ("`RowEditButton`", "`RowDeleteButton`")


def _rule(path: Path, heading: str, end: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(heading)
    return " ".join(text[start : text.index(end, start + len(heading))].split())


def test_the_stavitel_draws_edit_and_delete_as_the_pencil_and_the_bin() -> None:
    rule = _rule(
        TEMPLATES / "ai-agent-charter.md", "**Úprava a mazanie v riadku tabuľky — štandard ICC (DEV-641).**", "\n- **"
    )

    for said in (
        "Úprava je ikona ceruzky, mazanie ikona koša",
        "ostatné akcie riadku krátky text",
        "Textový odkaz „Upraviť“ či „Vymazať“ ani vlastnú ikonu nekresli, ani vo Vizuáli",
        "starší `nex-shared` povýš",
    ):
        assert said in rule
    for part in ("`nex-shared` v0.46.0", "`nex-app-kit` v0.29.0", *BUTTONS):
        assert part in rule


def test_the_auditor_fails_an_app_that_draws_them_otherwise() -> None:
    rule = _rule(
        TEMPLATES / "auditor-charter.md", "**Úprava a mazanie v riadku tabuľky — štandard ICC (DEV-641):**", "\n  - **"
    )

    assert "v každej tabuľke aplikácie over" in rule
    for part in BUTTONS:
        assert part in rule
    fails = "Textový odkaz či tlačidlo „Upraviť“ / „Vymazať“ v riadku alebo iná ikona úpravy či mazania je **FAIL**."
    assert rule.endswith(fails)


def test_the_template_skill_wires_the_two_buttons() -> None:
    skill = TEMPLATES / "skills" / "sablona-aplikacie" / "SKILL.md"
    step = _rule(skill, "7. Úprava a mazanie v riadku tabuľky (štandard ICC, DEV-641;", "\n## ")

    for part in (
        'import { RowDeleteButton, RowEditButton } from "nex-shared";',
        "<RowEditButton onClick=",
        "<RowDeleteButton disabled=",
        "`nex-shared` od v0.46.0",
        "`nex-app-kit` od v0.29.0",
        "Audítor ho vráti",
    ):
        assert part in step
