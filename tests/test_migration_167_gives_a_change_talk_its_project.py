"""DEV-580 — migration 167 gives an open talk with Projektant the project of the Sprievodca journey „Úprava existujúceho
projektu“ it belongs to: the Manažér chose that project when he started the journey. Run on a throwaway PostgreSQL
database: up to 166, talks on journeys of every kind, then 167.

Only the open talk of a change journey gets its project — not one of a new application, of a cancelled journey, an
ended talk (it stays where it ended) nor a thrown-away one."""

from __future__ import annotations

import uuid

from sqlalchemy import create_engine, text

from tests.test_alembic_migrations import (
    REPO_ROOT,
    _create_clean_database,
    _drop_database_if_exists,
    _get_test_database_url,
)


def _seed(conn) -> dict[str, str]:
    user, project = str(uuid.uuid4()), str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO users (id, username, email, password_hash, role, created_at, updated_at) "
            "VALUES (:id, 'manazer', 'm@example.com', 'x', 'ri', now(), now())"
        ),
        {"id": user},
    )
    conn.execute(
        text(
            "INSERT INTO projects (id, name, slug, type, auth_mode, description, created_by, created_at, updated_at) "
            "VALUES (:id, 'NEX Inbox', 'nex-inbox', 'standard', 'password', 'd', :user, now(), now())"
        ),
        {"id": project, "user": user},
    )
    ideas: dict[str, str] = {}
    cases = {
        # name: (journey kind, journey cancelled, idea outcome, idea thrown away)
        "change": ("change_app", False, None, False),
        "new_app": ("new_app", False, None, False),
        "cancelled": ("change_app", True, None, False),
        "ended": ("change_app", False, "added", False),
        "thrown_away": ("change_app", False, None, True),
    }
    for name, (kind, cancelled, outcome, thrown) in cases.items():
        idea = str(uuid.uuid4())
        conn.execute(
            text(
                "INSERT INTO ideas (id, author_id, outcome, deleted_at, created_at, updated_at) "
                "VALUES (:id, :user, :outcome, CASE WHEN :thrown THEN now() END, now(), now())"
            ),
            {"id": idea, "user": user, "outcome": outcome, "thrown": thrown},
        )
        conn.execute(
            text(
                "INSERT INTO journeys (id, user_id, kind, idea_id, project_id, cancelled_at) "
                "VALUES (:id, :user, :kind, :idea, :project, CASE WHEN :cancelled THEN now() END)"
            ),
            {
                "id": str(uuid.uuid4()),
                "user": user,
                "kind": kind,
                "idea": idea,
                # A journey of a new application knows its project too, once founded — it hands over nothing.
                "project": project,
                "cancelled": cancelled,
            },
        )
        ideas[name] = idea
    ideas["project"] = project
    return ideas


def test_only_the_open_talk_of_a_change_journey_gets_its_project(monkeypatch) -> None:
    from alembic import command
    from alembic.config import Config

    from backend.config import settings as settings_module

    base, name = _get_test_database_url().rsplit("/", 1)
    admin_url, db_name = base + "/postgres", name.split("?")[0] + "_m167"
    db_url = f"{base}/{db_name}"
    _create_clean_database(admin_url, db_name)
    monkeypatch.setattr(settings_module.settings, "database_url", db_url)
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    engine = None
    try:
        command.upgrade(config, "166")
        engine = create_engine(db_url)
        with engine.begin() as conn:
            seeded = _seed(conn)
        engine.dispose()
        engine = None

        command.upgrade(config, "167")

        engine = create_engine(db_url)
        with engine.connect() as conn:
            got = dict(conn.execute(text("SELECT id::text, project_id::text FROM ideas")).all())
        assert {case: got[seeded[case]] for case in ("change", "new_app", "cancelled", "ended", "thrown_away")} == {
            "change": seeded["project"],
            "new_app": None,
            "cancelled": None,
            "ended": None,
            "thrown_away": None,
        }
    finally:
        if engine is not None:
            engine.dispose()
        _drop_database_if_exists(admin_url, db_name)
