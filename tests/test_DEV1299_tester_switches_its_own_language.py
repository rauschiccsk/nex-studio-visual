"""DEV-1299 — Tester may switch the language of its OWN account in the customer's NEX Manager for a card; the cockpit
switches it back to the installation's default after that card and at the start of every run.

31.12.2026, NEX DualBook 0.9.1 and 0.9.2 at MÁGERSTAV: the card „Banka bez nových výpisov po maďarsky a po anglicky“
ended for a person — NEX Manager → Moje konto → Jazyk „Magyar“ was refused by the browser's guard (403), though the
account's language is Tester's own setting, not the customer's environment. nex-app-kit's ``PUT /api/v1/auth/language``
changes only the signed-in account: its body is the language alone.
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import types
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import Boolean, DateTime, Integer, String, Uuid, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from backend.db.models.projects import Project
from backend.services.skusac import accounts, browser, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV978_the_fenced_browser_of_skusac import (  # noqa: F401 — the fixture is used by name
    CONFIG,
    _Context,
    worker_module,
)
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    MANAGER,
    FakeBrowser,
    _drive,
    _results,
    wired,
)
from tests.test_DEV1002_skusac_leaves_the_environment_as_it_was import GROUP, MANAGER_HOST, MODULE, OTHER, OWN
from tests.test_uat_checks import DETAIL, ISDOC

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
LANGUAGE = "/api/v1/auth/language"
TRIED = accounts.for_project("nex-dualbook")


def _allows(module, method: str, path: str, body: object = None) -> bool:
    return module.guard_allows(method, path, None if body is None else json.dumps(body), set(OWN))


# --- the guard: its own account's language, nothing more --------------------------------------------------------------


@pytest.mark.parametrize("path", [LANGUAGE, f"{LANGUAGE}/"])
def test_the_guard_lets_tester_switch_its_own_accounts_language(worker_module, path) -> None:  # noqa: F811
    assert _allows(worker_module, "PUT", path, {"language": "hu"})


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PATCH", LANGUAGE, {"language": "hu"}),
        ("POST", LANGUAGE, {"language": "hu"}),
        ("DELETE", LANGUAGE, None),
        ("PUT", LANGUAGE, None),
        ("PUT", LANGUAGE, {"language": 7}),
        ("PUT", LANGUAGE, {"language": "hu", "user_id": OTHER}),  # never more than the language
        ("PUT", LANGUAGE, ["hu"]),
        ("PUT", f"{LANGUAGE}/{OTHER}", {"language": "hu"}),
        ("PATCH", "/api/v1/auth/me", {"first_name": "Tester"}),  # its own profile stays as it is
        ("PATCH", f"/api/v1/users/{OTHER}", {"language": "hu"}),  # another person's language
        ("PATCH", f"/api/v1/users/{OWN[0]}", {"language": "hu"}),  # the administrators' route, even to itself
        ("PUT", "/api/v1/settings/language", {"value": "hu"}),  # the installation's language
        ("POST", "/api/v1/modules", {"slug": "chat-desk", "base_url": "https://x"}),
        ("POST", f"/api/v1/groups/{GROUP}/members", {"user_ids": [OTHER]}),
        ("POST", f"/api/v1/modules/{MODULE}/grants", {"user_id": OTHER}),
    ],
)
def test_every_other_write_to_nex_manager_stays_refused(worker_module, method, path, body) -> None:  # noqa: F811
    assert not _allows(worker_module, method, path, body)


# --- which card switched it -------------------------------------------------------------------------------------------


class _ListeningContext(_Context):
    """A window that keeps every handler it is given, by event."""

    def on(self, event: str, handler: object) -> None:
        self.handlers = {**getattr(self, "handlers", {}), event: handler}
        if event == "page":
            self.on_page = handler


def test_the_browser_notes_a_switch_of_its_own_language_in_every_window(worker_module) -> None:  # noqa: F811
    contexts: list[_ListeningContext] = []

    def open_context(locale: str) -> _ListeningContext:
        contexts.append(_ListeningContext())
        return contexts[-1]

    worker = worker_module.Worker(open_context, CONFIG)
    worker.op_window("skusac-pouzivatel", fresh=True)

    for context in contexts:
        heard = context.handlers["request"]
        heard(types.SimpleNamespace(method="GET", url=f"https://{MANAGER_HOST}{LANGUAGE}"))
        heard(types.SimpleNamespace(method="PUT", url=f"https://{MANAGER_HOST}/api/v1/auth/me"))
        heard(types.SimpleNamespace(method="PUT", url=f"https://{MANAGER_HOST}{LANGUAGE}"))
    assert worker._drain()["language_changes"] == [MANAGER_HOST, MANAGER_HOST]


class _Proc:
    """The browser's process as a step meets it: it takes the step and gives *answer*."""

    def __init__(self, answer: dict) -> None:
        self.returncode = None
        self.stdout = asyncio.StreamReader()
        self.stdout.feed_data((json.dumps(answer) + "\n").encode())
        self.stdin = types.SimpleNamespace(write=lambda data: None, drain=self._drain)

    async def _drain(self) -> None:
        return None


