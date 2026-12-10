"""DEV-716 — the projects as a board of cards in columns of their real state.

10.12.2026 the Director: „…všetko je vysypané do jedného zoznamu. … Mohli by sme mať projekty zobrazané ako karty v
PLANE a mohli by sme mať stĺpce. … Karty projektu chcem mať farebné prehľadné a aby dôležité informácie bolo vidno na
karte…“ — on the proposal (columns by the real state, the card's data): „Súhlasím“.
"""

from __future__ import annotations

import uuid

import pytest

from backend.core.authz import ADMIN_USERNAME
from backend.core.security import get_current_user
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.project_ci_watch import ProjectCiWatch
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.main import app
from backend.schemas.project_board import BoardInstallation, BoardTickets
from backend.services import deploy, project_board


def _user(db, name: str = "z", first: str | None = None, last: str | None = None) -> User:
    user = User(
        username=f"{name}_{uuid.uuid4().hex[:6]}",
        email=f"{uuid.uuid4().hex[:6]}@t.sk",
        password_hash="x",
        first_name=first,
        last_name=last,
    )
    user.role = "ri"
    db.add(user)
    db.flush()
    return user


def _project(db, owner: User, name: str, **kw) -> Project:
    project = Project(
        name=name,
        slug=f"p-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=owner.id,
        **kw,
    )
    db.add(project)
    db.flush()
    return project


def _customer(db, project: Project, name: str) -> Customer:
    customer = Customer(project_id=project.id, name=name, slug=uuid.uuid4().hex[:6])
    db.add(customer)
    db.flush()
    return customer


def _open_build(db, project: Project, number: str, status: str = "agent_working") -> Version:
    version = Version(project_id=project.id, version_number=number)
    db.add(version)
    db.flush()
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type="new_version",
            current_stage="programovanie",
            current_actor="ai_agent",
            status=status,
            next_action="x",
        )
    )
    db.flush()
    return version


@pytest.fixture
def deployed(monkeypatch):
    """What the customers run: ``{(customer_id, env): version}``, accepted versions and the UAT versions to test."""
    world = {"runs": {}, "accepted": {}, "to_test": {}}
    monkeypatch.setattr(deploy, "current_version", lambda db, cid, env: world["runs"].get((cid, env)))
    monkeypatch.setattr(deploy, "accepted_versions", lambda db, cid: world["accepted"].get(cid, []))
    monkeypatch.setattr(deploy, "uat_versions_to_test", lambda db, project, cid: world["to_test"].get(cid, []))
    monkeypatch.setattr(project_board, "_latest_kit", lambda: "0.33.0")
    monkeypatch.setattr(project_board, "_ticket_counts", lambda module_ids: {})
    return world


@pytest.fixture(autouse=True)
def _restore():
    yield
    app.dependency_overrides.pop(get_current_user, None)
    project_board.forget()


def _card(db, user, project):
    return next(c for c in project_board.board(db, user) if c.slug == project.slug)


# ── the column is computed from the real state ─────────────────────────────────────────────────────────────────────


def _inst(env, **kw) -> BoardInstallation:
    return BoardInstallation(environment=env, customer_id=uuid.uuid4(), customer_name="C", version="1.0.0", **kw)


@pytest.mark.parametrize(
    ("status", "open_versions", "installations", "column"),
    [
        ("archived", ["x"], [_inst("prod")], "archived"),
        ("active", ["x"], [_inst("prod"), _inst("uat", awaits_acceptance=True)], "development"),
        ("active", [], [_inst("prod"), _inst("uat", awaits_acceptance=True)], "testing"),
        ("active", [], [_inst("uat", awaits_prod=True)], "testing"),
        ("active", [], [_inst("prod"), _inst("uat")], "production"),
        ("active", [], [_inst("uat")], "new"),
        ("active", [], [], "new"),
    ],
)
def test_the_column_is_the_open_work_first(status, open_versions, installations, column):
    project = Project(name="P", slug="p", status=status)

    assert project_board.column_of(project, open_versions, installations) == column


# ── the card carries what the Manažér needs ────────────────────────────────────────────────────────────────────────


