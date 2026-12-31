"""DEV-1289 — what a card changed in the personal data of Tester UAT's own accounts in the app goes back after it.

30.12.2026, Chat Desk 0.2.0 at Tibor: „Moje nastavenia“ of Tester's administrator kept a made-up Plane address left by
an earlier run, and three cards about Plane failed on it — only the app's settings went back after a card.

The programs run for real here — in this Python, on a small SQLite database, with a stand-in of the template
(``app.kit`` and ``nex_app_kit.User``) — instead of ``docker exec`` in the app's container.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import textwrap

import pytest

from backend.config.settings import settings
from backend.services.skusac import accounts, personal_state, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    FakeBrowser,
    _drive,
    _results,
    wired,
)
from tests.test_DEV1088_skusac_comes_back_to_a_card_put_off import (  # noqa: F401 — the fixture is used by name
    _run_accounts,
    _start,
    later,
)
from tests.test_uat_checks import DETAIL, ISDOC

#: The real program runner — the suite's default stands in for apps without personal data.
REAL_RUN = personal_state._run
TRIED = accounts.for_project("chat-desk")
ADMIN, PERSON = TRIED.usernames
JANA = "jana"
CONTAINER = "uat-tibor-chat-desk-backend"

KIT = {
    "nex_app_kit/__init__.py": """
        from sqlalchemy import String
        from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

        class Base(DeclarativeBase):
            pass

        class User(Base):
            __tablename__ = "kit_users"
            id: Mapped[str] = mapped_column(String(36), primary_key=True)
            username: Mapped[str] = mapped_column(String(50), unique=True)
    """,
    "app/__init__.py": "",
    "app/kit.py": """
        import os
        from types import SimpleNamespace
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        kit = SimpleNamespace(_session_factory=sessionmaker(bind=create_engine(os.environ["KIT_DB"])))
    """,
}

SCHEMA = """
CREATE TABLE kit_users (id VARCHAR(36) PRIMARY KEY, username VARCHAR(50) UNIQUE);
CREATE TABLE plane_settings (
    user_id VARCHAR(36) PRIMARY KEY REFERENCES kit_users(id), base_url TEXT, api_key BLOB, params JSON,
    updated_at DATETIME
);
CREATE TABLE area_instructions (
    user_id VARCHAR(36) REFERENCES kit_users(id), area VARCHAR(20), text TEXT, PRIMARY KEY (user_id, area)
);
CREATE TABLE memory_versions (id INTEGER PRIMARY KEY, user_id VARCHAR(36) REFERENCES kit_users(id), text TEXT);
"""
IDS = {ADMIN: "a0000000-0000-4000-8000-000000000001", PERSON: "a0000000-0000-4000-8000-000000000002", JANA: "j1"}


@pytest.fixture
def app_db(tmp_path, monkeypatch):
    """The app's database and its programs run here; returns the open database."""
    kit = tmp_path / "kit"
    for name, text in KIT.items():
        (kit / name).parent.mkdir(parents=True, exist_ok=True)
        (kit / name).write_text(textwrap.dedent(text))
    path = tmp_path / "app.db"
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO kit_users VALUES (?, ?)", [(i, u) for u, i in IDS.items()])
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(kit), "KIT_DB": f"sqlite:///{path}"}

    def run_in_container(container, program, payload, timeout):
        assert container == CONTAINER
        done = subprocess.run(
            [sys.executable, "-c", program], input=json.dumps(payload), capture_output=True, text=True, env=env
        )
        if done.returncode != 0:
            raise accounts.AccountsUnavailable(done.stderr.strip().splitlines()[-1])
        return done.stdout.strip().splitlines()[-1]

    monkeypatch.setattr(personal_state, "_run", REAL_RUN)
    monkeypatch.setattr(accounts, "run_in_container", run_in_container)
    yield db
    db.close()


def _rows(db, table: str) -> list[tuple]:
    return sorted(db.execute(f"SELECT * FROM {table}").fetchall(), key=repr)


PLANE = ("https://plane.neexistuje.invalid", b"\x00encrypted\xff", '{"workspace": "skusac", "project": "SKUS"}')


