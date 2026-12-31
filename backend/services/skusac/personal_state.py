"""What a card changed in the personal data of Tester UAT's own accounts in the app is put back after it (DEV-1289).

30.12.2026, Chat Desk 0.2.0 at Tibor: „Moje nastavenia“ of Tester's administrator kept a made-up Plane address left by
an earlier run, and three cards about Plane failed on it. After a card the backend put back only the app's settings
(:mod:`app_settings`, the template's ``kit.settings``). A person's own settings each app keeps in its own tables —
Chat Desk ``plane_settings`` and ``area_instructions``, the template ``kit_user_layouts`` — and Tester's accounts stay
the same for a project from run to run (DEV-1126), so what a card left there, every later card met.

The personal data are found by a rule, not a list: every table whose primary key holds a foreign key to the template's
account (``kit_users.id``) — a row per person, and per what it is about. The rows of Tester's two accounts are read
before a card and after it, and what changed goes back by a short program in the app's container, as the settings do:
a changed row is written back, an added one deleted, a deleted one put back. Values travel only between the backend and
the app's container, never into a result or a log — the result names the tables.
"""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from typing import Any, Optional

from backend.config.settings import settings
from backend.services.skusac import accounts

logger = logging.getLogger(__name__)

#: How long a program in the app may take — reading the schema and the rows of two accounts.
_PROGRAM_SECONDS = 60

#: Both programs: a value of a row as JSON and back, its type kept — a dict (a JSON column) is always wrapped, so a
#: wrapped value is never mistaken for one.
_CODEC = r"""
import base64, datetime, decimal, json, sys, uuid
from sqlalchemy import MetaData, delete, insert, select, update
from app.kit import kit
from nex_app_kit import User

TAGS = {
    "$uuid": uuid.UUID,
    "$datetime": datetime.datetime.fromisoformat,
    "$date": datetime.date.fromisoformat,
    "$time": datetime.time.fromisoformat,
    "$decimal": decimal.Decimal,
    "$bytes": base64.b64decode,
}

def encode(value):
    if isinstance(value, uuid.UUID):
        return {"$uuid": str(value)}
    if isinstance(value, datetime.datetime):
        return {"$datetime": value.isoformat()}
    if isinstance(value, datetime.date):
        return {"$date": value.isoformat()}
    if isinstance(value, datetime.time):
        return {"$time": value.isoformat()}
    if isinstance(value, decimal.Decimal):
        return {"$decimal": str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$bytes": base64.b64encode(bytes(value)).decode()}
    if isinstance(value, dict):
        return {"$json": value}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    return value

def decode(value):
    if isinstance(value, dict):
        (tag, raw), = value.items()
        return raw if tag == "$json" else TAGS[tag](raw)
    if isinstance(value, list):
        return [decode(v) for v in value]
    return value

def personal(meta):
    # Every table whose primary key holds a foreign key to the template's account — and that column.
    found = {}
    for table in meta.sorted_tables:
        for column in table.primary_key.columns:
            account = User.__table__.name
            if any(fk.column.table.name == account and fk.column.name == "id" for fk in column.foreign_keys):
                found[table.name] = (table, column)
                break
    return found

def key(row, pk):
    return json.dumps([encode(row[c]) for c in pk])
"""

#: Runs inside the app's backend: the personal rows of Tester's accounts, by table; a table with more of them than
#: ``most`` is said, not read.
READ = (
    _CODEC
    + r"""
wanted = json.load(sys.stdin)
with kit._session_factory() as db:
    ids = list(db.scalars(select(User.id).where(User.username.in_(wanted["usernames"]))))
    meta = MetaData()
    meta.reflect(bind=db.get_bind())
    tables = {}
    for name, (table, column) in personal(meta).items():
        rows = db.execute(select(table).where(column.in_(ids)).limit(wanted["most"] + 1)).mappings().all()
        over = len(rows) > wanted["most"]
        tables[name] = {
            "pk": [c.name for c in table.primary_key.columns],
            "over": over,
            "rows": [] if over else [{k: encode(v) for k, v in row.items()} for row in rows],
        }
print(json.dumps({"ok": True, "tables": tables}))
"""
)

#: Runs inside the app's backend: each table's personal rows of Tester's accounts made what they were — every table in
#: its own transaction.
PUT_BACK = (
    _CODEC
    + r"""
wanted = json.load(sys.stdin)
done, failed = [], []
with kit._session_factory() as db:
    ids = list(db.scalars(select(User.id).where(User.username.in_(wanted["usernames"]))))
    meta = MetaData()
    meta.reflect(bind=db.get_bind(), only=list(wanted["tables"]))
    found = personal(meta)
    for name, before in wanted["tables"].items():
        try:
            table, column = found[name]
            pk = before["pk"]
            was = {key({k: decode(v) for k, v in row.items()}, pk): row for row in before["rows"]}
            now = {key(row, pk): row for row in db.execute(select(table).where(column.in_(ids))).mappings().all()}
            for k, row in now.items():
                if k not in was:
                    db.execute(delete(table).where(*(table.c[c] == row[c] for c in pk)))
            for k, row in was.items():
                values = {c: decode(v) for c, v in row.items()}
                if k not in now:
                    db.execute(insert(table).values(**values))
                elif {c: encode(v) for c, v in now[k].items()} != row:
                    db.execute(update(table).where(*(table.c[c] == values[c] for c in pk)).values(**values))
            db.commit()
            done.append(name)
        except Exception:
            db.rollback()
            failed.append(name)
print(json.dumps({"ok": True, "done": done, "failed": failed}))
"""
)