@pytest.mark.parametrize(("answer", "changed"), [({"ok": True, "language_changes": [MANAGER_HOST]}, True), ({}, False)])
def test_the_backend_learns_the_card_switched_the_language_and_the_agent_is_not_told(answer, changed) -> None:
    fenced = browser.FencedBrowser([MANAGER_HOST])

    async def step() -> dict:
        fenced._proc = _Proc({"ok": True, **answer})
        return await fenced.step("click", selector="text=Magyar")

    said = asyncio.run(step())

    assert fenced.language_changed is changed
    assert "language_changes" not in said


# --- the language goes back -------------------------------------------------------------------------------------------


class _Base(DeclarativeBase):
    pass


class _User(_Base):
    """The template's account (``nex_app_kit.User``) with its language (``None`` — the installation's)."""

    __tablename__ = "kit_users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean)
    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    must_change_password: Mapped[bool] = mapped_column(Boolean)
    failed_logins: Mapped[int] = mapped_column(Integer)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    language: Mapped[str | None] = mapped_column(String(8))


@pytest.fixture
def manager(monkeypatch, capsys):
    """NEX Manager's accounts in SQLite, Tester's two there switched to Hungarian; the accounts program of the cockpit
    runs against them in this Python instead of ``docker exec``."""
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    with Session(engine) as db:
        for account in TRIED:
            db.add(
                _User(
                    username=account.username,
                    password_hash="h:stare",
                    role=account.role,
                    is_active=True,
                    must_change_password=False,
                    failed_logins=0,
                    source="local",
                    created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                    language="hu",
                )
            )
        db.commit()
    kit = types.SimpleNamespace(
        _session_factory=lambda: Session(engine),
        clock=lambda: datetime(2027, 1, 1, tzinfo=timezone.utc),
        bcrypt_rounds=4,
    )
    for name, module in {
        "app": types.ModuleType("app"),
        "app.kit": types.SimpleNamespace(kit=kit),
        "nex_app_kit": types.SimpleNamespace(User=_User),
        "nex_app_kit.passwords": types.SimpleNamespace(
            hash_password=lambda pw, rounds: f"h:{pw}", verify_password=lambda pw, h: h == f"h:{pw}"
        ),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)

    def run(container: str, payload: dict) -> str:
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        exec(compile(accounts.PROGRAM, "skusac-accounts", "exec"), {})  # noqa: S102
        return capsys.readouterr().out.strip().splitlines()[-1]

    monkeypatch.setattr(accounts, "_run_program", run)
    monkeypatch.setattr(accounts, "backend_container", lambda folder: "uat-magerstav-manager-backend")

    def state() -> dict[str, tuple[str | None, str | None]]:
        with Session(engine) as db:
            return {u.username: (u.language, u.password_hash) for u in db.scalars(select(_User))}

    return types.SimpleNamespace(folder=accounts.uat_provisioner.UAT_ROOT / "magerstav" / "manager", state=state)


def test_a_run_starts_with_its_accounts_in_the_installations_language(manager) -> None:
    accounts.ensure(manager.folder, TRIED, grant_modules=False)

    assert [language for language, _hash in manager.state().values()] == [None, None]


def test_after_a_card_the_language_goes_back_and_the_password_stays(manager) -> None:
    door = accounts.Door(MANAGER, {}, {}, manager.folder)

    said = accounts.restore_language([door], TRIED)

    assert said == accounts.LANGUAGE_RESTORED
    assert manager.state() == {account.username: (None, "h:stare") for account in TRIED}, "signed-in windows stay"


def test_a_language_that_cannot_go_back_is_said(manager, monkeypatch) -> None:
    def refused(container: str, payload: dict) -> str:
        raise accounts.AccountsUnavailable("program v kontajneri c skončil chybou: ImportError")

    monkeypatch.setattr(accounts, "_run_program", refused)

    said = accounts.restore_language([accounts.Door(MANAGER, {}, {}, manager.folder)], TRIED)

    assert said == accounts.LANGUAGE_NOT_RESTORED.format(why="program v kontajneri c skončil chybou: ImportError")


class _SwitchingBrowser(FakeBrowser):
    """The card DETAIL switches its own language — a browser that opens the app of a card after the run's first."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.language_changed = False

    async def step(self, op, **params):
        cards = FakeBrowser.made[1:]
        if op == "open" and cards and self is cards[0]:
            self.language_changed = True
        return await super().step(op, **params)


def test_after_the_card_that_switched_it_the_language_goes_back_and_after_no_other(wired, monkeypatch) -> None:  # noqa: F811
    restored: list[tuple[list, accounts.Accounts]] = []
    monkeypatch.setattr(runner, "FencedBrowser", _SwitchingBrowser)
    monkeypatch.setattr(
        accounts, "restore_language", lambda doors, run_accounts: restored.append((doors, run_accounts)) or "Späť."
    )
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    [(doors, run_accounts)] = restored
    slug = wired.db.get(Project, wired.customer.project_id).slug
    assert [d.address for d in doors] == [MANAGER] and run_accounts == accounts.for_project(slug)
    found = _results(wired.db, run.id)
    assert found[DETAIL].said.endswith("Späť.") and "Späť." not in found[ISDOC].said


def test_the_charter_says_tester_may_switch_its_own_language() -> None:
    charter = CHARTER.read_text(encoding="utf-8")
    flat = " ".join(charter.split())
    assert "Jazyk svojho konta smieš pre kartu prepnúť v NEX Manageri zákazníka v časti „Moje konto“" in flat
    assert "po karte ho NEX Studio Visual vráti na predvolený jazyk inštalácie samo" in flat
