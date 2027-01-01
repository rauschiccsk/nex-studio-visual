"""DEV-1331 — migration 201 gives every version not in PROD its journey of Sprievodca, and a version one journey at
most. Run on a throwaway PostgreSQL database: up to 200, versions and journeys of every kind, then 201.

Only a version not in PROD gets a journey (the Director approved only those) — not one deployed to PROD, nor an older
one a newer version replaced there; a failed deploy is no deploy. The project's first version gets the journey of a new
project, a later one of a change, both the project owner's. A version that has a journey keeps it; of two journeys of
one version the open one, then the one with the talk, stays; a version's journey cancelled by hand is open again unless
the version is in PROD."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.test_alembic_migrations import (
    REPO_ROOT,
    _create_clean_database,
    _drop_database_if_exists,
    _get_test_database_url,
)


class _Seed:
    def __init__(self, conn) -> None:
        self.conn = conn
        self.owner = self._id()
        self.other = self._id()
        for user in (self.owner, self.other):
            conn.execute(
                text(
                    "INSERT INTO users (id, username, email, password_hash, role, created_at, updated_at) "
                    "VALUES (:id, :name, :email, 'x', 'ri', now(), now())"
                ),
                {"id": user, "name": f"u{user[:8]}", "email": f"{user[:8]}@example.com"},
            )

    @staticmethod
    def _id() -> str:
        return str(uuid.uuid4())

    def project(self, slug: str) -> str:
        project = self._id()
        self.conn.execute(
            text(
                "INSERT INTO projects (id, name, slug, type, auth_mode, description, created_by, created_at, "
                "updated_at) VALUES (:id, :slug, :slug, 'standard', 'password', 'd', :owner, now(), now())"
            ),
            {"id": project, "slug": slug, "owner": self.owner},
        )
        customer = self._id()
        self.conn.execute(
            text("INSERT INTO customers (id, project_id, name, slug) VALUES (:id, :project, 'MÁGERSTAV', 'magerstav')"),
            {"id": customer, "project": project},
        )
        self.customer = customer
        return project

    def version(self, project: str, number: str, minutes_ago: int) -> str:
        version = self._id()
        self.conn.execute(
            text(
                "INSERT INTO versions (id, project_id, version_number, created_at, updated_at) "
                "VALUES (:id, :project, :number, now() - make_interval(mins => :ago), now())"
            ),
            {"id": version, "project": project, "number": number, "ago": minutes_ago},
        )
        return version

    def deploy(self, project: str, number: str, environment: str, status: str = "ok") -> None:
        customer = self.conn.execute(
            text("SELECT id FROM customers WHERE project_id = :project"), {"project": project}
        ).scalar_one()
        self.conn.execute(
            text(
                "INSERT INTO deploy_events (id, customer_id, project_id, version_number, environment, event_type, "
                "status) VALUES (:id, :customer, :project, :number, :environment, 'deploy', :status)"
            ),
            {
                "id": self._id(),
                "customer": customer,
                "project": project,
                "number": number,
                "environment": environment,
                "status": status,
            },
        )

    def journey(self, version: str, *, cancelled: bool = False, idea: bool = False, minutes_ago: int = 0) -> str:
        journey = self._id()
        idea_id = None
        if idea:
            idea_id = self._id()
            self.conn.execute(
                text("INSERT INTO ideas (id, author_id, created_at, updated_at) VALUES (:id, :user, now(), now())"),
                {"id": idea_id, "user": self.other},
            )
        self.conn.execute(
            text(
                "INSERT INTO journeys (id, user_id, kind, idea_id, version_id, cancelled_at, created_at) VALUES "
                "(:id, :user, 'change_app', :idea, :version, CASE WHEN :cancelled THEN now() END, "
                "now() - make_interval(mins => :ago))"
            ),
            {
                "id": journey,
                "user": self.other,
                "idea": idea_id,
                "version": version,
                "cancelled": cancelled,
                "ago": minutes_ago,
            },
        )
        return journey


def _seed(conn) -> dict[str, str]:
    s = _Seed(conn)
    got: dict[str, str] = {"owner": s.owner, "other": s.other}
    inbox = s.project("nex-inbox")
    got["inbox 2.5.3 in prod"] = s.version(inbox, "2.5.3", 50)
    got["inbox 2.5.2 replaced in prod"] = s.version(inbox, "2.5.2", 60)
    got["inbox 2.6.0 planned"] = s.version(inbox, "2.6.0", 10)
    got["inbox 2.5.10 failed in prod"] = s.version(inbox, "2.5.10", 20)
    s.deploy(inbox, "2.5.2", "uat")
    s.deploy(inbox, "2.5.3", "prod")
    s.deploy(inbox, "2.5.10", "prod", status="failed")
    got["journey of 2.5.3 cancelled in prod"] = s.journey(got["inbox 2.5.3 in prod"], cancelled=True)
    got["journey of 2.6.0 open"] = s.journey(got["inbox 2.6.0 planned"])
    dualbook = s.project("nex-dualbook")
    got["dualbook 0.1.0 alone"] = s.version(dualbook, "0.1.0", 5)
    finance = s.project("nex-finance")
    got["finance 1.0.0 two journeys"] = s.version(finance, "1.0.0", 30)
    got["finance 1.1.0 cancelled by hand"] = s.version(finance, "1.1.0", 20)
    got["finance 1.2.0 talk and no talk"] = s.version(finance, "1.2.0", 10)
    got["dup cancelled older"] = s.journey(got["finance 1.0.0 two journeys"], cancelled=True, minutes_ago=9)
    got["dup open newer"] = s.journey(got["finance 1.0.0 two journeys"], minutes_ago=1)
    got["cancelled by hand"] = s.journey(got["finance 1.1.0 cancelled by hand"], cancelled=True)
    got["no talk older"] = s.journey(got["finance 1.2.0 talk and no talk"], minutes_ago=9)
    got["with talk newer"] = s.journey(got["finance 1.2.0 talk and no talk"], idea=True, minutes_ago=1)
    return got


def test_every_version_not_in_prod_gets_one_journey(monkeypatch) -> None:
    from alembic import command
    from alembic.config import Config

    from backend.config import settings as settings_module

    base, name = _get_test_database_url().rsplit("/", 1)
    admin_url, db_name = base + "/postgres", name.split("?")[0] + "_m201"
    db_url = f"{base}/{db_name}"
    _create_clean_database(admin_url, db_name)
    monkeypatch.setattr(settings_module.settings, "database_url", db_url)
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    engine = None
    try:
        command.upgrade(config, "200")
        engine = create_engine(db_url)
        with engine.begin() as conn:
            seeded = _seed(conn)
        engine.dispose()
        engine = None

        command.upgrade(config, "201")

        engine = create_engine(db_url)
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT id::text, version_id::text, user_id::text, kind, cancelled_at IS NOT NULL FROM journeys")
            ).all()
        by_version: dict[str, list[tuple]] = {}
        for journey, version, user, kind, cancelled in rows:
            by_version.setdefault(version, []).append((journey, user, kind, cancelled))
        owner, other = seeded["owner"], seeded["other"]

        def made(case: str) -> list[tuple]:
            return [(user, kind, cancelled) for _j, user, kind, cancelled in by_version.get(seeded[case], [])]

        def kept(case: str) -> list[tuple]:
            return [(j, cancelled) for j, _user, _kind, cancelled in by_version.get(seeded[case], [])]

        assert made("inbox 2.6.0 planned") == [(other, "change_app", False)], "a journey it had stays, alone"
        assert made("inbox 2.5.10 failed in prod") == [(owner, "change_app", False)]
        assert made("dualbook 0.1.0 alone") == [(owner, "new_app", False)]
        assert made("inbox 2.5.2 replaced in prod") == [], "a newer version is in PROD — it never gets there"
        assert kept("inbox 2.5.3 in prod") == [(seeded["journey of 2.5.3 cancelled in prod"], True)]
        assert kept("finance 1.0.0 two journeys") == [(seeded["dup open newer"], False)]
        assert kept("finance 1.1.0 cancelled by hand") == [(seeded["cancelled by hand"], False)]
        assert kept("finance 1.2.0 talk and no talk") == [(seeded["with talk newer"], False)]
        let_go = {j: cancelled for j, _v, _u, _k, cancelled in rows if _v is None}
        assert let_go == {seeded["dup cancelled older"]: True, seeded["no talk older"]: True}
        assert len(rows) == 9

        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO journeys (id, user_id, kind, version_id) "
                    "VALUES (gen_random_uuid(), :user, 'change_app', :version)"
                ),
                {"user": owner, "version": seeded["dualbook 0.1.0 alone"]},
            )
        engine.dispose()
        engine = None

        command.downgrade(config, "197")
    finally:
        if engine is not None:
            engine.dispose()
        _drop_database_if_exists(admin_url, db_name)