def test_a_card_of_a_project_in_development(db_session, deployed):
    owner = _user(db_session, first="Zoltán", last="Rausch")
    project = _project(db_session, owner, "NEX Inbox", abbreviation="NIB", color="category-2")
    _open_build(db_session, project, "2.1.0", status="awaiting_manazer")
    mager = _customer(db_session, project, "MÁGERSTAV s.r.o.")
    deployed["runs"].update({(mager.id, "uat"): "2.0.1", (mager.id, "prod"): "2.0.1"})
    deployed["accepted"][mager.id] = ["2.0.1"]
    db_session.add(ProjectCiWatch(project_id=project.id, branch="main", runs={"CI": {"state": "failure", "number": 9}}))
    db_session.flush()

    card = _card(db_session, owner, project)

    assert (card.column, card.abbreviation, card.color, card.owner_initials) == (
        "development",
        "NIB",
        "category-2",
        "ZR",
    )
    assert [(v.version_number, v.status) for v in card.open_versions] == [("2.1.0", "awaiting_manazer")]
    assert [(i.environment, i.version, i.awaits_acceptance) for i in card.installations] == [
        ("uat", "2.0.1", False),
        ("prod", "2.0.1", False),
    ]
    assert card.ci_red == ["CI"]


def test_a_project_testing_at_a_customer_says_so(db_session, deployed):
    owner = _user(db_session)
    project = _project(db_session, owner, "NEX Finance")
    mager = _customer(db_session, project, "MÁGERSTAV s.r.o.")
    deployed["runs"][(mager.id, "uat")] = "0.3.0"
    deployed["to_test"][mager.id] = ["0.2.0", "0.3.0"]

    card = _card(db_session, owner, project)

    assert card.column == "testing"
    assert card.installations[0].awaits_acceptance is True


def _extras(db, user, project):
    return next(e for e in project_board.extras(db, user) if e.project_id == project.id)


def test_an_older_template_and_the_tickets_come_with_the_extras(db_session, deployed, monkeypatch, tmp_path):
    from backend.services import app_languages

    owner = _user(db_session)
    project = _project(
        db_session, owner, "NEX Archive", template="nsv-standard", source_path=str(tmp_path), plane_module_id="m-1"
    )
    monkeypatch.setattr(app_languages, "kit_version", lambda path: "0.32.1")
    monkeypatch.setattr(project_board, "_ticket_counts", lambda module_ids: {"m-1": BoardTickets(todo=3, in_review=1)})

    extra = _extras(db_session, owner, project)

    assert _card(db_session, owner, project).kit_version == "0.32.1"
    assert extra.kit_latest == "0.33.0"
    assert (extra.tickets.todo, extra.tickets.in_review) == (3, 1)


def test_a_template_up_to_date_shows_no_newer_release(db_session, deployed, monkeypatch, tmp_path):
    from backend.services import app_languages

    owner = _user(db_session)
    project = _project(db_session, owner, "NEX Team Calendar", template="nsv-standard", source_path=str(tmp_path))
    monkeypatch.setattr(app_languages, "kit_version", lambda path: "0.33.0")

    assert _extras(db_session, owner, project).kit_latest is None


# ── who sees what, GitHub and Plane asked once ─────────────────────────────────────────────────────────────────────


def test_the_board_is_the_projects_the_person_sees_archived_too(client, db_session, deployed):
    owner, other = _user(db_session, "o"), _user(db_session, "x")
    mine = _project(db_session, owner, "Môj")
    archived = _project(db_session, owner, "Môj archivovaný", status="archived")
    theirs = _project(db_session, other, "Cudzí")
    user_id = owner.id
    app.dependency_overrides[get_current_user] = lambda: db_session.get(User, user_id)

    cards = {c["slug"]: c for c in client.get("/api/v1/projects/board").json()}

    assert cards[mine.slug]["column"] == "new"
    assert cards[archived.slug]["column"] == "archived"
    assert theirs.slug not in cards
    admin = db_session.query(User).filter_by(username=ADMIN_USERNAME).one_or_none()
    if admin is not None:
        assert {mine.slug, theirs.slug} <= {c.slug for c in project_board.board(db_session, admin)}


def test_github_and_plane_are_asked_once_for_a_while(monkeypatch):
    asked = []
    project_board.forget()

    def ask():
        asked.append(1)
        return "x"

    assert project_board._remember("k", ask) == "x"
    assert project_board._remember("k", ask) == "x"
    assert len(asked) == 1


def test_a_github_that_does_not_answer_leaves_the_card_without_it(monkeypatch):
    project_board.forget()

    def fail():
        raise RuntimeError("GitHub neodpovedal")

    assert project_board._remember("k2", fail) is None
