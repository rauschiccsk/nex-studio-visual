"""DEV-1347 — a PROD deploy whose Plane work is finished keeps nothing of it: ``plane_left`` is empty, not JSON null.

01.01.2027, after NEX Studio Visual 6.16.2 finished in Plane what six PROD deploys had left: each of them kept the JSON
value ``null`` in ``plane_left``, while the deploys that never left anything have it empty — so „plane_left IS NOT NULL“
counted six finished deploys as ones with work left. The DEV-1344 tests read the column only through Python, where both
are ``None``. Director: „Súhlasím, oprav DEV-1346 a DEV-1347“.
"""

from __future__ import annotations

import importlib

import pytest
from sqlalchemy import text

from backend.services import prod_plane
from backend.tests.test_a_prod_deploy_closes_the_tickets_of_the_versions_it_contains import (  # noqa: F401 — fixtures
    _the_3_december_project,
    nex_inbox,
    plane,
)
from backend.tests.test_DEV1344_a_prod_deploy_finishes_in_plane_later import _deploy_to_prod, spaced  # noqa: F401


def _stored(db, event) -> str | None:
    """The JSON type of ``plane_left`` as the database holds it — ``None`` when the column is empty."""
    db.flush()
    return db.execute(
        text("SELECT jsonb_typeof(plane_left) FROM deploy_events WHERE id = :id"), {"id": event.id}
    ).scalar_one()


@pytest.mark.asyncio
async def test_a_deploy_plane_finished_keeps_its_column_empty(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,  # noqa: F811
    monkeypatch,
):
    _the_3_december_project(db_session, nex_inbox, spaced)
    spaced.status = 429
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    assert _stored(db_session, event) == "object"

    spaced.status = None
    assert await prod_plane.follow_once(db_session) == []

    assert event.plane_due_at is None
    assert _stored(db_session, event) is None, "a finished deploy reads as one with work left"


@pytest.mark.asyncio
async def test_the_migration_empties_what_6_16_2_kept_as_json_null(
    db_session,
    nex_inbox,  # noqa: F811
    spaced,  # noqa: F811
    monkeypatch,
):
    migration = importlib.import_module("migrations.versions.204_a_graduated_version_carries_the_label_of_its_number")
    _the_3_december_project(db_session, nex_inbox, spaced)
    event = await _deploy_to_prod(db_session, nex_inbox, monkeypatch)
    left = await _deploy_to_prod_left(db_session, event)

    db_session.execute(text(migration.EMPTY_JSON_NULL))

    assert _stored(db_session, event) is None
    assert _stored(db_session, left) == "object", "work still left was taken away"


async def _deploy_to_prod_left(db, finished):
    """As 6.16.2 left them: ``finished`` with JSON null, another deploy's record with work still left."""
    db.execute(text("UPDATE deploy_events SET plane_left = 'null'::jsonb WHERE id = :id"), {"id": finished.id})
    other = db.execute(
        text("SELECT id FROM deploy_events WHERE id <> :id ORDER BY seq LIMIT 1"), {"id": finished.id}
    ).scalar_one()
    db.execute(
        text("UPDATE deploy_events SET plane_left = CAST(:left AS jsonb) WHERE id = :id"),
        {"left": '{"labels": ["Verzia: NEX Inbox 2.0.0"], "fix": null}', "id": other},
    )
    return type("E", (), {"id": other})()
