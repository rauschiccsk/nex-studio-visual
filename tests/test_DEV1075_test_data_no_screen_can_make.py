"""DEV-1075 — the test data of a card that no screen can make come from a program of the version's test set, which
NEX Studio Visual runs in the app's UAT backend before Tester tries the card; the agent who writes the guide is told to
write it, and a card whose state UAT cannot have says so in the guide.

29.12.2026, NEX DualBook 0.8.2 at MÁGERSTAV: seven cards of the VAT closing ended „Pre človeka“ — the ledger in UAT
starts on 1.12.2026, December can be closed only from 1.1.2027 and no earlier period exists. Approved in the package
6.3.0 („Súhlasím“).
"""

from __future__ import annotations

import subprocess
import types
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.db.models.skusac import HUMAN, SkusacResult
from backend.services import uat_guide
from backend.services.skusac import accounts, app_settings, data_program, runner
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _drive, wired  # noqa: F401 — the fixture is used by name
from tests.test_uat_shows_what_to_try import _verified

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = "skuska/skoncene-obdobie.py"
SOURCE = "print('Evidencia začína 1. 11. 2026; obdobie 11/2026 je skončené.')\n"
SAID = "Evidencia začína 1. 11. 2026; obdobie 11/2026 je skončené."
CONTAINER = "uat-magerstav-dualbook-backend"
CARD = "Uzávierka DPH za skončené obdobie"
GUIDE = (
    f"## {CARD}\n"
    "Obrazovka: Uzávierky DPH\n"
    "Testovacie údaje: evidencia s už skončeným obdobím DPH\n"
    f"Príprava údajov: `{PROGRAM}`\n"
    "1. Otvor Uzávierky DPH a klikni Uzavrieť pri novembri 2026.\n"
    "Očakávané: obdobie 11/2026 je uzavreté.\n"
    "Zákazník: rovnaké pre všetkých\n"
)


# -- the guide -------------------------------------------------------------------------------------------------------


def test_the_card_names_its_program_apart_from_the_steps_on_the_screens() -> None:
    (section,) = uat_guide.parse(GUIDE).sections

    assert (section.programs, section.preparation, section.files) == ([PROGRAM], [], [])


def test_a_program_is_a_way_to_prepare_the_data_when_the_set_has_it() -> None:
    assert uat_guide.problems(GUIDE, has_file=lambda path: path == PROGRAM) == []


@pytest.mark.parametrize(
    ("line", "found"),
    [
        (
            "Príprava údajov: skoncene-obdobie.py",
            f"zmena „{CARD}“ má „Príprava údajov: skoncene-obdobie.py“ — program patrí do sady verzie: "
            "„Príprava údajov: skuska/<meno>.py“",
        ),
        (
            "Príprava údajov: skuska/skoncene-obdobie.sh",
            f"zmena „{CARD}“ má „Príprava údajov: skuska/skoncene-obdobie.sh“ — program patrí do sady verzie: "
            "„Príprava údajov: skuska/<meno>.py“",
        ),
        (
            "Príprava údajov: skuska/ine.py",
            f"zmena „{CARD}“ chce program „skuska/ine.py“, ktorý v skúšobnej sade verzie nie je — pridaj ho vedľa "
            "návodu",
        ),
    ],
)
def test_a_program_out_of_the_set_or_not_in_python_is_named(line, found) -> None:
    guide = GUIDE.replace(f"Príprava údajov: `{PROGRAM}`", line)

    assert uat_guide.problems(guide, has_file=lambda path: path == PROGRAM) == [found]


def test_data_without_any_way_to_prepare_them_name_the_program_too() -> None:
    guide = GUIDE.replace(f"Príprava údajov: `{PROGRAM}`\n", "")

    assert uat_guide.problems(guide) == [
        f"zmena „{CARD}“ má „Testovacie údaje:“, ale nepovie, ako ich pripraviť — doplň riadky „Príprava: …“ (kroky "
        "na obrazovkách aplikácie, tlačidlá presne ako na obrazovke), „Súbor: skuska/…“ (súbor zo skúšobnej sady "
        "verzie) alebo „Príprava údajov: skuska/….py“ (stav, ktorý obrazovky nevytvoria)"
    ]


