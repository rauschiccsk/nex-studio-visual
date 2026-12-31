"""DEV-1279 — an app whose accounts need more than the template (its own approval, a membership, an invitation) makes
Tester's accounts valid itself: its program ``docs/specs/uat/tester_accounts.py`` runs in the backend of its UAT
installation right after NEX Studio Visual made the accounts, never in PROD; a program that fails stops the run with
a sentence.

30.12.2026 Orthodox Register 0.3.0 at the eparchy: an account is valid only when the eparchy's management approved it,
so Tester's two accounts waited for the approval, saw only the overview, and 86 of 92 cards stayed undone. Director:
„…implementovať budeme v nasledujúcom balíku“; the package with this ticket: „Súhlasím“.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.services import deploy, uat_guide
from backend.services.skusac import accounts, fence, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV979_skusac_signs_in_as_itself import _installation, uat_root  # noqa: F401 — the fixture by name
from tests.test_DEV980_skusac_tries_the_cards import _Ctx
from tests.test_DEV1064_a_carried_card_gets_its_own_test_files import _world

REGISTER = accounts.for_project("orthodox-register")
PROGRAM = "import json, sys\nprint('Kontá schválené, používateľ je členom vedenia.')\n".encode("utf-8")
SAID = "Kontá schválené, používateľ je členom vedenia."


# --- the program in the app ----------------------------------------------------------------------------------------


@pytest.fixture
def container(monkeypatch):
    seen: list[tuple] = []
    answer: dict = {"line": SAID}

    def run(name, files, program, payload, timeout=0):
        seen.append((name, files, program, payload, timeout))
        if isinstance(answer["line"], BaseException):
            raise answer["line"]
        return answer["line"]

    monkeypatch.setattr(accounts, "run_app_program", run)
    return seen, answer


def test_the_program_runs_in_the_apps_uat_backend_with_names_and_roles_never_a_password(
    uat_root: Path,  # noqa: F811
    container,
) -> None:
    seen, _answer = container
    folder = _installation(uat_root, "eparchia", "orthodox-register")

    said = accounts.prepare(folder, REGISTER, PROGRAM)

    assert said == SAID
    ((name, files, program, payload, timeout),) = seen
    assert name == "uat-mager-orthodox-register-backend"
    assert (files, program) == ({"tester_accounts.py": PROGRAM}, "tester_accounts.py"), "DEV-1309 — as a file"
    assert payload == {
        "accounts": [
            {"username": "skusac-orthodox-register", "role": "admin"},
            {"username": "skusac-orthodox-register-pouzivatel", "role": "user"},
        ]
    }
    assert timeout == runner.settings.skusac_data_program_seconds


def test_a_program_that_says_nothing_is_done(uat_root: Path, container) -> None:  # noqa: F811
    _seen, answer = container
    answer["line"] = ""

    assert accounts.prepare(_installation(uat_root, "eparchia", "orthodox-register"), REGISTER, PROGRAM) == "hotovo"


def test_outside_uat_the_program_never_runs(tmp_path: Path, uat_root: Path, container) -> None:  # noqa: F811
    seen, _answer = container
    prod = tmp_path / "customers" / "eparchia" / "orthodox-register"
    prod.mkdir(parents=True)
    (prod / "docker-compose.yml").write_text("services: {}", encoding="utf-8")

    with pytest.raises(accounts.AccountsUnavailable, match="len v UAT"):
        accounts.prepare(prod, REGISTER, PROGRAM)

    assert seen == []


@pytest.mark.parametrize(
    ("failure", "sentence"),
    [
        (
            accounts.AccountsUnavailable("program v kontajneri uat-x-backend skončil chybou: KeyError: 'approved'"),
            "program aplikácie docs/specs/uat/tester_accounts.py na prípravu Testerových kont skončil chybou: "
            "KeyError: 'approved'",
        ),
        (
            subprocess.TimeoutExpired("docker", 300),
            "program aplikácie docs/specs/uat/tester_accounts.py na prípravu Testerových kont nedobehol do 300 sekúnd",
        ),
        (
            FileNotFoundError(2, "No such file or directory"),
            "program aplikácie docs/specs/uat/tester_accounts.py na prípravu Testerových kont skončil chybou: "
            "No such file or directory",
        ),
    ],
    ids=["failed", "timed-out", "no-docker"],
)
def test_a_program_that_fails_is_said_in_a_sentence(
    uat_root: Path,  # noqa: F811
    container,
    monkeypatch,
    failure,
    sentence,
) -> None:
    _seen, answer = container
    answer["line"] = failure
    monkeypatch.setattr(runner.settings, "skusac_data_program_seconds", 300)

    with pytest.raises(accounts.AccountsUnavailable) as said:
        accounts.prepare(_installation(uat_root, "eparchia", "orthodox-register"), REGISTER, PROGRAM)

    assert str(said.value) == sentence


def test_a_program_that_is_not_text_never_runs(uat_root: Path, container) -> None:  # noqa: F811
    seen, _answer = container

    with pytest.raises(accounts.AccountsUnavailable) as said:
        accounts.prepare(_installation(uat_root, "eparchia", "orthodox-register"), REGISTER, b"\xff\xfe\x00")

    assert str(said.value) == (
        "program aplikácie docs/specs/uat/tester_accounts.py na prípravu Testerových kont nie je text v UTF-8"
    )
    assert seen == []


# --- the program as the verified commit has it ---------------------------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def test_the_program_is_read_from_the_verified_commit(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    path = repo / accounts.PREPARE_PROGRAM
    path.parent.mkdir(parents=True)
    path.write_bytes(PROGRAM)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "program")
    verified = _git(repo, "rev-parse", "HEAD")
    path.write_bytes(b"print('changed after it was verified')\n")
    _git(repo, "commit", "-q", "-am", "later")

    assert uat_guide.repo_file(repo, verified, accounts.PREPARE_PROGRAM) == PROGRAM
    assert uat_guide.repo_file(repo, verified, "docs/specs/uat/none.py") is None
    assert uat_guide.repo_file(repo, None, accounts.PREPARE_PROGRAM) is None


# --- the run --------------------------------------------------------------------------------------------------------


def _load(project, monkeypatch, *, program, doors=True):  # noqa: F811
    """A run's start with the app's program in its verified commit (or none): what happened, in order."""
    db, customer, version = _world(project)
    events: list = []
    monkeypatch.setattr(runner, "SessionLocal", lambda: _Ctx(db))
    monkeypatch.setattr(runner, "known_secret_values", lambda db, p: [])
    monkeypatch.setattr(fence, "allowed_hosts", lambda db, c, p: [])
    monkeypatch.setattr(fence, "other_apps", lambda db, c, p: {})
    monkeypatch.setattr(deploy, "uat_addresses", lambda c, p: {})
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {})
    door = accounts.Door("https://uat-eparchia-register.icc.sk", {"skusac-x": "heslo"})
    monkeypatch.setattr(
        accounts, "doors", lambda db, c, p, emails=None: events.append("doors") or ([door] if doors else [])
    )

    def read(repo, sha, rel):
        events.append(("read", repo, sha, rel))
        return program

    def prepare(folder, run_accounts, source):
        events.append(("prepare", folder, run_accounts, source))
        if isinstance(prepare.fails, Exception):
            raise prepare.fails
        return SAID

    prepare.fails = None
    monkeypatch.setattr(uat_guide, "repo_file", read)
    monkeypatch.setattr(accounts, "prepare", prepare)
    run = runner.SkusacRun(customer_id=customer.id, version_id=version.id, status="queued", cards=[], steps=[])
    db.add(run)
    db.flush()
    return db, customer, run, events, prepare


def test_the_apps_program_runs_after_the_accounts_are_made_and_every_card_is_told(project, monkeypatch) -> None:  # noqa: F811
    db, customer, run, events, _prepare = _load(project, monkeypatch, program=PROGRAM)

    ctx, _cards = runner._load(run.id)

    app = db.get(Project, customer.project_id)
    found = runner.cards_to_try(db, db.get(Customer, customer.id), db.get(runner.Version, run.version_id))
    assert events == [
        "doors",
        ("read", found.repo, found.sha, accounts.PREPARE_PROGRAM),
        ("prepare", runner._app_dir(customer, app), ctx.run_accounts, PROGRAM),
    ]
    assert ctx.accounts_prepared == SAID
    told = runner.card_prompt(ctx, runner.uat_guide.Section(title="Karta"), 1, 1, "")
    # The world has no address of the app, so the part before ends in an empty line of its own.
    sign_in = next(p.strip() for p in told.split("\n\n") if p.strip().startswith("Prihlásenie (nástroj sign_in):"))
    assert sign_in.splitlines()[-1] == f"Kontá Testera pripravila aplikácia vlastným programom: {SAID}"


@pytest.mark.parametrize(("program", "doors"), [(None, True), (PROGRAM, False)], ids=["no-program", "no-door"])
def test_an_app_without_the_program_or_not_signed_in_to_runs_as_before(project, monkeypatch, program, doors) -> None:  # noqa: F811
    _db, _customer, run, events, _prepare = _load(project, monkeypatch, program=program, doors=doors)

    ctx, _cards = runner._load(run.id)

    assert not [e for e in events if e[0] == "prepare"]
    assert ctx.accounts_prepared == ""
    assert "Kontá Testera pripravila" not in runner.card_prompt(ctx, runner.uat_guide.Section(title="Karta"), 1, 1, "")


def test_a_program_that_fails_stops_the_run_with_its_sentence(project, monkeypatch) -> None:  # noqa: F811
    _db, _customer, run, _events, prepare = _load(project, monkeypatch, program=PROGRAM)
    prepare.fails = accounts.AccountsUnavailable(
        "program aplikácie docs/specs/uat/tester_accounts.py na prípravu Testerových kont skončil chybou: KeyError"
    )

    with pytest.raises(accounts.AccountsUnavailable, match="^program aplikácie docs/specs/uat/tester_accounts.py"):
        runner._load(run.id)


# --- the builder's charter -----------------------------------------------------------------------------------------


def test_the_builder_is_told_when_and_how_to_write_the_program() -> None:
    charter = " ".join(
        (Path(runner.__file__).resolve().parents[3] / "templates" / "ai-agent-charter.md")
        .read_text(encoding="utf-8")
        .split()
    )

    assert f"program `{accounts.PREPARE_PROGRAM}`" in charter
    assert '{"accounts": [{"username": "…", "role": "admin"}, {"username": "…", "role": "user"}]}' in charter
    assert "hneď po založení kont, nikdy v PROD" in charter
    assert "keď to nevie, skončí chybou — beh Testera sa vtedy zastaví s touto vetou" in charter
