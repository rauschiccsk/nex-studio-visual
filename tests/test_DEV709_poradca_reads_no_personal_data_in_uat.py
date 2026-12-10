"""DEV-709 — Poradca's account in a UAT database gets no column of personal or confidential data.

10.12.2026 the Director, after a training on AI agents: „Celé školenie bolo o tom, aby zabezpečiť to, že pri použití
externých AI agentov neboli odoslané chránené údaje. … jedná sa aj o údaje chránené s GDPR.“ — on the batch: „Súhlasím“.
What Poradca reads goes to Claude; the database itself refuses the columns, not a filter after it.
"""

from __future__ import annotations

import re

import pytest

from backend.services.poradca import uat_db
from backend.services.poradca.context import UatInstallation
from backend.services.poradca.mcp_server import ToolError

PERSONAL = (
    "email",
    "supplier_email",
    "phone",
    "mobile",
    "iban",
    "first_name",
    "last_name",
    "name",
    "customer_name",
    "street",
    "city",
    "zip_code",
    "psc",
    "birth_date",
    "ico",
    "supplier_ico",
    "dic",
    "ic_dph",
    "contact_person",
    "address",
)
PLAIN = ("amount_total", "status", "created_at", "icon", "indicator", "invoice_number", "quantity", "unit_price")


@pytest.mark.parametrize("column", PERSONAL)
def test_a_column_of_personal_or_confidential_data_is_named_by_the_rule(column):
    assert re.search(uat_db.PERSONAL_COLUMN_PATTERN, column, re.I)


@pytest.mark.parametrize("column", PLAIN)
def test_a_plain_column_stays_readable(column):
    assert not re.search(uat_db.PERSONAL_COLUMN_PATTERN, column, re.I)
    assert not re.search(uat_db.SECRET_COLUMN_PATTERN, column, re.I)


def test_the_database_itself_refuses_the_personal_columns(db_session):
    """The account script run on a real PostgreSQL: the grant covers the plain columns only."""
    raw = db_session.connection().connection.dbapi_connection
    raw.execute_simple(
        "CREATE TABLE dev709_suppliers (id int, amount_total numeric, status text, supplier_name text, "
        "supplier_email text, supplier_iban text, supplier_ico text, password_hash text)"
    )
    database = raw.run("SELECT current_database()")[0][0]

    raw.execute_simple(uat_db.role_setup_sql(database))

    granted = {
        column: raw.run(f"SELECT has_column_privilege('{uat_db.ROLE}', 'dev709_suppliers', '{column}', 'SELECT')")[0][0]
        for column in (
            "id",
            "amount_total",
            "status",
            "supplier_name",
            "supplier_email",
            "supplier_iban",
            "supplier_ico",
            "password_hash",
        )
    }
    assert granted == {
        "id": True,
        "amount_total": True,
        "status": True,
        "supplier_name": False,
        "supplier_email": False,
        "supplier_iban": False,
        "supplier_ico": False,
        "password_hash": False,
    }


class _Docker:
    """The UAT database's container: answers the account script and the query, and counts the script runs."""

    def __init__(self, query_answer: tuple[int, str] = (0, "id\n1\n")):
        self.scripts = 0
        self.queries = 0
        self.query_answer = query_answer

    async def __call__(self, *argv, stdin=None, timeout=60):
        if argv[0] == "ps":
            return 0, "uat-x-db\n"
        if argv[:3] == ("exec", "uat-x-db", "printenv"):
            return 0, {"POSTGRES_DB": "app\n", "POSTGRES_USER": "app\n"}[argv[3]]
        if "psql" in argv and stdin is not None:
            self.scripts += 1
            return 0, ""
        self.queries += 1
        return self.query_answer


@pytest.fixture
def docker(monkeypatch):
    fake = _Docker()
    monkeypatch.setattr(uat_db, "_docker", fake)
    monkeypatch.setattr(uat_db, "_db_service", lambda inst: "db")
    monkeypatch.setattr(uat_db, "_reconciled", set())
    return fake


async def test_the_account_follows_a_changed_rule_before_the_next_query_once(docker, tmp_path, monkeypatch):
    installation = UatInstallation("mager", "mager", tmp_path)

    await uat_db.run_query(installation, "select id from invoices", rows=5, timeout_s=5)
    await uat_db.run_query(installation, "select id from invoices", rows=5, timeout_s=5)
    assert (docker.scripts, docker.queries) == (1, 2)

    monkeypatch.setattr(uat_db, "RULE", "a-new-rule")
    await uat_db.run_query(installation, "select id from invoices", rows=5, timeout_s=5)
    assert docker.scripts == 2


async def test_an_account_that_cannot_follow_the_rule_reads_nothing(docker, tmp_path, monkeypatch):
    async def broken(*argv, stdin=None, timeout=60):
        if argv[0] == "ps":
            return 0, "uat-x-db\n"
        if argv[:3] == ("exec", "uat-x-db", "printenv"):
            return 0, "app\n"
        if stdin is not None:
            return 1, "ERROR: something"
        docker.queries += 1
        return 0, "id\n1\n"

    monkeypatch.setattr(uat_db, "_docker", broken)

    with pytest.raises(ToolError, match="sa nepodarilo pripraviť"):
        await uat_db.run_query(UatInstallation("mager", "mager", tmp_path), "select 1", rows=5, timeout_s=5)
    assert docker.queries == 0


async def test_a_refused_column_is_said_to_be_protected_not_missing(monkeypatch, tmp_path):
    fake = _Docker(query_answer=(1, "ERROR:  permission denied for table suppliers"))
    monkeypatch.setattr(uat_db, "_docker", fake)
    monkeypatch.setattr(uat_db, "_db_service", lambda inst: "db")
    monkeypatch.setattr(uat_db, "_reconciled", set())

    said = await uat_db.run_query(
        UatInstallation("mager", "mager", tmp_path), "select supplier_email from suppliers", rows=5, timeout_s=5
    )

    assert said == uat_db.PROTECTED