def test_the_agent_who_writes_the_guide_is_told_to_write_the_program_and_when_a_card_must_wait() -> None:
    rule = " ".join(uat_guide.BRIEF_RULE.split())

    assert (
        "Príprava údajov: skuska/<meno>.py (len keď karta potrebuje stav, ktorý sa na obrazovkách vytvoriť nedá" in rule
    )
    assert "ktorý NEX Studio Visual spustí v backende inštalácie UAT pred kartou" in rule
    assert "dá sa spustiť opakovane, posledným riadkom výstupu po slovensky povie, čo pripravil" in rule
    assert (
        "Stav, ktorý UAT nemá a obrazovky ho nevytvoria, priprav riadkom `Príprava údajov:`; `Kedy: od …` napíš, len "
        "keď ho nepripraví ani program — karta s podmienkou, ktorú UAT nesplní, to musí povedať už v návode." in rule
    )


def test_the_auditor_and_the_unfit_guide_finding_know_the_program() -> None:
    charter = " ".join((ROOT / "templates" / "auditor-charter.md").read_text(encoding="utf-8").split())

    assert "„Príprava údajov: skuska/….py“ (DEV-1075), so súborom či programom, ktorý v sade nie je" in charter
    assert "program prípravy údajov, ktorý nepripraví stav z „Testovacie údaje“ karty" in charter


# -- the program -----------------------------------------------------------------------------------------------------


#: The version's test set — DEV-1309: a program runs with all of it beside itself.
SET = {
    PROGRAM: SOURCE.encode(),
    "skuska/druhy.py": b"print('druhy')\n",
    "skuska/zly.py": b"\xff\xfe",
    "skuska/vypis.xml": b"<vypis/>",
}


def _read(path: str) -> bytes | None:
    return SET.get(path)


def _set() -> dict[str, bytes]:
    return dict(SET)


def test_the_programs_run_one_after_another_in_the_apps_backend_with_the_card(monkeypatch) -> None:
    ran = []

    def run_app_program(container, files, program, payload, timeout):
        ran.append((container, files, program, payload, timeout))
        return f"hotový {len(ran)}"

    monkeypatch.setattr(accounts, "run_app_program", run_app_program)
    monkeypatch.setattr(settings, "skusac_data_program_seconds", 123)

    said = data_program.prepare(CONTAINER, [PROGRAM, "skuska/druhy.py"], _set, CARD)

    assert ran == [
        (CONTAINER, SET, PROGRAM, {"card": CARD}, 123),
        (CONTAINER, SET, "skuska/druhy.py", {"card": CARD}, 123),
    ], "DEV-1309 — each program as a file, with the whole test set beside it"
    assert said == "hotový 2"


@pytest.mark.parametrize(
    ("container", "programs", "raised", "why"),
    [
        (None, [PROGRAM], None, data_program.NO_CONTAINER),
        (CONTAINER, ["skuska/chyba.py"], None, "program skuska/chyba.py v skúšobnej sade verzie nie je"),
        (CONTAINER, ["skuska/zly.py"], None, "program skuska/zly.py nie je text v UTF-8"),
        (
            CONTAINER,
            [PROGRAM],
            accounts.AccountsUnavailable(f"program v kontajneri {CONTAINER} skončil chybou: KeyError: 'vat_periods'"),
            f"program {PROGRAM} skončil chybou: KeyError: 'vat_periods'",
        ),
        (
            CONTAINER,
            [PROGRAM],
            subprocess.TimeoutExpired("docker", 300),
            f"program {PROGRAM} nedobehol do 300 sekúnd",
        ),
    ],
)
def test_data_that_could_not_be_prepared_say_why(monkeypatch, container, programs, raised, why) -> None:
    ran = []

    def run_app_program(container, files, program, payload, timeout):
        ran.append(program)
        if raised is not None:
            raise raised
        return SAID

    monkeypatch.setattr(accounts, "run_app_program", run_app_program)

    with pytest.raises(data_program.DataNotPrepared) as caught:
        data_program.prepare(container, programs, _set, CARD)

    assert str(caught.value) == why
    assert ran == ([PROGRAM] if raised is not None else []), "nothing runs before every program is read"


