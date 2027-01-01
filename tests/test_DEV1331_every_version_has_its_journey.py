"""DEV-1331 — every version has its journey of Sprievodca, made with it and ended with it.

Director 01.01.2027: „…skúsme to riešiť tak, že sprievodca nebude alternatívna voľba ale jediná cesta od založenia
verzie až do PROD.“ From 29.11.2026 96 versions were founded and 6 went the Sprievodca's way. Now a version is founded
with its journey wherever it is founded, the journey waiting for the version takes it, a version has one journey at
most, and the journey ends with the version — in PROD, or cancelled with it; the person cannot cancel it on its own.
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api.routes import journeys as journey_routes
from backend.core.security import get_current_user
from backend.db.models.journeys import KIND_CHANGE_APP, KIND_NEW_APP, Journey
from backend.db.models.versions import Version
from backend.db.session import get_db
from backend.schemas.version import VersionCreate
from backend.services import fast_fix, journeys, orchestrator, version_cancel
from backend.services import version as version_service
from backend.services.journeys import Facts, derive
from tests.test_DEV1329_the_version_is_founded_as_proposed import (  # noqa: F401
    FAST_FIX_093,
    _found,
    dualbook,
    plane,
)
from tests.test_ideas_end_in_a_project import PAID_BRIEF, _idea_with, _new_project, world  # noqa: F401
from tests.test_ideas_talk_without_a_project import ADDITION, _client, _user, answers  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def _api(db, user) -> TestClient:
    app = FastAPI()
    app.include_router(journey_routes.router, prefix="/api/v1")

    def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _journeys_of(db, version_id) -> list[Journey]:
    return list(db.execute(select(Journey).where(Journey.version_id == version_id)).scalars())


def _version(db, project, number) -> Version:
    return db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == number)
    ).scalar_one()


# ── every way of founding a version ──────────────────────────────────────────────────────────────────────────────────


def _new_application(db, me):
    return _version(db, _new_project(db, me), "0.1.0")


def _next_version(db, me):
    project = _new_project(db, me)
    return version_service.create(db, project.id, VersionCreate(version_number="0.2.0"), me.id)


def _fast_fix(db, me):
    project = _new_project(db, me)
    _version(db, project, "0.1.0").status = "released"
    db.flush()
    return fast_fix.create_patch_version(db, project_id=project.id, user_id=me.id, work_kind="fix")


def _fast_fix_moved_to_a_regular_version(db, me):
    project = _new_project(db, me)
    return orchestrator._found_the_regular_version(db, project.id, "Zadanie riadnej verzie.")


@pytest.mark.parametrize(
    ("found", "number", "kind"),
    [
        (_new_application, "0.1.0", KIND_NEW_APP),
        (_next_version, "0.2.0", KIND_CHANGE_APP),
        (_fast_fix, "0.1.1", KIND_CHANGE_APP),
        (_fast_fix_moved_to_a_regular_version, "0.2.0", KIND_CHANGE_APP),
    ],
    ids=["new project", "Nová verzia", "fast fix", "fast fix moved to a regular version"],
)
def test_every_way_of_founding_a_version_founds_its_journey(world, found, number, kind):  # noqa: F811
    db, me = world["db"], world["me"]
    version = found(db, me)

    (journey,) = _journeys_of(db, version.id)
    assert (version.version_number, journey.kind, journey.project_id, journey.user_id) == (
        number,
        kind,
        version.project_id,
        me.id,
    )
    assert (journey.finished_at, journey.cancelled_at, journey.idea_id) == (None, None, None)


def test_the_one_click_founding_founds_the_journey_too(client, dualbook, plane, db_session):  # noqa: F811
    """DEV-1329 — „Potvrdiť a založiť“: a fast fix by its path, a regular version by its own."""
    user, project = dualbook

    fix = _found(client, user, project, ["x1326"], FAST_FIX_093)
    regular = _found(
        client,
        user,
        project,
        [],
        {**FAST_FIX_093, "kind": "version", "version_number": "0.10.0", "work_kind": "change"},
        reasons={"kind": "Zmena správania.", "work_kind": "Zmena správania."},
    )

    assert (fix.status_code, regular.status_code) == (201, 201), (fix.text, regular.text)
    for founded in (fix.json(), regular.json()):
        (journey,) = _journeys_of(db_session, uuid.UUID(founded["id"]))
        assert (journey.kind, journey.user_id) == (KIND_CHANGE_APP, user.id)


def _version_rows_made(path: Path) -> list[str]:
    """``file:line`` of every ``Version(...)`` made in *path* — a version row made anywhere else than the version
    service would have no journey."""
    found = []
    for file in sorted(path.rglob("*.py")) if path.is_dir() else [path]:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name == "Version":
                    found.append(f"{file.relative_to(path if path.is_dir() else file.parent)}:{node.lineno}")
        if "insert into versions" in file.read_text(encoding="utf-8").casefold():
            found.append(f"{file.name}: INSERT INTO versions")
    return found


def test_a_version_row_is_made_only_where_its_journey_is_made():
    """Every way of founding goes through ``version_service.create`` — a new way past it founds a version without its
    journey, so the guard reads the production code, not a list of the ways."""
    made = [
        f"{part}/{line}"
        for part in ("backend", "scripts")
        for line in _version_rows_made(ROOT / part)
        if not line.startswith(("tests/", "testing.py"))
    ]

    assert [line.split(":")[0] for line in made] == ["backend/services/version.py"], made


def test_the_guard_sees_a_version_row_made_elsewhere(tmp_path):
    """⚠️ The guard over the guard."""
    (tmp_path / "other.py").write_text(
        "from backend.db.models.versions import Version\n\nrow = Version(project_id=1, version_number='1.0.0')\n"
        "raw = 'INSERT INTO versions (id) VALUES (1)'\n",
        encoding="utf-8",
    )
    (tmp_path / "fine.py").write_text(
        "from backend.db.models.versions import Version\n\nVersion.id\n", encoding="utf-8"
    )

    assert _version_rows_made(tmp_path) == ["other.py:3", "other.py: INSERT INTO versions"]


# ── one journey per version ──────────────────────────────────────────────────────────────────────────────────────────


def test_the_journey_waiting_for_the_version_takes_it(world):  # noqa: F811
    """„Úprava existujúceho projektu“: the talk ended in the project, „Založ novú verziu …“ — the version founded next
    is that journey's, not one of its own."""
    db, me = world["db"], world["me"]
    project = _new_project(db, me, slug="nex-manager")
    api = _api(db, me)
    started = api.post("/api/v1/journeys", json={"kind": "change_app", "project_id": str(project.id)}).json()
    idea, (answer,) = _idea_with(world, ADDITION)
    api.post(f"/api/v1/journeys/{started['id']}/idea", json={"idea_id": idea["id"]})
    _client(db, me).post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})

    version = version_service.create(db, project.id, VersionCreate(version_number="0.2.0"), me.id)

    (journey,) = _journeys_of(db, version.id)
    assert str(journey.id) == started["id"]
    assert api.get(f"/api/v1/journeys/{started['id']}").json()["current"] == "priprava"


