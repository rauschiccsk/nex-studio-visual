"""DEV-1309 — an app's own program (the data program of a card, the program that makes Tester's accounts valid) runs
in the app's UAT backend as a file, the way the app's own tests run it: its test set beside it, ``__file__`` there,
started from the backend's working folder; the temporary folder goes away after it.

31.12.2026, NEX HelpDesk 1.2.2 at ICC s.r.o.: ``skuska/hovory_a_otazky.py`` found the app's code by ``__file__``;
NEX Studio Visual sent it as text (``python3 -c``), it ended with „NameError: name '__file__' is not defined“ and five
cards stayed untried, while the app's own test, which runs the program as a file, passed. The Director: „Súhlasím“.

The runner here is the real one; only ``docker exec -i <container>`` is left out, so the program runs on this machine
in a folder that stands for the backend's working folder.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.services import uat_guide
from backend.services.skusac import accounts, data_program
from tests.test_delivered_tokens_statement import _git, _write

ROOT = Path(__file__).resolve().parents[1]
CONTAINER = "uat-icc-helpdesk-backend"
CARD = "Šípka späť z detailu hovoru vráti vybraný výsledok"
PROGRAM = "skuska/hovory_a_otazky.py"
#: Finds the app's code the way NEX HelpDesk's program does — from its own place, then the working folder — and
#: reads a file of the set beside it.
SOURCE = """
import json, sys
from pathlib import Path