PUT_BACK_SAID = "Po karte Tester vrátil, čo karta zmenila v osobných údajoch jeho kont v aplikácii (tabuľky {tables})."
NOT_PUT_BACK = (
    "Osobné údaje kont Testera v tabuľkách {tables} Tester po karte vrátiť nevedel — ostali, ako ich karta nechala."
)
UNREAD = (
    "Osobné údaje kont Testera v aplikácii sa {when} nedali prečítať ({why}) — či ich karta zmenila, Tester nevie "
    "a nevrátil ich."
)
BEFORE, AFTER = "pred kartou", "po karte"
TOO_MANY = (
    "Osobné údaje kont Testera v tabuľkách {tables} Tester nesledoval — majú viac než {most} riadkov; čo v nich karta "
    "zmenila, ostalo."
)
#: How a put-off card's personal data it left changed are named among what it holds (DEV-1288).
HELD = "osobné údaje kont Testera (tabuľky {tables})"


@dataclass(frozen=True)
class Table:
    """The personal rows of Tester's accounts in one table — each as the program encodes it."""

    pk: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]
    over: bool = False

    def same_rows(self, other: "Table") -> bool:
        return sorted(json.dumps(r, sort_keys=True) for r in self.rows) == sorted(
            json.dumps(r, sort_keys=True) for r in other.rows
        )


class StateUnread(RuntimeError):
    """The personal data could not be read — said, never a card's failure."""


def _run(container: str, program: str, payload: dict[str, Any]) -> dict[str, Any]:
    """One program in the app's container and its answer. A seam for the tests."""
    try:
        line = accounts.run_in_container(container, program, payload, _PROGRAM_SECONDS)
    except accounts.AccountsUnavailable as exc:
        raise StateUnread(str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        raise StateUnread(f"program v kontajneri {container} neodpovedal do {_PROGRAM_SECONDS} s") from exc
    except OSError as exc:
        raise StateUnread(f"docker CLI nie je k dispozícii ({exc})") from exc
    try:
        answer = json.loads(line)
    except ValueError as exc:
        raise StateUnread(f"program v kontajneri {container} odpovedal nezrozumiteľne") from exc
    if not isinstance(answer, dict) or not answer.get("ok"):
        raise StateUnread(f"program v kontajneri {container} neodpovedal")
    return answer


def read(container: str, run_accounts: accounts.Accounts) -> dict[str, Table]:
    """The personal rows of the run's accounts now, by table. Raises :class:`StateUnread` when the app cannot say."""
    payload = {"usernames": run_accounts.usernames, "most": settings.skusac_personal_rows_most}
    tables = _run(container, READ, payload).get("tables")
    if not isinstance(tables, dict):
        raise StateUnread(f"program v kontajneri {container} osobné údaje nevrátil")
    return {
        str(name): Table(tuple(t["pk"]), tuple(t["rows"]), bool(t.get("over")))
        for name, t in tables.items()
        if isinstance(t, dict) and "pk" in t and "rows" in t
    }


def changed(before: dict[str, Table], after: dict[str, Table]) -> dict[str, Table]:
    """The tables to put back — changed since *before* — ``{name: the rows before}``. A table not read is never one."""
    return {
        name: was
        for name, was in before.items()
        if not was.over and name in after and not after[name].over and not was.same_rows(after[name])
    }


def held(container: Optional[str], before: Optional[dict[str, Table]], run_accounts: accounts.Accounts) -> list[str]:
    """DEV-1288 — how a card put off names the personal data it left changed (never their values); ``[]`` when none
    changed or the app cannot say."""
    if container is None or before is None:
        return []
    try:
        tables = changed(before, read(container, run_accounts))
    except StateUnread:
        return []
    return [HELD.format(tables=", ".join(sorted(tables)))] if tables else []


def read_before(container: Optional[str], run_accounts: accounts.Accounts) -> tuple[Optional[dict[str, Table]], str]:
    """Before a card: the personal rows, and what to say when they could not be read (``""`` otherwise)."""
    if container is None:
        return None, ""
    try:
        return read(container, run_accounts), ""
    except StateUnread as exc:
        return None, UNREAD.format(when=BEFORE, why=exc)


def put_back(container: Optional[str], before: Optional[dict[str, Table]], run_accounts: accounts.Accounts) -> str:
    """Put back what a card changed in the personal data of the run's accounts — the sentence for the card's result;
    ``""`` when nothing changed. Never raises: what cannot be done is said."""
    if container is None or before is None:
        return ""
    said = []
    over = sorted(name for name, t in before.items() if t.over)
    if over:
        said.append(TOO_MANY.format(tables=", ".join(over), most=settings.skusac_personal_rows_most))
    try:
        to_put = changed(before, read(container, run_accounts))
    except StateUnread as exc:
        return " ".join([*said, UNREAD.format(when=AFTER, why=exc)])
    if not to_put:
        return " ".join(said)
    payload = {
        "usernames": run_accounts.usernames,
        "tables": {name: {"pk": list(t.pk), "rows": list(t.rows)} for name, t in to_put.items()},
    }
    try:
        done = {str(name) for name in _run(container, PUT_BACK, payload).get("done") or ()}
    except StateUnread:
        logger.warning("skusac: the personal data in %s could not be put back in %s", sorted(to_put), container)
        done = set()
    tables_done = sorted(name for name in to_put if name in done)
    tables_left = sorted(name for name in to_put if name not in done)
    if tables_done:
        said.append(PUT_BACK_SAID.format(tables=", ".join(tables_done)))
    if tables_left:
        said.append(NOT_PUT_BACK.format(tables=", ".join(tables_left)))
    return " ".join(said)
