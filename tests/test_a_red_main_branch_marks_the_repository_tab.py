"""DEV-85 — the repository tab is marked red while the newest finished run of a workflow on the project's main branch
is red. DEV-704 — nothing of it reaches Telegram: 09.12.2026 the Director: „Kikpit posiela mi Telegram správu, keď CI
je fail. Táto správa pre mňa je irelevantná, pretože aj tak kikpit to opraví, takže zrušme.“

GitHub is played by ``httpx.MockTransport`` and Telegram by a recorder that must stay empty; the project's checkout is a
real git repository, so the branch the watch follows is the one git reports.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import httpx
import pytest

from backend.config.settings import settings
from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.models.project_ci_watch import ProjectCiWatch
from backend.db.models.projects import Project
from backend.main import app
from backend.services import ci_runs, ci_watch, claude_agent, notify

REPO = "rauschiccsk/nex-inbox"
CHAT = "7204918893"


def _run(run_id, *, conclusion="success", status="completed", branch="main", workflow="CI", attempt=1, subject=None):
    return {
        "id": run_id,
        "run_number": run_id,
        "run_attempt": attempt,
        "name": workflow,
        "display_title": workflow,
        "event": "push",
        "status": status,
        "conclusion": conclusion,
        "head_branch": branch,
        "head_sha": "a" * 40,
        "head_commit": {"message": subject or f"feat: change {run_id} (TASK #20.1.1)"},
        "actor": {"login": "rauschiccsk"},
        "triggering_actor": {"login": "rauschiccsk"},
        "created_at": "2026-10-12T20:42:08Z",
        "run_started_at": "2026-10-12T20:42:08Z",
        "updated_at": "2026-10-12T20:54:04Z",
        "html_url": f"https://github.com/{REPO}/actions/runs/{run_id}",
    }


JOBS = {"jobs": [{"name": "lint", "conclusion": "failure", "steps": [{"name": "ruff check", "conclusion": "failure"}]}]}


class World:
    """GitHub answering the runs it is given, Telegram recording anything it is sent — it must be sent nothing."""

    def __init__(self, monkeypatch):
        self.runs: list[dict] = []
        self.github_down = False
        self.sent: list[tuple[str, str]] = []
        monkeypatch.setattr(settings, "github_token", "test-token")
        monkeypatch.setattr(settings, "app_public_url", "https://studio.isnex.eu")
        real = httpx.AsyncClient

        def _answer(request: httpx.Request) -> httpx.Response:
            if self.github_down:
                return httpx.Response(503)
            if request.url.path.endswith("/jobs"):
                return httpx.Response(200, json=JOBS)
            return httpx.Response(200, json={"total_count": len(self.runs), "workflow_runs": self.runs})

        monkeypatch.setattr(
            ci_runs.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(_answer), **kw)
        )

        async def _send(message: str, chat_id: str) -> bool:
            self.sent.append((chat_id, message))
            return True

        monkeypatch.setattr(notify, "send_telegram", _send)

    def show(self, *runs):
        """GitHub now lists these runs (newest first); the shared answer is forgotten, as after its 30 s."""
        self.runs = list(runs)
        ci_runs.forget_all()


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def world(db_session, monkeypatch, tmp_path):
    db = db_session
    # The project's owner (who may open it) and its addressee (who gets its Telegram messages) are two fields; here two
    # people, so a message sent to the wrong one shows.
    creator = User(
        username=f"c_{uuid.uuid4().hex[:6]}",
        email=f"{uuid.uuid4().hex[:6]}@t.sk",
        password_hash="x",
        role="ri",
        telegram_chat_id="111",
    )
    owner = User(
        username=f"o_{uuid.uuid4().hex[:6]}",
        email=f"{uuid.uuid4().hex[:6]}@t.sk",
        password_hash="x",
        role="ri",
        telegram_chat_id=f" {CHAT} ",
    )
    db.add_all([creator, owner])
    db.flush()
    project = Project(
        name="NEX Inbox",
        slug=f"nex-inbox-{uuid.uuid4().hex[:6]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=creator.id,
        owner_id=owner.id,
        repo_url=REPO,
    )
    db.add(project)
    db.flush()
    projects = tmp_path / "projects"
    work = projects / project.slug
    work.mkdir(parents=True)
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "studio@isnex.eu")
    _git(work, "config", "user.name", "NEX Studio")
    _git(work, "commit", "-q", "--allow-empty", "-m", "chore: start")
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    ci_runs.forget_all()
    w = World(monkeypatch)
    yield db, project, owner, work, w
    ci_runs.forget_all()


def _creator(db, project):
    return db.get(User, project.created_by)


async def _look(db, project):
    await ci_watch.watch_project(db, project, timeout=5)
    db.flush()


def _mark(db, project) -> list[tuple[str, int]]:
    return [(f["workflow"], f["number"]) for f in ci_watch.failing(db.get(ProjectCiWatch, project.id))]


async def test_the_first_look_marks_what_is_red_now(world):
    db, project, _owner, _work, w = world
    w.show(_run(10, conclusion="failure"))

    await _look(db, project)

    row = db.get(ProjectCiWatch, project.id)
    assert (row.branch, row.runs["CI"]["run_id"], row.runs["CI"]["state"]) == ("main", 10, "failure")
    assert _mark(db, project) == [("CI", 10)] and w.sent == []


async def test_a_failed_run_marks_the_tab_and_tells_telegram_nothing(world):
    """DEV-704 — red and the return to green: the tab follows, Telegram hears nothing."""
    db, project, _owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)

    w.show(_run(11, conclusion="failure", subject="fix: delivery to Genesis (TASK #33.1.2)"), _run(10))
    await _look(db, project)
    red = _mark(db, project)
    w.show(_run(12), _run(11, conclusion="failure"), _run(10))
    await _look(db, project)

    assert red == [("CI", 11)]
    assert _mark(db, project) == []
    assert w.sent == [], "the watch told Telegram"


async def test_a_side_branch_and_a_run_still_going_do_not_change_the_mark(world):
    db, project, _owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)

    w.show(
        _run(14, status="in_progress", conclusion=None),
        _run(13, conclusion="failure", branch="ci/v180-gate-red-mjs"),
        _run(10),
    )
    await _look(db, project)

    assert _mark(db, project) == []


async def test_a_run_that_was_still_going_marks_the_tab_when_it_fails(world):
    db, project, _owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)
    w.show(_run(14, status="in_progress", conclusion=None), _run(10))
    await _look(db, project)

    w.show(_run(14, conclusion="failure"), _run(10))
    await _look(db, project)

    assert _mark(db, project) == [("CI", 14)]


async def test_each_workflow_is_followed_on_its_own_and_the_red_one_marks_the_tab(world):
    db, project, _owner, _work, w = world
    w.show(_run(10), _run(9, workflow="Release smoke gate"))
    await _look(db, project)

    w.show(_run(21, workflow="Release smoke gate"), _run(20, conclusion="failure"), _run(10))
    await _look(db, project)

    assert _mark(db, project) == [("CI", 20)]


async def test_a_workflow_missing_from_the_newest_runs_keeps_its_last_state(world):
    """GitHub lists the newest runs only — a workflow that ran long ago keeps what was seen of it."""
    db, project, _owner, _work, w = world
    w.show(_run(9, conclusion="failure", workflow="Release smoke gate"), _run(8))
    await _look(db, project)

    w.show(_run(10))
    await _look(db, project)

    assert _mark(db, project) == [("Release smoke gate", 9)]


async def test_a_rerun_of_a_failed_run_that_passes_clears_the_mark(world):
    db, project, _owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)
    w.show(_run(20, conclusion="failure"), _run(10))
    await _look(db, project)

    w.show(_run(20, attempt=2), _run(10))
    await _look(db, project)

    assert _mark(db, project) == []


async def test_the_mark_survives_a_restart(world):
    """The state is in the database — a new session (a restarted or redeployed cockpit) starts where it was."""
    db, project, _owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)
    w.show(_run(11, conclusion="failure"), _run(10))
    await _look(db, project)

    db.expire_all()
    w.github_down = True
    w.show(_run(11, conclusion="failure"), _run(10))
    await _look(db, project)

    assert _mark(db, project) == [("CI", 11)]


async def test_a_checkout_moved_to_another_branch_starts_over(world):
    db, project, _owner, work, w = world
    w.show(_run(10, conclusion="failure"))
    await _look(db, project)

    _git(work, "checkout", "-q", "-b", "release")
    w.show(_run(30, branch="release"), _run(10, conclusion="failure"))
    await _look(db, project)

    row = db.get(ProjectCiWatch, project.id)
    assert row.branch == "release" and _mark(db, project) == []


async def test_github_not_answering_changes_nothing(world):
    db, project, _owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)
    w.github_down = True
    w.show(_run(11, conclusion="failure"), _run(10))

    await _look(db, project)

    assert db.get(ProjectCiWatch, project.id).runs["CI"]["run_id"] == 10


def test_the_watch_has_no_way_to_telegram_any_more():
    """DEV-704 — the watch module does not reach for the notifier at all."""
    import inspect

    source = inspect.getsource(ci_watch)
    assert "notify" not in source and "send_telegram" not in source


async def test_one_projects_trouble_does_not_silence_the_others(world, monkeypatch):
    db, project, _owner, _work, _w = world
    seen: list[str] = []

    async def _watch(db, p, *, timeout):
        seen.append(p.slug)
        if p.slug == project.slug:
            raise RuntimeError("boom")

    other = Project(
        name="Ďalší",
        slug=f"zz-{uuid.uuid4().hex[:6]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=project.created_by,
        repo_url="rauschiccsk/nex-manager",
    )
    db.add(other)
    db.flush()
    monkeypatch.setattr(ci_watch, "watch_project", _watch)
    monkeypatch.setattr(db, "commit", db.flush)  # the test owns the transaction
    monkeypatch.setattr(db, "rollback", lambda: None)

    await ci_watch.watch_once(db)

    assert project.slug in seen and other.slug in seen


def _as(db, user):
    user_id = user.id
    app.dependency_overrides[get_current_user] = lambda: db.get(User, user_id)


async def test_the_tab_mark_says_which_workflow_is_red_and_only_to_the_owner(client, world):
    db, project, owner, _work, w = world
    w.show(_run(10))
    await _look(db, project)
    w.show(_run(11, conclusion="failure"), _run(10))
    await _look(db, project)
    _as(db, _creator(db, project))

    body = client.get(f"/api/v1/projects/{project.slug}/ci-main").json()

    assert body == {
        "branch": "main",
        "failing": [
            {
                "workflow": "CI",
                "number": 11,
                "subject": "feat: change 11 (TASK #20.1.1)",
                "failed_step": "lint › ruff check",
                "url": f"https://github.com/{REPO}/actions/runs/11",
            }
        ],
        "refresh_seconds": settings.ci_watch_interval_seconds,
    }
    stranger = User(username=f"s_{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@t.sk", password_hash="x")
    stranger.role = "ri"
    db.add(stranger)
    db.flush()
    _as(db, stranger)
    assert client.get(f"/api/v1/projects/{project.slug}/ci-main").status_code in (403, 404)


def test_a_project_the_watch_has_not_seen_yet_has_no_mark(client, world):
    db, project, _owner, _work, _w = world
    _as(db, _creator(db, project))

    body = client.get(f"/api/v1/projects/{project.slug}/ci-main").json()

    assert (body["branch"], body["failing"]) == (None, [])
