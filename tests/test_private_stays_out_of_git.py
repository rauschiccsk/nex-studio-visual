"""DEV-573 — ``private/`` stays out of git in every project, not only once the Manažér attached a file (DEV-44).

01.12.2026 NEX DualBook: founding a fast fix stopped on „Projekt má 1 zmena, ktoré neboli uložené“ — the change was
``private/``, 1 159 files and 82 MB the Staviteľ kept as working copies (``private/agent-work``, DEV-443). Nothing had
excluded the folder, and the card's two ways on were both wrong: „Uložiť ich“ (``git add -A``) would have committed it
to the repository and GitHub, „Zahodiť“ would have deleted the Staviteľ's tools.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from backend.services import build_sandbox, claude_agent, project_files, unsaved_work


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def project(tmp_path) -> Path:
    """A project with one committed file and the Staviteľ's working copies in ``private/`` git was never told about."""
    root = tmp_path / "projects" / "acme"
    root.mkdir(parents=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@e.x")
    _git(root, "config", "user.name", "t")
    (root / "app.py").write_text("print(1)\n", encoding="utf-8")
    _git(root, "add", "app.py")
    _git(root, "commit", "-q", "-m", "init")
    work = root / "private" / "agent-work" / "npm-cache"
    work.mkdir(parents=True)
    (work / "blob").write_text("cache", encoding="utf-8")
    assert _git(root, "status", "--porcelain") == "?? private/\n"  # the state NEX DualBook was in
    return root


def _excluded(root: Path) -> list[str]:
    return [line for line in (root / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines() if line]


def test_the_working_copies_are_no_unsaved_work(project):
    found = unsaved_work.status(str(project))

    assert (found["clean"], found["dirty_count"], found["files"]) == (True, 0, [])
    assert "/private/" in _excluded(project)
    assert _git(project, "status", "--porcelain") == ""


def test_saving_the_unsaved_work_never_commits_them(project):
    (project / "app.py").write_text("print(2)\n", encoding="utf-8")

    result = unsaved_work.save(str(project), "uloženie")

    assert result["ok"] is True
    assert _git(project, "ls-files", "private") == ""
    assert _git(project, "show", "--name-only", "--format=", "HEAD").split() == ["app.py"]
    assert (project / "private" / "agent-work" / "npm-cache" / "blob").read_text(encoding="utf-8") == "cache"


def test_discarding_the_unsaved_work_never_deletes_them(project):
    (project / "app.py").write_text("print(2)\n", encoding="utf-8")

    result = unsaved_work.discard(str(project))

    assert result["ok"] is True
    assert (project / "app.py").read_text(encoding="utf-8") == "print(1)\n"
    assert (project / "private" / "agent-work" / "npm-cache" / "blob").read_text(encoding="utf-8") == "cache"


def test_founding_is_not_refused_over_them(project):
    assert unsaved_work.refusal("p-1", str(project)) is None


async def test_every_turn_of_the_staviter_excludes_the_folder_before_it_starts(project, monkeypatch):
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", project.parent)
    monkeypatch.setattr(build_sandbox, "_CLAUDE_HOME_DIR", str(project.parent.parent / "claude-home"))
    monkeypatch.setattr(build_sandbox.os, "lchown", lambda *a: None)

    await build_sandbox.prepare_turn("acme")

    assert "/private/" in _excluded(project)
    assert _git(project, "status", "--porcelain") == ""


def test_the_line_is_written_once_whoever_writes_it(project):
    project_files.ensure_ignored(project, "private/subor.eml")  # the Manažér's attachment (DEV-44)
    project_files.keep_private_out(project)
    unsaved_work.status(str(project))

    assert _excluded(project).count("/private/") == 1
    assert _excluded(project)[-2:] == [f"# {project_files.EXCLUDE_COMMENT}", "/private/"]


def test_a_folder_git_cannot_be_told_about_is_logged_and_shown_not_hidden(project, monkeypatch):
    def refuse(*_a, **_k):
        raise PermissionError("read-only")

    logged: list[str] = []
    monkeypatch.setattr(project_files, "exclude_locally", refuse)
    monkeypatch.setattr(project_files.logger, "warning", lambda msg, *args: logged.append(msg % args))

    found = unsaved_work.status(str(project))

    assert (found["clean"], [f["path"] for f in found["files"]]) == (False, ["private/"])
    assert logged == [f"private/ of {project} could not be excluded from git: read-only"]
