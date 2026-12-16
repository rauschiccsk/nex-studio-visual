"""DEV-770, DEV-771 — the secret check runs before the commit, in the cockpit and in every project it builds.

16.12.2026 (DEV-769) CI's „Secrets“ job stopped a commit: a new test carried passwords written into the code. The
pre-commit hook ran ruff, the types, eslint and the contract check, but not gitleaks — only CI caught it and a second
commit fixed it. The hook now runs ``templates/secret-check.sh`` for every commit: gitleaks over the staged changes, its
version and fingerprint read from CI's own step in ``.github/workflows/ci.yml``. Director 16.12.2026: „Súhlasím, založ
tiket a implementuj“. DEV-771 (the same day, the same words): every project's hook runs the same script, written next
to it as ``.githooks/secret-check.sh`` and reading the pin from the project's ``.github/workflows/secrets.yml``.

Every case runs against both hooks — the cockpit's own and the one a project gets — for real, in a throwaway
repository that carries the real workflow. Only the network and the tool are stand-ins: ``curl`` hands out a release
archive built here, whose ``gitleaks`` stops on a marker in the staged changes and records how it was called. The
hook's job is to fetch the tool CI pins, check its fingerprint, run it over what is staged and stop the commit when it
finds something or cannot run.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from backend.services import create_project_postscaffold as postscaffold

REPO = Path(__file__).resolve().parents[1]
HOOK = ".githooks/pre-commit"
COCKPIT_CHECK = "templates/secret-check.sh"
COCKPIT_WORKFLOW = ".github/workflows/ci.yml"
SLUG = "nex-team-calendar"
MARKER = "STAND-IN-LEAK"
VERSION = "9.9.9"


def _url(version: str) -> str:
    return f"https://github.com/gitleaks/gitleaks/releases/download/v{version}/gitleaks_{version}_linux_x64.tar.gz"


def _ci_pin() -> dict:
    jobs = yaml.safe_load((REPO / COCKPIT_WORKFLOW).read_text(encoding="utf-8"))["jobs"]
    step = next(s for s in jobs["secrets"]["steps"] if "gitleaks" in str(s.get("name", "")))
    return step["env"]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


def _stand_in(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/usr/bin/env bash\n{body}\n")
    path.chmod(0o755)


def _release(calls: Path, note: str = "") -> bytes:
    """A gitleaks release archive: the tool records its arguments and stops on the marker in the staged changes."""
    tool = (
        "#!/usr/bin/env bash\n"
        f"# {note}\n"
        f'printf "%s\\n" "$@" > "{calls}"\n'
        f'if git diff --cached | grep -q "{MARKER}"; then\n'
        '    echo "Finding: REDACTED  Fingerprint: abc:docs/notes.md:generic-api-key:1"\n'
        "    exit 1\n"
        "fi\n"
    ).encode()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data, mode in (("README.md", b"gitleaks\n", 0o644), ("gitleaks", tool, 0o755)):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@dataclass
class Clone:
    root: Path
    env: dict
    workflow: str  # the workflow the hook reads its gitleaks from, relative to root
    real_pin: Callable[[], None]  # puts the workflow back as the cockpit writes it — CI's own version and fingerprint
    calls: Path  # the stand-in tool's arguments, written each time it runs
    downloads: Path  # every URL the stand-in curl was asked for
    offline: Path  # while it exists, curl breaks off halfway (exit 18, a partial file) as a dropped network does

    @property
    def cached(self) -> Path:
        return self.root / ".git" / "gitleaks" / VERSION / "gitleaks.tar.gz"


def _cockpit(root: Path) -> tuple[str, Callable[[], None]]:
    """The cockpit's own hook, its script and its ci.yml, copied as they are."""
    for path in (HOOK, COCKPIT_CHECK, COCKPIT_WORKFLOW):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / path, root / path)
    _stand_in(root / "scripts" / "contract_drift_check.sh", "exit 0")  # DEV-207's business
    return COCKPIT_WORKFLOW, lambda: shutil.copy(REPO / COCKPIT_WORKFLOW, root / COCKPIT_WORKFLOW)


def _project(root: Path) -> tuple[str, Callable[[], None]]:
    """What a project gets: the hook, its secret check and the CI secret check, written as the cockpit writes them."""
    assert postscaffold.write_precommit_hook(root, SLUG)
    return str(postscaffold.SECRETS_WORKFLOW), lambda: postscaffold.write_secrets_workflow(root, SLUG)


@pytest.fixture(params=[_cockpit, _project], ids=["cockpit", "project"])
def clone(request, tmp_path) -> Clone:
    """A repository with a hook, its secret check and the workflow it reads — the pin in it pointing at an archive built
    here. poetry and npm pass: they are other tests' business."""
    root = tmp_path / "repo"
    _git(tmp_path, "init", "-q", "-b", "main", str(root))
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    workflow, real_pin = request.param(root)

    calls, downloads, offline = tmp_path / "gitleaks-calls", tmp_path / "downloads", tmp_path / "offline"
    release = tmp_path / "release.tar.gz"
    release.write_bytes(_release(calls))
    pin = _ci_pin()
    text = (root / workflow).read_text(encoding="utf-8")
    for key, real, ours in (
        ("GITLEAKS_VERSION", pin["GITLEAKS_VERSION"], VERSION),
        ("GITLEAKS_SHA256", pin["GITLEAKS_SHA256"], hashlib.sha256(release.read_bytes()).hexdigest()),
    ):
        assert text.count(f'{key}: "{real}"') == 1
        text = text.replace(f'{key}: "{real}"', f'{key}: "{ours}"')
    (root / workflow).write_text(text, encoding="utf-8")

    tools = tmp_path / "bin"
    _stand_in(tools / "poetry", "exit 0")
    _stand_in(tools / "npm", "exit 0")
    _stand_in(
        tools / "curl",
        "while [ $# -gt 0 ]; do\n"
        '    case "$1" in -o) out=$2; shift 2 ;; -*) shift ;; *) url=$1; shift ;; esac\n'
        "done\n"
        f'echo "$url" >> "{downloads}"\n'
        f'if [ -e "{offline}" ]; then echo "half an archive" > "$out"; exit 18; fi\n'
        f'cp "{release}" "$out"',
    )

    (root / "frontend").mkdir()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "base")
    env = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}
    return Clone(root, env, workflow, real_pin, calls, downloads, offline)


