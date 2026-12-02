"""DEV-605 — the notes „Kde sme skončili“ end: nothing writes or keeps them, Prehľad and Poradca show none.

DEV-151 (Director 20.10.2026: „Aby v prípade, že vývoj projektu z nejakej príčiny nedokončíme … mali by sme presnú
informáciu o tom, kde a ako pokračovať v projekte.“) gave a version notes for the people; one was written by 02.12.2026.
Director 02.12.2026 on the screen: „…či je niečo čo nenesie úžitočné informácie a len zbytočne komplikuje
obrazovku.“ — on ending the notes with the field at „Pozastaviť“ and their line in Prehľad: „Súhlasím…“. The table went
with migration 168; the one note it held is kept in ticket DEV-605.
"""

from __future__ import annotations

import uuid

from backend.db.base import Base
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.versions import Version
from backend.main import app
from backend.services import standing
from tests.test_poradca_tools_db import world  # noqa: F401 — the fixture is used by name


def _person(db) -> User:
    name = f"u-{uuid.uuid4().hex[:8]}"
    user = User(
        username=name,
        email=f"{name}@example.com",
        password_hash="x",
        role="ri",
        first_name="Zoltán",
        last_name="Rausch",
    )
    db.add(user)
    db.flush()
    return user


def _version_of(db, owner: User) -> Version:
    from backend.db.models.projects import Project

    project = Project(
        name="NEX Manager",
        slug=f"p-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="password",
        description="d",
        created_by=owner.id,
    )
    db.add(project)
    db.flush()
    version = Version(project_id=project.id, version_number="1.3.0")
    db.add(version)
    db.flush()
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type="new_version",
            current_stage="programovanie",
            current_actor="ai_agent",
            status="paused",
            next_action="x",
        )
    )
    db.flush()
    return version


def test_no_route_writes_or_reads_a_note():
    paths = {getattr(route, "path", "") for route in app.routes}

    assert len(paths) > 100
    assert sorted(p for p in paths if p.startswith("/api/v1/versions/") and "note" in p) == []


def test_no_table_keeps_a_note():
    tables = set(Base.metadata.tables)

    assert {"versions", "pipeline_state"} <= tables
    assert "version_notes" not in tables


def test_the_prehlad_carries_no_note(db_session):
    owner = _person(db_session)
    _version_of(db_session, owner)

    shown = [p for p in standing.project_standing(db_session, owner) if p.open_versions]

    assert shown, "the version stands on the Prehľad — the guard would guard nothing"
    assert "last_note" not in shown[0].open_versions[0].model_dump()


async def test_poradca_reads_no_note(world):  # noqa: F811
    db, version = world["db"], world["version"]
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type="new_version",
            current_stage="programovanie",
            current_actor="ai_agent",
            status="paused",
            next_action="x",
        )
    )
    db.flush()

    out = await world["tools"].stavba({})

    assert "rozhovoru stavby" in out, "Poradca read the build — the guard would guard nothing"
    assert "Kde sme skončili" not in out
