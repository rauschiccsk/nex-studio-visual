"""DEV-771 — a project's pre-commit hook comes with its secret check, wherever the cockpit writes the hook.

The hook runs the secret check first (``.githooks/secret-check.sh``), which reads the gitleaks to run from the project's
CI secret check (``.github/workflows/secrets.yml``). The three travel together — at the founding, at the switch to a
Web project, at the conversion onto the template and at every template upgrade — or not at all: a hook without them
would stop every commit. Director 16.12.2026: „Súhlasím, založ tiket a implementuj“.

What the hook then does is test_DEV770_the_secret_check_runs_before_the_commit.py; the switch to Web and the
conversion are checked in their own tests (test_a_web_project_has_its_public_web.py,
test_an_existing_project_goes_onto_the_template.py).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from backend.services import app_kit
from backend.services import create_project_postscaffold as postscaffold
from backend.tests.test_a_template_project_upgrades_its_kit import seed

SLUG = "nex-team-calendar"
TRIO = sorted(map(str, (postscaffold.PRECOMMIT_HOOK, postscaffold.SECRET_CHECK, postscaffold.SECRETS_WORKFLOW)))


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def _repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    return root


def _in_head(root: Path) -> list[str]:
    return sorted(_git(root, "show", "--name-only", "--format=", "HEAD").split())


def test_a_new_project_gets_its_hook_with_the_secret_check_in_one_commit_that_does_not_run_it(tmp_path, monkeypatch):
    root = _repo(tmp_path / "proj")
    called = tmp_path / "curl-called"
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "curl").write_text(f'#!/usr/bin/env bash\ntouch "{called}"\nexit 7\n')
    (tools / "curl").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")

    postscaffold._wire_precommit_hook(root, SLUG)

    assert _in_head(root) == TRIO
    modes = {line.split()[-1]: line.split()[0] for line in _git(root, "ls-files", "-s").splitlines()}
    assert modes[str(postscaffold.PRECOMMIT_HOOK)] == modes[str(postscaffold.SECRET_CHECK)] == "100755"
    assert _git(root, "config", "core.hooksPath").strip() == ".githooks"
    hook = (root / postscaffold.PRECOMMIT_HOOK).read_text(encoding="utf-8")
    assert f"{postscaffold.SECRET_CHECK} {postscaffold.SECRETS_WORKFLOW} >" in hook and "{{" not in hook
    assert "runs-on: andros-ubuntu-nex-team-calendar" in (root / postscaffold.SECRETS_WORKFLOW).read_text()
    assert not called.exists(), "the founding commit of template output ran the check — and went to the network"


def test_a_hook_whose_secret_check_cannot_be_written_is_not_written_at_all(tmp_path, monkeypatch):
    root = _repo(tmp_path / "proj")
    monkeypatch.setattr(postscaffold, "SECRET_CHECK_TEMPLATE", tmp_path / "missing" / "secret-check.sh")

    assert postscaffold.write_precommit_hook(root, SLUG) == ()

    assert not (root / ".githooks").exists() and not (root / ".github").exists()


def _project_on_the_template(root: Path, *, hook: str | None) -> None:
    seed(root, frame="0.13.0", server="0.13.0")
    _repo(root)
    if hook is not None:
        (root / ".githooks").mkdir()
        (root / postscaffold.PRECOMMIT_HOOK).write_text(hook, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "founding")
    seed(root, frame="0.15.2", server="0.15.2")


def test_a_project_with_an_older_hook_gets_the_current_one_and_its_secret_check_at_the_upgrade(tmp_path):
    root = tmp_path / "proj"
    _project_on_the_template(root, hook="#!/usr/bin/env bash\n# the November hook, no secret check\n")

    assert app_kit.commit_upgrade(str(root), "0.15.2", SLUG) is True

    assert set(TRIO) <= set(_in_head(root)), "the upgrade commit does not carry the hook with its secret check"
    assert (root / postscaffold.PRECOMMIT_HOOK).read_text(encoding="utf-8") == postscaffold.precommit_hook_text()
    assert os.access(root / postscaffold.SECRET_CHECK, os.X_OK)
    assert _git(root, "status", "--porcelain", "--", *TRIO) == ""


def test_a_project_without_a_hook_is_not_given_one_at_the_upgrade(tmp_path):
    root = tmp_path / "proj"
    _project_on_the_template(root, hook=None)

    assert app_kit.commit_upgrade(str(root), "0.15.2", SLUG) is True

    assert str(postscaffold.SECRETS_WORKFLOW) in _in_head(root), "the CI secret check comes as before (DEV-711)"
    assert not (root / ".githooks").exists()