def _commit_hook(clone: Clone, path: str, text: str) -> subprocess.CompletedProcess:
    (clone.root / path).parent.mkdir(parents=True, exist_ok=True)
    (clone.root / path).write_text(text)
    _git(clone.root, "add", path)
    return subprocess.run(
        [str(clone.root / HOOK)], cwd=clone.root, env=clone.env, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("path", ["docs/notes.md", "tests/test_x.py", "backend/core/x.py", "frontend/src/App.tsx"])
def test_a_staged_secret_stops_the_commit_whatever_the_change_touches(clone, path):
    answer = _commit_hook(clone, path, f"password = {MARKER}\n")

    assert answer.returncode == 1, answer.stdout
    assert "Secret check FAILED" in answer.stdout
    assert "Finding: REDACTED" in answer.stdout, "the finding is not shown"
    assert "goes into .gitleaksignore" in answer.stdout, "the hook does not say what to do with a test value"


def test_a_clean_change_passes_after_a_scan_of_what_is_staged(clone):
    answer = _commit_hook(clone, "docs/notes.md", "nothing to hide\n")

    assert answer.returncode == 0, answer.stdout
    assert clone.calls.read_text().splitlines() == [
        "git",
        ".",
        "--pre-commit",
        "--staged",
        "--redact",
        "--verbose",
        "--no-banner",
        "--exit-code",
        "1",
    ]


def test_the_tool_is_the_version_ci_pins_and_is_downloaded_once(clone):
    for n in range(2):
        answer = _commit_hook(clone, "docs/notes.md", f"note {n}\n")
        assert answer.returncode == 0, answer.stdout

    assert clone.downloads.read_text().splitlines() == [_url(VERSION)]
    assert clone.cached.is_file()


def test_the_cockpits_own_ci_pin_is_what_the_hook_fetches_and_checks_against(clone):
    """The workflow as the cockpit writes it: the hook asks for the version CI pins and holds the archive against CI's
    fingerprint — the archive built here is not it, so the tool never runs."""
    clone.real_pin()
    pin = _ci_pin()

    answer = _commit_hook(clone, "docs/notes.md", "note\n")

    assert answer.returncode == 1, answer.stdout
    assert clone.downloads.read_text().splitlines() == [_url(pin["GITLEAKS_VERSION"])]
    assert f"sha256 {pin['GITLEAKS_SHA256']}" in answer.stdout
    assert not clone.calls.exists(), "a tool that is not the one CI pins ran"


def test_an_archive_that_is_not_the_pinned_one_is_never_run_and_is_removed(clone):
    clone.cached.parent.mkdir(parents=True)
    clone.cached.write_bytes(_release(clone.calls, note="not the release CI pins"))

    answer = _commit_hook(clone, "docs/notes.md", "note\n")

    assert answer.returncode == 1, answer.stdout
    assert f"gitleaks {VERSION} is not the one CI pins" in answer.stdout
    assert not clone.calls.exists(), "a tool that is not the one CI pins ran"
    assert not clone.cached.exists(), "the wrong archive stays, and every next commit stops on it"


def test_without_the_tool_there_is_no_commit(clone):
    clone.offline.touch()

    answer = _commit_hook(clone, "docs/notes.md", "note\n")

    assert answer.returncode == 1, answer.stdout
    assert f"gitleaks {VERSION} could not be downloaded" in answer.stdout
    assert sorted(p.name for p in clone.cached.parent.iterdir()) == [], "a half download stays in the cache"


@pytest.mark.parametrize("change", ["missing", "twice"])
def test_a_workflow_that_does_not_pin_one_version_stops_the_commit(clone, change):
    workflow = clone.root / clone.workflow
    line = re.search(r"^ *GITLEAKS_VERSION: .*\n", workflow.read_text(), re.MULTILINE).group(0)
    workflow.write_text(
        workflow.read_text().replace(line, "" if change == "missing" else line + line.replace(VERSION, "1.0.0"))
    )

    answer = _commit_hook(clone, "docs/notes.md", "note\n")

    assert answer.returncode == 1, answer.stdout
    assert f"{clone.workflow} must pin GITLEAKS_VERSION exactly once" in answer.stdout
    assert not clone.downloads.exists()


def test_without_the_workflow_there_is_no_commit(clone):
    (clone.root / clone.workflow).unlink()

    answer = _commit_hook(clone, "docs/notes.md", "note\n")

    assert answer.returncode == 1, answer.stdout
    assert f"{clone.workflow} is missing — the secret check reads from it which gitleaks to run" in answer.stdout
    assert not clone.downloads.exists()
