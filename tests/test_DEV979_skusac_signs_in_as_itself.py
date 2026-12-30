"""DEV-979 — Tester UAT signs in with its own accounts, and their passwords never reach a text.

Director 28.12.2026: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu“ — step 2 of six. Every app
keeps its people in the template's table and NEX Manager says who may open which app; the accounts are made by the
app's own code in its UAT backend, with a password made for the run. Measured the same day on MÁGERSTAV's UAT: both
accounts signed in to NEX Manager, the person opened NEX Inbox from it, Tester signed in to Orthodox Hermenia at SKIT —
and before the browser hid it, the accessibility tree after the login carried the typed password.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import sys
import types
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Uuid, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.services import deploy, uat_provisioner
from backend.services.skusac import accounts, browser

COMPOSE = """
services:
  migrate:
    container_name: uat-mager-manager-migrate
    restart: "no"
  backend:
    container_name: uat-mager-manager-backend
  frontend:
    container_name: uat-mager-manager-frontend
"""


@pytest.fixture
def uat_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "uat"
    monkeypatch.setattr(uat_provisioner, "UAT_ROOT", root)
    return root


def _installation(root: Path, customer: str, app: str) -> Path:
    folder = root / customer / app
    folder.mkdir(parents=True)
    (folder / "docker-compose.yml").write_text(COMPOSE.replace("manager", app.removeprefix("nex-")), encoding="utf-8")
    return folder


# --- which container ------------------------------------------------------------------------------------------------


def test_the_backend_is_the_running_service_named_backend(uat_root: Path) -> None:
    folder = _installation(uat_root, "mager", "nex-manager")
    assert accounts.backend_container(folder) == "uat-mager-manager-backend"


def test_no_compose_or_a_broken_one_has_no_backend(uat_root: Path) -> None:
    folder = uat_root / "mager" / "nex-inbox"
    folder.mkdir(parents=True)
    assert accounts.backend_container(folder) is None
    (folder / "docker-compose.yml").write_text("services: [: broken", encoding="utf-8")
    assert accounts.backend_container(folder) is None


# --- making the accounts --------------------------------------------------------------------------------------------


@pytest.fixture
def program(monkeypatch: pytest.MonkeyPatch):
    seen: list[tuple[str, dict]] = []
    answer = {"line": ""}

    def fake(container: str, payload: dict) -> str:
        seen.append((container, payload))
        if answer["line"] == "":
            names = [a["username"] for a in payload["accounts"]]
            return json.dumps({"ok": True, "accounts": names, "granted": 2, "ids": {n: f"id-{n}" for n in names}})
        if isinstance(answer["line"], Exception):
            raise answer["line"]
        return answer["line"]

    monkeypatch.setattr(accounts, "_run_program", fake)
    return types.SimpleNamespace(seen=seen, answer=answer)


#: DEV-1126 — the accounts of a run of NEX Inbox.
INBOX = accounts.for_project("nex-inbox")


def test_both_accounts_get_a_fresh_password_of_their_own(uat_root: Path, program) -> None:
    folder = _installation(uat_root, "mager", "nex-manager")
    made = accounts.ensure(folder, INBOX, grant_modules=True)
    first, second = made.passwords, accounts.ensure(folder, INBOX, grant_modules=True).passwords
    assert set(first) == {"skusac-nex-inbox", "skusac-nex-inbox-pouzivatel"}
    # DEV-1002 — and their ids there, which tell Tester's own accounts from other people's.
    assert made.ids == {
        "skusac-nex-inbox": "id-skusac-nex-inbox",
        "skusac-nex-inbox-pouzivatel": "id-skusac-nex-inbox-pouzivatel",
    }
    assert first["skusac-nex-inbox"] not in repr(made), "a password is never printed"
    assert len(set(first.values()) | set(second.values())) == 4
    assert all(len(p) >= 32 for p in first.values())
    container, payload = program.seen[0]
    assert container == "uat-mager-manager-backend" and payload["grant_modules"] is True
    assert [(a["username"], a["role"]) for a in payload["accounts"]] == [
        ("skusac-nex-inbox", "admin"),
        ("skusac-nex-inbox-pouzivatel", "user"),
    ]
    assert {a["username"]: a["password"] for a in payload["accounts"]} == first


def test_outside_uat_nothing_runs(tmp_path: Path, uat_root: Path, program) -> None:
    prod = tmp_path / "customers" / "mager" / "nex-manager"
    prod.mkdir(parents=True)
    (prod / "docker-compose.yml").write_text(COMPOSE, encoding="utf-8")
    with pytest.raises(accounts.AccountsUnavailable, match="len v UAT"):
        accounts.ensure(prod, INBOX, grant_modules=True)
    sneaky = uat_root / ".." / "customers" / "mager" / "nex-manager"
    with pytest.raises(accounts.AccountsUnavailable, match="len v UAT"):
        accounts.ensure(sneaky, INBOX, grant_modules=True)
    assert program.seen == []


def test_an_installation_without_a_backend_says_so(uat_root: Path, program) -> None:
    folder = uat_root / "mager" / "nex-inbox"
    folder.mkdir(parents=True)
    with pytest.raises(accounts.AccountsUnavailable, match="nenašiel backend"):
        accounts.ensure(folder, INBOX, grant_modules=False)
    assert program.seen == []


@pytest.mark.parametrize(
    ("line", "said"),
    [
        (accounts.AccountsUnavailable("program v kontajneri x skončil chybou: ImportError"), "ImportError"),
        (OSError("docker missing"), "neodpovedal: OSError"),
        ("not json", "nezrozumiteľne"),
        (json.dumps({"ok": True, "accounts": ["skusac-nex-inbox"]}), "nezaložil"),
    ],
)
def test_a_program_that_did_not_make_both_accounts_stops_the_run(uat_root: Path, program, line, said) -> None:
    folder = _installation(uat_root, "mager", "nex-manager")
    program.answer["line"] = line
    with pytest.raises(accounts.AccountsUnavailable, match=said) as caught:
        accounts.ensure(folder, INBOX, grant_modules=True)
    sent = program.seen[-1][1]["accounts"]
    assert not any(a["password"] in str(caught.value) for a in sent)


# --- the program itself, run against the template's table in SQLite -------------------------------------------------


class _Base(DeclarativeBase):
    pass


class _User(_Base):
    __tablename__ = "kit_users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(100), unique=True)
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


class _Module(_Base):
    __tablename__ = "modules"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class _Grant(_Base):
    __tablename__ = "module_grants"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("kit_users.id"))
    module_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("modules.id"))


NOW = datetime(2026, 12, 28, 21, 0, tzinfo=timezone.utc)


@pytest.fixture
def app_db(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine("sqlite://")
    hashed = itertools.count()
    _Base.metadata.create_all(engine)
    kit = types.SimpleNamespace(_session_factory=lambda: Session(engine), clock=lambda: NOW, bcrypt_rounds=4)
    modules = {
        "app": types.ModuleType("app"),
        "app.kit": types.SimpleNamespace(kit=kit),
        "nex_app_kit": types.SimpleNamespace(User=_User),
        "nex_app_kit.passwords": types.SimpleNamespace(
            hash_password=lambda pw, rounds: f"h:{pw}:{next(hashed)}",
            verify_password=lambda pw, h: str(h).startswith(f"h:{pw}:"),
        ),
        "app.db": types.ModuleType("app.db"),
        "app.db.models": types.ModuleType("app.db.models"),
        "app.db.models.grant": types.SimpleNamespace(ModuleGrant=_Grant),
        "app.db.models.module": types.SimpleNamespace(Module=_Module),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    return engine


def _run(engine, monkeypatch: pytest.MonkeyPatch, capsys, *, grant: bool, passwords: tuple[str, str]) -> dict:
    payload = {
        "grant_modules": grant,
        "accounts": [
            {
                "username": a.username,
                "role": a.role,
                "first_name": a.first_name,
                "last_name": a.last_name,
                "password": p,
            }
            for a, p in zip(INBOX, passwords)
        ],
    }
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps(payload)))
    exec(compile(accounts.PROGRAM, "skusac-accounts", "exec"), {})
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_the_program_makes_both_accounts_ready_to_sign_in(app_db, monkeypatch, capsys) -> None:
    said = _run(app_db, monkeypatch, capsys, grant=False, passwords=("p-admin-123456", "p-person-123456"))
    ids = said.pop("ids")
    assert said == {"ok": True, "accounts": INBOX.usernames, "granted": 0}
    with Session(app_db) as db:
        users = {u.username: u for u in db.scalars(select(_User))}
    assert ids == {name: str(user.id) for name, user in users.items()}, "DEV-1002 — each account's id in the app"
    admin, person = (users[name] for name in INBOX.usernames)
    assert (admin.role, person.role) == ("admin", "user")
    assert admin.password_hash.startswith("h:p-admin-123456:") and person.password_hash.startswith("h:p-person-123456:")
    for user in (admin, person):
        assert user.is_active and not user.must_change_password and user.failed_logins == 0
        assert user.locked_until is None and user.source == "local" and user.first_name == "Tester"


def test_the_program_unlocks_a_spoilt_account_and_keeps_a_password_that_still_fits(app_db, monkeypatch, capsys) -> None:
    _run(app_db, monkeypatch, capsys, grant=False, passwords=("first-admin-pw", "first-person-pw"))
    with Session(app_db) as db:
        admin = db.scalars(select(_User).where(_User.username == INBOX.admin.username)).one()
        admin.role, admin.is_active, admin.must_change_password = "user", False, True
        admin.failed_logins, admin.locked_until = 7, NOW
        kept = admin.password_hash
        db.commit()
    _run(app_db, monkeypatch, capsys, grant=False, passwords=("first-admin-pw", "second-person-pw"))
    with Session(app_db) as db:
        users = {u.username: u for u in db.scalars(select(_User))}
    admin = users[INBOX.admin.username]
    assert (admin.role, admin.is_active, admin.must_change_password) == ("admin", True, False)
    assert (admin.failed_logins, admin.locked_until) == (0, None)
    assert admin.password_hash == kept  # a password that still fits is not hashed again
    assert users[INBOX.person.username].password_hash.startswith("h:second-person-pw:")
    assert len(users) == 2


def test_in_nex_manager_both_accounts_get_every_app_once(app_db, monkeypatch, capsys) -> None:
    with Session(app_db) as db:
        db.add_all([_Module(), _Module(), _Module()])
        db.commit()
    first = _run(app_db, monkeypatch, capsys, grant=True, passwords=("admin-pw-1234", "person-pw-1234"))
    again = _run(app_db, monkeypatch, capsys, grant=True, passwords=("admin-pw-5678", "person-pw-5678"))
    assert (first["granted"], again["granted"]) == (6, 0)
    with Session(app_db) as db:
        pairs = {(g.user_id, g.module_id) for g in db.scalars(select(_Grant))}
        users = list(db.scalars(select(_User.id)))
        mods = list(db.scalars(select(_Module.id)))
    assert pairs == {(u, m) for u in users for m in mods}


# --- which installations --------------------------------------------------------------------------------------------


def _customer() -> Customer:
    return Customer(slug="MAGER", subdomain=None, name="MÁGERSTAV s.r.o.")


def _project(slug: str, auth_mode: str) -> Project:
    return Project(slug=slug, type="standard", auth_mode=auth_mode, frontend_port=None, web_port=None)


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, bool]] = []

    def fake_ensure(
        folder: Path, run_accounts: accounts.Accounts, *, grant_modules: bool, emails: dict | None = None
    ) -> accounts.Made:
        calls.append((f"{folder.parent.name}/{folder.name}", grant_modules))
        admin, person = run_accounts.usernames
        return accounts.Made({admin: "x" * 32, person: "y" * 32}, {admin: "id-1"})

    monkeypatch.setattr(accounts, "ensure", fake_ensure)
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {"mager": "https://uat-mager-manager.icc.sk"})
    return calls


def test_an_app_opened_from_nex_manager_signs_in_there_with_every_app_granted(uat_root, made) -> None:
    _installation(uat_root, "mager", "nex-manager")
    doors = accounts.doors(None, _customer(), _project("nex-inbox", "token"))  # type: ignore[arg-type]
    assert [d.address for d in doors] == ["https://uat-mager-manager.icc.sk"]
    assert made == [("mager/nex-manager", True)]
    assert "x" * 32 not in repr(doors)


def test_an_app_with_its_own_password_gets_its_accounts_too(uat_root, made) -> None:
    _installation(uat_root, "mager", "nex-manager")
    _installation(uat_root, "mager", "orthodox-hermenia")
    doors = accounts.doors(None, _customer(), _project("orthodox-hermenia", "password"))  # type: ignore[arg-type]
    assert [d.address for d in doors] == [
        "https://uat-mager-manager.icc.sk",
        "https://uat-mager-orthodox-hermenia.icc.sk",
    ]
    assert made == [("mager/nex-manager", True), ("mager/orthodox-hermenia", False)]


def test_nex_manager_itself_is_one_door(uat_root, made) -> None:
    _installation(uat_root, "mager", "nex-manager")
    doors = accounts.doors(None, _customer(), _project("nex-manager", "password"))  # type: ignore[arg-type]
    assert len(doors) == 1 and made == [("mager/nex-manager", True)]


def test_without_a_manager_on_uat_a_token_app_has_no_door(uat_root, made) -> None:
    assert accounts.doors(None, _customer(), _project("nex-inbox", "token")) == []  # type: ignore[arg-type]
    assert made == []


# --- signing in, and what the answers carry -------------------------------------------------------------------------


class _Browser:
    def __init__(self, fail_at: str | None = None) -> None:
        self.fail_at = fail_at
        self.steps: list[tuple[str, dict]] = []
        self.hidden: set[str] = set()

    def hide(self, *values: str) -> None:
        assert not self.steps, "the passwords are hidden before the first step"
        self.hidden.update(values)

    async def step(self, op: str, **params) -> dict:
        self.steps.append((op, params))
        if op == self.fail_at:
            return {"ok": False, "error": "Timeout 15000ms exceeded."}
        return {"ok": True, "url": "https://uat-mager-manager.icc.sk/", "text": "Nesprávne meno alebo heslo."}


PASSWORDS = {"skusac": "A" * 32, "skusac-pouzivatel": "B" * 32}


def test_signing_in_types_the_password_into_its_field_only(monkeypatch) -> None:
    b = _Browser()
    answer = asyncio.run(accounts.sign_in(b, "https://uat-mager-manager.icc.sk/", "skusac", PASSWORDS))
    assert answer["signed_in"] is True and answer["ok"] is True
    assert b.hidden == set(PASSWORDS.values())
    assert [op for op, _ in b.steps] == ["window", "open", "fill", "fill", "click", "wait", "read"]
    with_password = [(op, p) for op, p in b.steps if "A" * 32 in json.dumps(p)]
    assert with_password == [("fill", {"selector": accounts.PASSWORD_FIELD, "value": "A" * 32})]
    assert b.steps[5] == ("wait", {"selector": accounts.PASSWORD_FIELD, "state": "detached"})


def test_each_account_signs_in_in_a_new_window_of_its_own() -> None:
    """DEV-983 — the other account's session stays in its window and never meets this sign-in (29.12.2026: the user's
    sign-in found the administrator still signed in to NEX Manager and failed)."""
    b = _Browser()
    asyncio.run(accounts.sign_in(b, "https://uat-mager-manager.icc.sk/", "skusac-pouzivatel", PASSWORDS))
    assert b.steps[0] == ("window", {"name": "skusac-pouzivatel", "fresh": True})
    english = _Browser()
    asyncio.run(accounts.sign_in(english, "https://uat-mager-manager.icc.sk/", "skusac", PASSWORDS, "en-US"))
    assert english.steps[0] == ("window", {"name": "skusac", "fresh": True, "locale": "en-US"})


def test_a_refused_sign_in_says_where_it_stopped_and_what_the_page_shows() -> None:
    b = _Browser(fail_at="wait")
    answer = asyncio.run(accounts.sign_in(b, "https://uat-mager-manager.icc.sk/", "skusac-pouzivatel", PASSWORDS))
    assert (answer["signed_in"], answer["ok"], answer["failed_step"]) == (False, False, "wait")
    assert answer["text"] == "Nesprávne meno alebo heslo." and "15000ms" in answer["error"]


def test_an_account_the_run_does_not_have_is_refused() -> None:
    with pytest.raises(accounts.AccountsUnavailable, match="admin"):
        asyncio.run(accounts.sign_in(_Browser(), "https://uat-mager-manager.icc.sk/", "admin", PASSWORDS))


def test_a_hidden_value_is_masked_in_every_corner_of_an_answer() -> None:
    secret = "S3cr3t-pass-word"
    answer = {"tree": f'- textbox "Heslo": {secret}', "events": [{"url": f"x?p={secret}"}], "n": 3, "ok": True}
    assert browser.masked(answer, {secret}) == {
        "tree": f'- textbox "Heslo": {browser.MASK}',
        "events": [{"url": f"x?p={browser.MASK}"}],
        "n": 3,
        "ok": True,
    }


def test_the_run_masks_what_it_was_told_to_hide_in_every_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "Z" * 32

    class _Proc:
        returncode = None

        def __init__(self) -> None:
            self.stdout = asyncio.StreamReader()
            self.stdin = types.SimpleNamespace(write=self._write, drain=self._drain)

        def _write(self, data: bytes) -> None:
            self.stdout.feed_data((json.dumps({"ok": True, "tree": f"textbox: {secret}"}) + "\n").encode())

        async def _drain(self) -> None: ...

    async def run() -> dict:
        b = browser.FencedBrowser(["uat-mager-manager.icc.sk"], run="zz")
        b._proc = _Proc()  # type: ignore[assignment]
        b.hide(secret, "")
        return await b.step("read")

    assert asyncio.run(run())["tree"] == f"textbox: {browser.MASK}"