def test_the_talks_journey_takes_the_first_version_from_the_one_it_was_founded_with(world):  # noqa: F811
    """„Nový projekt“: the form founds the project with its 0.1.0 — and its journey — before the talk ends in it; the
    talk's journey then takes the version over, and the version keeps one journey."""
    db, me = world["db"], world["me"]
    api = _api(db, me)
    started = api.post("/api/v1/journeys", json={"kind": "new_app"}).json()
    idea, (answer,) = _idea_with(world, PAID_BRIEF)
    api.post(f"/api/v1/journeys/{started['id']}/idea", json={"idea_id": idea["id"]})
    project = _new_project(db, me)
    version = _version(db, project, "0.1.0")
    (founded_with,) = _journeys_of(db, version.id)
    founded_with_id = founded_with.id
    _client(db, me).post(
        f"/api/v1/poradca/ideas/{idea['id']}/founded", json={"message_id": answer, "project_id": str(project.id)}
    )

    read = api.get(f"/api/v1/journeys/{started['id']}").json()

    (journey,) = _journeys_of(db, version.id)
    assert (str(journey.id), read["version_id"], read["current"]) == (started["id"], str(version.id), "priprava")
    assert db.get(Journey, founded_with_id) is None
    assert [j["id"] for j in api.get("/api/v1/journeys").json()] == [started["id"]]