here = Path(__file__).resolve()
app = next(f for f in [*here.parents, Path.cwd()] if (f / "app" / "models.py").is_file())
card = json.load(sys.stdin)["card"]
calls = (here.parent / "hovory.json").read_text(encoding="utf-8")
print("folder", here.parent.parent)
print(f"Pripravené pre kartu {card}: hovory {calls} z kódu v {app.name}")
"""
CALLS = '["vybavený", "neúplný"]'


@pytest.fixture
def backend(tmp_path: Path, monkeypatch) -> Path:
    """The backend's working folder (with the app's code) — ``docker exec`` runs there; here the program runs on this
    machine through the very runner, only without ``docker exec -i <container>``."""
    work = tmp_path / "app-backend"
    (work / "app").mkdir(parents=True)
    (work / "app" / "models.py").write_text("", encoding="utf-8")
    real = subprocess.run

    def run(argv, **kwargs):
        assert argv[:4] == ["docker", "exec", "-i", CONTAINER]
        return real([sys.executable, *argv[5:]], cwd=work, **kwargs)

    monkeypatch.setattr(accounts.subprocess, "run", run)
    return work


def _set(source: str = SOURCE) -> dict[str, bytes]:
    return {PROGRAM: source.encode("utf-8"), "skuska/hovory.json": CALLS.encode("utf-8"), "skuska/doklad.pdf": b"%PDF"}


def test_a_program_finds_itself_its_test_set_and_the_apps_code(backend: Path) -> None:
    said = data_program.prepare(CONTAINER, [PROGRAM], _set, CARD)

    assert said == f"Pripravené pre kartu {CARD}: hovory {CALLS} z kódu v app-backend"


def test_the_temporary_folder_goes_away_after_the_program(backend: Path, monkeypatch) -> None:
    lines: list[str] = []
    real = accounts._last_line
    monkeypatch.setattr(
        accounts, "_last_line", lambda done, container: lines.extend(done.stdout.splitlines()) or real(done, container)
    )

    accounts.run_app_program(CONTAINER, _set(), PROGRAM, {"card": CARD}, timeout=30)

    folder = Path(lines[0].removeprefix("folder "))
    assert folder.name.startswith("nsv-skuska-") and not folder.exists()


def test_a_program_that_fails_says_its_last_line_and_leaves_nothing(backend: Path, tmp_path: Path) -> None:
    marker = tmp_path / "where.txt"
    failing = (
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text(str(Path(__file__).resolve().parent.parent))\n"
        "raise KeyError('vat_periods')\n"
    )

    with pytest.raises(data_program.DataNotPrepared) as caught:
        data_program.prepare(CONTAINER, [PROGRAM], lambda: _set(failing), CARD)

    assert str(caught.value) == data_program.FAILED.format(path=PROGRAM, why="KeyError: 'vat_periods'")
    assert not Path(marker.read_text()).exists(), "the folder went away also when the program failed"


def test_a_program_that_does_not_finish_is_stopped_and_leaves_nothing(backend: Path, tmp_path: Path) -> None:
    marker = tmp_path / "where.txt"
    endless = (
        "import time\nfrom pathlib import Path\n"
        f"Path({str(marker)!r}).write_text(str(Path(__file__).resolve().parent.parent))\n"
        "time.sleep(60)\n"
    )

    with pytest.raises(subprocess.TimeoutExpired):
        accounts.run_app_program(CONTAINER, _set(endless), PROGRAM, {"card": CARD}, timeout=2)

    assert not Path(marker.read_text()).exists()


def test_the_whole_run_may_take_the_programs_time_and_the_margin(monkeypatch) -> None:
    asked = {}

    def run(argv, **kwargs):
        asked.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout="hotovo\n", stderr="")

    monkeypatch.setattr(accounts.subprocess, "run", run)

    assert accounts.run_app_program(CONTAINER, _set(), PROGRAM, {"card": CARD}, timeout=300) == "hotovo"
    assert asked["timeout"] == 300 + settings.skusac_app_program_margin_seconds


def test_testers_accounts_program_runs_as_a_file_too(backend: Path, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(accounts, "_uat_backend", lambda folder: CONTAINER)
    program = b"from pathlib import Path\nprint('Kont\\u00e1 platn\\u00e9:', Path(__file__).name)\n"

    said = accounts.prepare(tmp_path, accounts.for_project("nex-helpdesk"), program)

    assert said == "Kontá platné: tester_accounts.py"


# --- the test set -----------------------------------------------------------------------------------------------------


def test_the_test_set_is_every_file_beside_the_guide_by_its_name(tmp_path: Path) -> None:
    repo = tmp_path / "nex-helpdesk"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    beside = Path(uat_guide.relative_path("1.1.0")).parent
    _write(repo, uat_guide.relative_path("1.1.0"), "# Návod na skúšku v UAT\n")
    _write(repo, (beside / PROGRAM).as_posix(), SOURCE)
    _write(repo, (beside / "skuska/data/hovory.json").as_posix(), CALLS)
    _write(repo, (Path(uat_guide.relative_path("1.2.0")).parent / "skuska/iny.py").as_posix(), "print('iná verzia')\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "1.1.0")
    sha = _git(repo, "rev-parse", "HEAD").strip()

    files = uat_guide.test_set_files(repo, "1.1.0", sha)

    assert files == {PROGRAM: SOURCE.encode("utf-8"), "skuska/data/hovory.json": CALLS.encode("utf-8")}
    assert uat_guide.test_set_files(repo, "1.3.0", sha) == {} and uat_guide.test_set_files(repo, "1.1.0", None) == {}


# --- what the agents are told -----------------------------------------------------------------------------------------


def test_the_guide_rules_say_how_the_program_runs() -> None:
    rules = " ".join(uat_guide.BRIEF_RULE.format(path=uat_guide.relative_path("1.2.2")).split())
    assert "spustí v backende inštalácie UAT pred kartou ako súbor, z pracovného priečinka backendu" in rules
    assert "(`__file__` aj súbory v `skuska/` platia ako pri vlastnej skúške)" in rules
    assert 'na vstupe (stdin) dostane JSON `{"card": "<nadpis karty>"}`' in rules


def test_the_charter_says_testers_accounts_program_runs_as_a_file() -> None:
    charter = " ".join((ROOT / "templates" / "ai-agent-charter.md").read_text(encoding="utf-8").split())
    assert (
        "NEX Studio Visual ho spustí ako súbor (DEV-1309) v backende inštalácie UAT, z jeho pracovného priečinka"
        in charter
    )
