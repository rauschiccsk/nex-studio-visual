"""DEV-711 — a secret check of every new commit, in every project the cockpit founds or upgrades and in its own CI.

10.12.2026 the Director, after a training on AI agents: „…aby zabezpečiť to, že pri použití externých AI agentov neboli
odoslané chránené údaje.“ — on the batch: „Súhlasím“. A secret in git goes everywhere git goes.

Measured by hand before the release (gitleaks 8.30.1 in a container without network, read-only): a commit with a fake
GitHub token ends with code 1, the same commit with its fingerprint and a reason in ``.gitleaksignore`` with code 0.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

from backend.services import app_kit
from backend.services import create_project_postscaffold as scaffold
from backend.tests.test_a_template_project_upgrades_its_kit import seed

ROOT = Path(__file__).resolve().parents[1]
SLUG = "nex-team-calendar"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def _template() -> dict:
    return yaml.safe_load(scaffold.SECRETS_WORKFLOW_TEMPLATE.read_text(encoding="utf-8"))


def _check_step(workflow: dict, job: str) -> dict:
    return next(s for s in workflow["jobs"][job]["steps"] if "gitleaks" in str(s.get("name", "")))


def test_the_check_runs_on_every_push_to_main_and_every_pull_request_over_the_new_commits_only():
    workflow = _template()
    step = _check_step(workflow, "secrets")
    triggers = workflow[True] if True in workflow else workflow["on"]  # YAML 1.1 reads a bare „on“ as true

    assert triggers["push"]["branches"] == ["main"] and "pull_request" in triggers
    assert workflow["jobs"]["secrets"]["steps"][0]["with"]["fetch-depth"] == 0
    script = step["run"]
    assert "sha256sum -c" in script, "the tool is checked against its fingerprint before it runs"
    assert '--log-opts="$range"' in script and "--exit-code 1" in script and "--redact" in script
    assert re.fullmatch(r"[0-9a-f]{64}", step["env"]["GITLEAKS_SHA256"])


def test_the_cockpit_runs_the_same_check_as_its_projects():
    cockpit = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))

    assert _check_step(cockpit, "secrets") == _check_step(_template(), "secrets")


def test_a_new_project_gets_the_check_in_its_founding_commit(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    for key, value in (("user.email", "studio@isnex.eu"), ("user.name", "NEX Studio")):
        _git(tmp_path, "config", key, value)

    scaffold._wire_cicd_workflow(tmp_path, SLUG)  # no origin — the push fails, the commit stays

    text = (tmp_path / scaffold.SECRETS_WORKFLOW).read_text(encoding="utf-8")
    assert "runs-on: andros-ubuntu-nex-team-calendar" in text and "{{PROJECT_SLUG}}" not in text
    assert str(scaffold.SECRETS_WORKFLOW) in _git(tmp_path, "show", "--name-only", "--format=", "HEAD").split()


def test_a_project_founded_before_gets_the_current_check_at_its_next_upgrade(tmp_path):
    root = tmp_path
    seed(root, frame="0.13.0", server="0.13.0")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    old = root / scaffold.SECRETS_WORKFLOW
    old.parent.mkdir(parents=True)
    old.write_text("# an old check\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "founding")
    seed(root, frame="0.15.2", server="0.15.2")

    assert app_kit.commit_upgrade(str(root), "0.15.2", SLUG) is True

    assert str(scaffold.SECRETS_WORKFLOW) in _git(root, "show", "--name-only", "--format=", "HEAD").split()
    assert "andros-ubuntu-nex-team-calendar" in old.read_text(encoding="utf-8")


def unexplained(ignore_file: str) -> list[str]:
    """The fingerprints of a ``.gitleaksignore`` without a reason — a comment on the line right above each."""
    lines = ignore_file.splitlines()
    return [
        line.strip()
        for i, line in enumerate(lines)
        if line.strip() and not line.lstrip().startswith("#")
        if i == 0 or not lines[i - 1].lstrip().startswith("#") or not lines[i - 1].lstrip("# ").strip()
    ]


@pytest.mark.parametrize(
    ("text", "bare"),
    [
        ("# a test key of this check\nabc:config.py:github-pat:1\n", []),
        ("abc:config.py:github-pat:1\n", ["abc:config.py:github-pat:1"]),
        ("# reason\nabc:a:r:1\ndef:b:r:2\n", ["def:b:r:2"]),
        ("#\nabc:a:r:1\n", ["abc:a:r:1"]),
    ],
)
def test_an_exception_needs_its_reason(text, bare):
    assert unexplained(text) == bare


def test_the_cockpits_own_exceptions_each_say_why():
    ignore = ROOT / ".gitleaksignore"
    assert unexplained(ignore.read_text(encoding="utf-8") if ignore.is_file() else "") == []