def test_the_container_runner_waits_as_long_as_it_is_told(monkeypatch) -> None:
    asked = {}

    def run(argv, **kwargs):
        asked.update(kwargs)
        return types.SimpleNamespace(returncode=0, stdout="hotovo\n", stderr="")

    monkeypatch.setattr(accounts.subprocess, "run", run)

    assert accounts.run_in_container(CONTAINER, SOURCE, {"card": CARD}, timeout=300) == "hotovo"
    assert asked["timeout"] == 300


# -- in a run ----------------------------------------------------------------------------------------------------------


def _cards(wired):  # noqa: F811
    section = uat_guide.parse(GUIDE).sections[0]
    number = wired.version.version_number
    return runner.Cards(
        sections=[section],
        sha="abc123",
        repo=Path("/nonexistent"),
        origins={CARD: wired.version.id},
        files_at={CARD: (number, "abc123")},
    )


@pytest.fixture
def staged(wired, monkeypatch):  # noqa: F811
    events: list = []
    monkeypatch.setattr(runner, "cards_to_try", lambda db, c, v: _cards(wired))
    monkeypatch.setattr(
        uat_guide, "test_set_file", lambda repo, number, sha, name: _read(name) if sha == "abc123" else None
    )
    monkeypatch.setattr(uat_guide, "test_set_files", lambda repo, number, sha: _set() if sha == "abc123" else {})
    monkeypatch.setattr(accounts, "backend_container", lambda folder: CONTAINER)

    def read_settings(container, program, payload):
        events.append("settings")
        return {"ok": True, "settings": []}

    monkeypatch.setattr(app_settings, "_run", read_settings)
    return events


def test_the_program_runs_after_the_settings_are_read_and_the_agent_reads_what_it_prepared(
    wired,  # noqa: F811
    staged,
    monkeypatch,
) -> None:
    def run_app_program(container, files, program, payload, timeout):
        staged.append(("program", container, program, payload, files))
        return SAID

    monkeypatch.setattr(accounts, "run_app_program", run_app_program)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    assert staged == ["settings", "settings", ("program", CONTAINER, PROGRAM, {"card": CARD}, SET), "settings"]
    [call] = wired.seen.prompts
    assert data_program.PREPARED.format(programs=PROGRAM, said=SAID) in call.prompt
    [result] = wired.db.query(SkusacResult).filter(SkusacResult.run_id == run.id).all()
    assert result.outcome != HUMAN, "the card was tried"


def test_a_card_whose_data_could_not_be_prepared_goes_to_a_person_untried(wired, staged, monkeypatch) -> None:  # noqa: F811
    def run_app_program(container, files, program, payload, timeout):
        raise accounts.AccountsUnavailable(f"program v kontajneri {container} skončil chybou: KeyError: 'vat_periods'")

    monkeypatch.setattr(accounts, "run_app_program", run_app_program)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    [result] = wired.db.query(SkusacResult).filter(SkusacResult.run_id == run.id).all()
    why = data_program.FAILED.format(path=PROGRAM, why="KeyError: 'vat_periods'")
    assert (result.outcome, result.said) == (HUMAN, data_program.NOT_PREPARED.format(why=why))
    assert wired.seen.prompts == [], "the agent was not started"
    assert staged == ["settings", "settings", "settings"], "the settings were read after it, to be put back"


# -- the UAT tab and the charter -----------------------------------------------------------------------------------


def test_the_uat_tab_gets_the_cards_programs(client, project):  # noqa: F811
    db, root, owner, v010, *_ = project
    _write(root, uat_guide.relative_path("0.2.0"), GUIDE)
    uat_guide.test_set_dir(root, "0.2.0").mkdir(parents=True, exist_ok=True)
    (uat_guide.test_set_dir(root, "0.2.0") / "skoncene-obdobie.py").write_text(SOURCE, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    _as(db, owner)
    slug = db.get(Project, v010.project_id).slug

    (section,) = client.get(f"/api/v1/projects/{slug}/uat-guide", params={"version": "0.2.0"}).json()["sections"]

    assert section["programs"] == [PROGRAM]


def test_the_charter_tells_skusac_not_to_make_the_prepared_data_again() -> None:
    charter = " ".join((ROOT / "templates" / "skusac-charter.md").read_text(encoding="utf-8").split())

    assert "pripraví NEX Studio Visual pred kartou programom skúšobnej sady" in charter
    assert "Nerob ich znovu rukami — skúšaj kartu na nich." in charter
