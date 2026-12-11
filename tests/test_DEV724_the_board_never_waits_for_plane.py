"""DEV-724 — the board of Projekty answers from the cockpit's database; GitHub and Plane come with the extras.

10.12.2026 the Director: „…ak klinem na Projekty, tak veľmi dlho trvá načítanie projektov“ — measured on the live
cockpit: the board 0.5 s from the database, then 9.8 s waiting for Plane, asked module after module about all 20 modules
of the DEV register. On the proposal: „Súhlasím a potom môžeš začať implementáciu.“
"""

from __future__ import annotations

import threading
import uuid

import pytest

from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.main import app
from backend.services import deploy, project_board


def _user(db) -> User:
    user = User(username=f"u_{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@t.sk", password_hash="x")
    user.role = "ri"
    db.add(user)
    db.flush()
    return user


def _project(db, owner: User, module: str | None) -> Project:
    project = Project(
        name=f"P {uuid.uuid4().hex[:4]}",
        slug=f"p-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=owner.id,
        plane_module_id=module,
    )
    db.add(project)
    db.flush()
    return project


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(deploy, "current_version", lambda db, cid, env: None)
    project_board.forget()
    yield
    app.dependency_overrides.pop(get_current_user, None)
    project_board.forget()


class _Plane:
    """Plane that remembers which modules it was asked about. With ``together`` set, every question waits until that
    many are asked at once — asked one after another, the first one never gets its answer (the barrier breaks)."""

    def __init__(self, together: int = 0):
        self.asked: list[str] = []
        self._lock = threading.Lock()
        self._barrier = threading.Barrier(together) if together else None

    def state_names(self):
        return {"s-todo": ("Todo", "unstarted"), "s-review": ("In Review", "started"), "s-done": ("Done", "completed")}

    def module_tickets(self, module_id):
        with self._lock:
            self.asked.append(module_id)
        if self._barrier is not None:
            self._barrier.wait(timeout=10)
        return [{"state": "s-todo"}, {"state": "s-review"}, {"state": "s-done"}]

    def modules(self):  # pragma: no cover — the board must never list every module again
        raise AssertionError("the board asked Plane about every module of the register")


@pytest.fixture
def plane(monkeypatch):
    from backend.services import app_template, plane_tickets

    fake = _Plane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: fake)
    monkeypatch.setattr(app_template, "latest_kit_version", lambda: "0.33.0")
    return fake


def test_the_board_answers_without_asking_plane_or_github(client, db_session, monkeypatch):
    from backend.services import app_template, plane_tickets

    asked: list[str] = []

    def silent(*a, **k):
        asked.append("asked")  # the board's memory swallows a failure — so the call itself is counted
        raise AssertionError("the board waited for another service")

    monkeypatch.setattr(plane_tickets, "gateway", silent)
    monkeypatch.setattr(app_template, "latest_kit_version", silent)
    owner = _user(db_session)
    project = _project(db_session, owner, "m-1")
    user_id = owner.id
    app.dependency_overrides[get_current_user] = lambda: db_session.get(User, user_id)

    cards = client.get("/api/v1/projects/board")

    assert cards.status_code == 200, cards.text
    assert [c["slug"] for c in cards.json()] == [project.slug]
    assert "tickets" not in cards.json()[0] and "kit_latest" not in cards.json()[0]
    assert asked == []


def test_the_extras_ask_plane_only_about_the_modules_on_the_board_and_at_once(client, db_session, monkeypatch):
    from backend.services import app_template, plane_tickets

    plane = _Plane(together=4)
    monkeypatch.setattr(plane_tickets, "gateway", lambda: plane)
    monkeypatch.setattr(app_template, "latest_kit_version", lambda: "0.33.0")
    owner, other = _user(db_session), _user(db_session)
    mine = [_project(db_session, owner, f"m-{i}") for i in range(4)]
    _project(db_session, owner, None)
    _project(db_session, other, "m-foreign")
    user_id = owner.id
    app.dependency_overrides[get_current_user] = lambda: db_session.get(User, user_id)

    extras = client.get("/api/v1/projects/board/extras").json()

    assert sorted(plane.asked) == ["m-0", "m-1", "m-2", "m-3"]
    # All four met at the barrier — asked at once; one after another, the first would have waited in vain.
    by_project = {e["project_id"]: e["tickets"] for e in extras}
    assert [by_project[str(p.id)] for p in mine] == [{"todo": 1, "in_review": 1, "other": 0}] * 4


def test_plane_is_asked_once_for_a_while(db_session, plane):
    owner = _user(db_session)
    _project(db_session, owner, "m-1")

    project_board.extras(db_session, owner)
    project_board.extras(db_session, owner)

    assert plane.asked == ["m-1"]


def test_a_silent_plane_leaves_the_extras_without_tickets(db_session, monkeypatch):
    from backend.services import app_template, plane_tickets

    def down():
        raise RuntimeError("Plane neodpovedá")

    monkeypatch.setattr(plane_tickets, "gateway", down)
    monkeypatch.setattr(app_template, "latest_kit_version", lambda: None)
    owner = _user(db_session)
    project = _project(db_session, owner, "m-1")

    [extra] = [e for e in project_board.extras(db_session, owner) if e.project_id == project.id]

    assert (extra.tickets, extra.kit_latest) == (None, None)
