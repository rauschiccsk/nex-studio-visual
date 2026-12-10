"""DEV-718 — a project's abbreviation and colour are data of the project, the same on every screen.

10.12.2026 the Director, on projects as cards: „Karty projektu chcem mať farebné prehľadné …“ — on the proposal of an
abbreviation and a colour kept by the project: „Súhlasím“.
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.core.authz import ADMIN_USERNAME
from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.main import app
from backend.schemas.project import ProjectCreate, ProjectUpdate
from backend.services import project as project_service
from backend.services import project_brand

MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "180_project_abbreviation_and_colour.py"


def _user(db, name: str = "z") -> User:
    user = User(username=f"{name}_{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@t.sk", password_hash="x")
    user.role = "ri"
    db.add(user)
    db.flush()
    return user


def _project(db, owner: User, name: str, abbreviation: str | None = None, color: str | None = None) -> Project:
    project = Project(
        name=name,
        slug=f"p-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=owner.id,
        abbreviation=abbreviation,
        color=color,
    )
    db.add(project)
    db.flush()
    return project


def _as(db, user: User) -> None:
    user_id = user.id
    app.dependency_overrides[get_current_user] = lambda: db.get(User, user_id)


@pytest.fixture(autouse=True)
def _restore():
    yield
    app.dependency_overrides.pop(get_current_user, None)


def test_a_founded_project_gets_its_suggested_abbreviation_and_the_least_used_colour(db_session):
    owner = _user(db_session)
    db_session.query(Project).update({Project.abbreviation: None})
    taken = _project(db_session, owner, "NEX Taken Calendar", "NTC", "accent")

    project = project_service.create(
        db_session,
        ProjectCreate(
            name=f"NEX Team Calendar {uuid.uuid4().hex[:4]}",
            slug=f"nex-team-calendar-{uuid.uuid4().hex[:4]}",
            type="standard",
            auth_mode="password",
            description="d",
            created_by=owner.id,
        ),
    )

    assert taken.abbreviation == "NTC"
    assert project.abbreviation.startswith("NTC") and project.abbreviation != "NTC", "a taken one gets a digit"
    assert project.color in project_brand.PALETTE


def test_the_suggestion_is_the_first_letters_of_the_words(db_session):
    db_session.query(Project).update({Project.abbreviation: None})

    assert project_brand.suggested(db_session, "NEX Team Calendar") == "NTC"
    assert project_brand.suggested(db_session, "Orthodox Hermenia") == "OH"
    assert project_brand.suggested(db_session, "X") is None


def test_the_colour_fewest_projects_have_is_given(db_session):
    owner = _user(db_session)
    db_session.query(Project).update({Project.color: "category-6"})
    for colour in ("accent", "accent", "category-1", "category-3", "category-4", "category-5", "category-6"):
        _project(db_session, owner, f"P {uuid.uuid4().hex[:4]}", color=colour)

    assert project_brand.free_colour(db_session) == "category-2"


@pytest.mark.parametrize("bad", ["N", "TOOLONG", "ni-b", "N B"])
def test_an_abbreviation_is_two_to_five_capitals_or_digits(bad):
    with pytest.raises(ValidationError):
        ProjectUpdate(abbreviation=bad)


def test_an_abbreviation_is_written_in_capitals():
    assert ProjectUpdate(abbreviation=" nib ").abbreviation == "NIB"


def test_a_colour_outside_the_palette_is_refused():
    with pytest.raises(ValidationError):
        ProjectUpdate(color="#ff0000")


def test_another_projects_abbreviation_is_refused_with_its_name(client, db_session):
    owner = _user(db_session)
    _project(db_session, owner, "NEX Inbox Kópia", f"I{uuid.uuid4().hex[:3].upper()}")
    holder = _project(db_session, owner, "Držiteľ", "QZ9")
    mine = _project(db_session, owner, "Môj", "QZ8")
    _as(db_session, owner)

    kept = client.patch(f"/api/v1/projects/{mine.id}", json={"abbreviation": "QZ8", "color": "category-3"})
    assert kept.status_code == 200 and (kept.json()["abbreviation"], kept.json()["color"]) == ("QZ8", "category-3")

    refused = client.patch(f"/api/v1/projects/{mine.id}", json={"abbreviation": "qz9"})  # last: a refusal rolls back

    assert refused.status_code == 409
    assert refused.json()["detail"] == f"Skratku QZ9 už má projekt {holder.name}."


def test_the_brands_are_the_projects_the_person_sees(client, db_session):
    owner, other = _user(db_session, "o"), _user(db_session, "x")
    mine = _project(db_session, owner, "Môj projekt", "MJ1", "category-2")
    theirs = _project(db_session, other, "Cudzí projekt", "CZ1", "category-4")
    admin = db_session.query(User).filter_by(username=ADMIN_USERNAME).one_or_none() or _user(db_session, ADMIN_USERNAME)
    if admin.username != ADMIN_USERNAME:
        admin.username = ADMIN_USERNAME
        db_session.flush()

    _as(db_session, owner)
    seen = {b["slug"]: b for b in client.get("/api/v1/projects/brands").json()}
    _as(db_session, admin)
    seen_by_admin = {b["slug"] for b in client.get("/api/v1/projects/brands").json()}

    assert seen[mine.slug] == {"slug": mine.slug, "name": "Môj projekt", "abbreviation": "MJ1", "color": "category-2"}
    assert theirs.slug not in seen
    assert {mine.slug, theirs.slug} <= seen_by_admin


def test_the_migration_gives_the_directors_abbreviations_and_knows_the_palette():
    spec = importlib.util.spec_from_file_location("m180", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert migration.DIRECTORS == project_brand.DIRECTORS_ABBREVIATIONS
    assert migration.PALETTE == project_brand.PALETTE
    assert migration._initials("NEX Team Calendar") == "NTC"