def test_what_a_card_changed_in_its_accounts_goes_back_and_nothing_else_does(app_db) -> None:
    db = app_db
    db.execute("INSERT INTO plane_settings VALUES (?, 'https://plane.icc.sk', NULL, NULL, NULL)", (IDS[JANA],))
    db.executemany(
        "INSERT INTO area_instructions VALUES (?, ?, ?)",
        [(IDS[ADMIN], "translate", "Prekladaj presne."), (IDS[ADMIN], "code", "Píš krátko."), (IDS[JANA], "code", "J")],
    )
    db.execute("INSERT INTO memory_versions (user_id, text) VALUES (?, 'prvá')", (IDS[ADMIN],))
    before = personal_state.read(CONTAINER, TRIED)
    kept = {t: _rows(db, t) for t in ("plane_settings", "area_instructions")}

    # The card: a made-up Plane address in „Moje nastavenia“, one instruction changed, another one deleted — and
    # what is no personal data of Tester's accounts: Jana's own setting, a version of the memory.
    db.execute("INSERT INTO plane_settings VALUES (?, ?, ?, ?, '2026-12-30 12:07:00.000000')", (IDS[ADMIN], *PLANE))
    db.execute("UPDATE area_instructions SET text = 'Iné.' WHERE user_id = ? AND area = 'translate'", (IDS[ADMIN],))
    db.execute("DELETE FROM area_instructions WHERE user_id = ? AND area = 'code'", (IDS[ADMIN],))
    db.execute("UPDATE plane_settings SET base_url = 'https://plane.jana.sk' WHERE user_id = ?", (IDS[JANA],))
    db.execute("INSERT INTO memory_versions (user_id, text) VALUES (?, 'druhá')", (IDS[ADMIN],))

    said = personal_state.put_back(CONTAINER, before, TRIED)

    assert said == personal_state.PUT_BACK_SAID.format(tables="area_instructions, plane_settings")
    assert _rows(db, "area_instructions") == kept["area_instructions"]
    assert _rows(db, "plane_settings") == [(IDS[JANA], "https://plane.jana.sk", None, None, None)]
    assert sorted(r[2] for r in _rows(db, "memory_versions")) == ["druhá", "prvá"], "no personal data by the rule"


def test_a_row_goes_back_exactly_with_its_bytes_json_and_time(app_db) -> None:
    db = app_db
    db.execute("INSERT INTO plane_settings VALUES (?, ?, ?, ?, '2026-12-30 12:07:00.000000')", (IDS[PERSON], *PLANE))
    was = _rows(db, "plane_settings")
    before = personal_state.read(CONTAINER, TRIED)
    db.execute(
        "UPDATE plane_settings SET base_url = 'x', api_key = X'01', params = '{\"a\": [1]}', updated_at = "
        "'2026-12-31 03:00:00.000000' WHERE user_id = ?",
        (IDS[PERSON],),
    )

    said = personal_state.put_back(CONTAINER, before, TRIED)

    assert said == personal_state.PUT_BACK_SAID.format(tables="plane_settings")
    assert _rows(db, "plane_settings") == was


def test_a_card_that_changed_nothing_says_nothing(app_db) -> None:
    app_db.execute("INSERT INTO area_instructions VALUES (?, 'code', 'Píš krátko.')", (IDS[ADMIN],))
    before = personal_state.read(CONTAINER, TRIED)

    assert personal_state.put_back(CONTAINER, before, TRIED) == ""
    assert personal_state.held(CONTAINER, before, TRIED) == []


def test_a_card_put_off_names_the_tables_it_holds_never_their_values(app_db) -> None:
    before = personal_state.read(CONTAINER, TRIED)
    app_db.execute("INSERT INTO plane_settings VALUES (?, ?, ?, ?, NULL)", (IDS[ADMIN], *PLANE))

    assert personal_state.held(CONTAINER, before, TRIED) == ["osobné údaje kont Testera (tabuľky plane_settings)"]