def test_a_version_of_another_journeys_talk_is_not_taken(world):  # noqa: F811
    db, me = world["db"], world["me"]
    project = _new_project(db, me, slug="nex-manager")
    version = _version(db, project, "0.1.0")
    holder = journeys.journey_for_version(db, version.id)
    idea, _answers = _idea_with(world, ADDITION)
    holder.idea_id = uuid.UUID(idea["id"])
    db.flush()
    other = journeys.start(db, me, KIND_CHANGE_APP, project.id)

    with pytest.raises(journeys.JourneyRefused, match="už má svoju cestu"):
        journeys.link_version(db, other, version)
    assert journeys.journey_for_version(db, version.id).id == holder.id


# ── it ends with the version ─────────────────────────────────────────────────────────────────────────────────────────


def test_a_versions_journey_is_not_cancelled_by_itself_but_with_the_version(world):  # noqa: F811
    db, me = world["db"], world["me"]
    version = _next_version(db, me)
    journey = journeys.journey_for_version(db, version.id)
    api = _api(db, me)

    refused = api.post(f"/api/v1/journeys/{journey.id}/cancel")

    assert (refused.status_code, refused.json()["detail"]) == (409, journeys.ENDS_WITH_VERSION)
    assert journey.cancelled_at is None

    version_cancel.cancel(db, version.id)

    ended = db.get(Journey, journey.id)
    assert (ended.version_id, ended.cancelled_at is not None) == (None, True)
    assert str(journey.id) not in [j["id"] for j in api.get("/api/v1/journeys").json()]


def test_a_journey_before_its_version_is_still_the_persons_to_cancel(world):  # noqa: F811
    db, me = world["db"], world["me"]
    api = _api(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "new_app"}).json()

    assert api.post(f"/api/v1/journeys/{journey['id']}/cancel").status_code == 204


# ── the project's rights ─────────────────────────────────────────────────────────────────────────────────────────────


def test_a_versions_journey_is_read_by_the_projects_rights(world):  # noqa: F811
    db, owner = world["db"], world["me"]
    version = _next_version(db, owner)
    journey = journeys.journey_for_version(db, version.id)
    admin = _user(db, username="admin")
    stranger = _user(db)

    assert [_api(db, who).get(f"/api/v1/journeys/{journey.id}").status_code for who in (owner, admin, stranger)] == [
        200,
        200,
        404,
    ]
    journey.user_id = admin.id  # made for another account — still the project's
    db.flush()
    assert _api(db, owner).get(f"/api/v1/journeys/{journey.id}").status_code == 200
    refused = _api(db, stranger).post(
        "/api/v1/journeys", json={"kind": "change_app", "project_id": str(version.project_id)}
    )
    assert (refused.status_code, refused.json()["detail"]) == (409, journeys.PROJECT_NOT_YOURS)


def test_a_journey_of_a_project_not_worked_on_is_not_listed(world):  # noqa: F811
    db, me = world["db"], world["me"]
    version = _next_version(db, me)
    api = _api(db, me)
    assert len(api.get("/api/v1/journeys").json()) == 2  # 0.1.0 and 0.2.0

    db.get(type(version.project), version.project_id).status = "archived"
    db.flush()

    assert api.get("/api/v1/journeys").json() == []


# ── where a journey made with its version stands ─────────────────────────────────────────────────────────────────────


def test_a_journey_made_with_its_version_stands_at_the_version_not_at_projektant():
    facts = Facts(
        kind=KIND_CHANGE_APP,
        project_slug="nex-inbox",
        project_name="NEX Inbox",
        version_id=uuid.uuid4(),
        version_number="2.6.0",
        version_status="planned",
    )

    view = derive(facts)

    assert (view.current, view.title) == ("priprava", "Úprava projektu NEX Inbox")
    assert [s.state for s in view.steps[:2]] == ["done", "done"]
    assert derive(Facts(kind=KIND_NEW_APP, project_name="NEX DualBook", version_id=uuid.uuid4())).title == (
        "NEX DualBook"
    )