def test_a_table_with_too_many_rows_is_said_and_left_the_others_still_go_back(app_db, monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_personal_rows_most", 1)
    db = app_db
    db.executemany("INSERT INTO area_instructions VALUES (?, ?, 'x')", [(IDS[ADMIN], "a"), (IDS[ADMIN], "b")])
    before = personal_state.read(CONTAINER, TRIED)
    db.execute("DELETE FROM area_instructions WHERE area = 'a'")
    db.execute("INSERT INTO plane_settings VALUES (?, ?, ?, ?, NULL)", (IDS[ADMIN], *PLANE))

    said = personal_state.put_back(CONTAINER, before, TRIED)

    assert said == " ".join(
        [
            personal_state.TOO_MANY.format(tables="area_instructions", most=1),
            personal_state.PUT_BACK_SAID.format(tables="plane_settings"),
        ]
    )
    assert _rows(db, "plane_settings") == [] and len(_rows(db, "area_instructions")) == 1


@pytest.mark.parametrize(
    ("failure", "why"),
    [
        (accounts.AccountsUnavailable("program v kontajneri c skončil chybou: ImportError"), "skončil chybou"),
        (subprocess.TimeoutExpired("docker", 60), "neodpovedal do 60 s"),
    ],
)
def test_data_that_cannot_be_read_are_said_and_the_card_goes_on(monkeypatch, failure, why) -> None:
    def run_in_container(container, program, payload, timeout):
        raise failure

    monkeypatch.setattr(personal_state, "_run", REAL_RUN)
    monkeypatch.setattr(accounts, "run_in_container", run_in_container)

    before, said = personal_state.read_before(CONTAINER, TRIED)

    assert before is None and said.startswith("Osobné údaje kont Testera v aplikácii sa pred kartou nedali prečítať (")
    assert why in said
    assert personal_state.put_back(CONTAINER, before, TRIED) == ""
    assert personal_state.held(CONTAINER, before, TRIED) == []


def test_a_put_back_the_app_refuses_is_said(app_db, monkeypatch) -> None:
    before = personal_state.read(CONTAINER, TRIED)
    app_db.execute("INSERT INTO plane_settings VALUES (?, ?, ?, ?, NULL)", (IDS[ADMIN], *PLANE))

    def refusing(container, program, payload):
        if program == personal_state.PUT_BACK:
            return {"ok": True, "done": [], "failed": ["plane_settings"]}
        return REAL_RUN(container, program, payload)

    monkeypatch.setattr(personal_state, "_run", refusing)

    assert personal_state.put_back(CONTAINER, before, TRIED) == personal_state.NOT_PUT_BACK.format(
        tables="plane_settings"
    )


# --- in a run --------------------------------------------------------------------------------------------------------


def test_a_run_holds_the_personal_data_of_a_card_put_off_and_puts_them_back_when_it_ends(
    later,  # noqa: F811
    monkeypatch,
) -> None:
    """DETAIL leaves a Plane address and is put off: ISDOC is told so (DEV-1288), DETAIL's end puts it back."""
    seen = later.seen.later
    before = {"plane_settings": personal_state.Table(("user_id",), ())}
    changed = {"plane_settings": personal_state.Table(("user_id",), ({"user_id": "a", "base_url": "x"},))}
    reads = [before, changed, changed, changed, changed]  # DETAIL before, held · ISDOC before, after · DETAIL after
    put: list[dict] = []

    def read(container, run_accounts):
        assert run_accounts == _run_accounts(later)
        return reads.pop(0)

    def run(container, program, payload):
        assert program == personal_state.PUT_BACK
        put.append(payload)
        return {"ok": True, "done": list(payload["tables"]), "failed": []}

    monkeypatch.setattr(personal_state, "read", read)
    monkeypatch.setattr(personal_state, "_run", run)
    run_row = _start(later)

    _drive(run_row.id)

    assert reads == []
    other = seen.prompts[1]
    assert f"## Karta: {ISDOC}" in other
    held = "Server pošty (SMTP), osobné údaje kont Testera (tabuľky plane_settings)"
    assert runner.HELD_CARD.format(card=DETAIL, at="00:05", held=held) in other
    wanted = {"plane_settings": {"pk": ["user_id"], "rows": []}}
    assert put == [{"usernames": _run_accounts(later).usernames, "tables": wanted}]
    found = _results(later.db, run_row.id)
    assert found[DETAIL].said.endswith(personal_state.PUT_BACK_SAID.format(tables="plane_settings"))
    assert personal_state.PUT_BACK_SAID.format(tables="plane_settings") not in found[ISDOC].said
