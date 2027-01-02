"""DEV-1329 — what GitHub says about the libraries' releases is asked once in a while, not on every click.

„Nová verzia“ asks the cockpit's proposal again after every ticket the person marks; each time the proposal read the
tags of nex-app-kit and nex-shared from GitHub and their change notes — about 0.65 s a question (measured 01.01.2027),
so every click lagged. The answer is shared for ``settings.library_releases_cache_seconds`` by the proposal, the upgrade
offers and the two status endpoints. A question that failed is not kept as „no upgrade“ — the next ask tries again —
and the founding that takes an upgrade asks GitHub anew: it moves the pins to what is published now.
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.services import nexshared
from tests import founding
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_user
from tests.test_DEV1329_the_version_is_founded_as_proposed import _git_repo, _project

REAL_RUN = subprocess.run
REAL_URLOPEN = urllib.request.urlopen
RAW = "https://raw.githubusercontent.com/"


class GitHub:
    """The two questions the cockpit asks GitHub — counted, answered with what the test has published."""

    def __init__(self) -> None:
        self.tags = ["0.57.0", "0.58.0"]
        self.changelog = "# Changelog\n\n## v0.58.0\n\nTabuľky sa dajú triediť.\n"
        self.down = False
        self.asked: list[tuple[str, str]] = []

    def run(self, args, *rest, **kwargs):
        if list(args[:2]) != ["git", "ls-remote"]:
            return REAL_RUN(args, *rest, **kwargs)
        self.asked.append(("tags", args[-1]))
        if self.down:
            return subprocess.CompletedProcess(args, 128, stdout="", stderr="fatal: unable to access")
        listed = "".join(f"{'0' * 40}\trefs/tags/v{tag}\n" for tag in self.tags)
        return subprocess.CompletedProcess(args, 0, stdout=listed, stderr="")

    def urlopen(self, url, *rest, **kwargs):
        if not str(url).startswith(RAW):
            return REAL_URLOPEN(url, *rest, **kwargs)
        self.asked.append(("changelog", str(url)))
        if self.down:
            raise urllib.error.URLError("GitHub neodpovedá")
        return contextlib.nullcontext(io.BytesIO(self.changelog.encode("utf-8")))

    def times(self, what: str, url: str) -> int:
        return self.asked.count((what, url))


@pytest.fixture
def github(monkeypatch) -> GitHub:
    fake = GitHub()
    monkeypatch.setattr(subprocess, "run", fake.run)
    monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
    return fake


@pytest.fixture
def clock(monkeypatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr(nexshared, "_clock", lambda: now[0], raising=False)
    return now


def _source_on(path: Path, nexshared_version: str) -> Path:
    """A project's checkout whose frontend builds with *nexshared_version* of nex-shared — saved in git."""
    source = _git_repo(path)
    lock = {"packages": {"node_modules/nex-shared": {"version": nexshared_version}}}
    (source / "frontend").mkdir()
    (source / "frontend" / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    subprocess.run(["git", "add", "frontend/package-lock.json"], cwd=source, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "lock"], cwd=source, check=True)
    return source


# ── the time an answer is shared ───────────────────────────────────────────────────────────────────────────────────


def test_a_repeated_ask_within_the_time_is_answered_without_github_and_after_it_github_is_asked(github, clock):
    assert nexshared.list_remote_tags() == ["0.57.0", "0.58.0"]
    assert nexshared.fetch_changelog().startswith("# Changelog")
    github.tags.append("0.59.0")
    clock[0] += settings.library_releases_cache_seconds - 1

    assert nexshared.list_remote_tags() == ["0.57.0", "0.58.0"], "within the time the shared answer is given"
    assert nexshared.fetch_changelog().startswith("# Changelog")
    assert github.times("tags", nexshared.NEX_SHARED_URL) == 1
    assert github.times("changelog", nexshared.CHANGELOG_RAW_URL) == 1

    clock[0] += 2

    assert nexshared.list_remote_tags() == ["0.57.0", "0.58.0", "0.59.0"], "after the time GitHub is asked again"
    assert github.times("tags", nexshared.NEX_SHARED_URL) == 2


def test_each_library_has_its_own_answer(github, clock):
    nexshared.list_remote_tags()
    nexshared.list_remote_tags("https://github.com/rauschiccsk/nex-app-kit.git")

    assert github.times("tags", nexshared.NEX_SHARED_URL) == 1
    assert github.times("tags", "https://github.com/rauschiccsk/nex-app-kit.git") == 1


def test_a_failed_ask_is_not_kept_as_no_upgrade_the_next_ask_tries_again(github, clock, tmp_path):
    source = _source_on(tmp_path / "app", "0.57.0")
    github.down = True

    while_down = nexshared.status_for_source(str(source))

    assert (while_down["latest"], while_down["behind"], while_down["changelog"]) == (None, 0, [])
    github.down = False

    back = nexshared.status_for_source(str(source))

    assert (back["latest"], back["behind"]) == ("0.58.0", 1), "the failure was kept as „no upgrade“"
    assert [entry["version"] for entry in back["changelog"]] == ["0.58.0"]
    assert github.times("tags", nexshared.NEX_SHARED_URL) == 2


# ── the doors that share it, and the founding that does not ───────────────────────────────────────────────────────


def test_the_status_the_offers_and_the_proposal_share_one_answer(client, db_session, github, clock, tmp_path):
    user = _make_user(db_session)
    project = _project(db_session, user, "NEX Demo", ["0.9.0"], source=_source_on(tmp_path / "demo", "0.57.0"))
    db_session.commit()

    status = client.get(f"/api/v1/projects/{project.id}/nexshared-status", headers=_bearer(user))
    asked = [founding.ask(client, project.id, headers=_bearer(user)) for _ in range(3)]

    assert status.status_code == 200 and status.json()["latest"] == "0.58.0", status.text
    assert [a.json()["upgrades"][0]["target"] for a in asked] == ["0.58.0"] * 3
    assert github.times("tags", nexshared.NEX_SHARED_URL) == 1
    assert github.times("changelog", nexshared.CHANGELOG_RAW_URL) == 1


def test_the_founding_that_takes_the_upgrade_reads_what_github_says_now(
    client, db_session, github, clock, tmp_path, monkeypatch
):
    user = _make_user(db_session)
    project = _project(db_session, user, "NEX Demo", ["0.9.0"], source=_source_on(tmp_path / "demo", "0.57.0"))
    db_session.commit()
    moved: list[str] = []
    monkeypatch.setattr(nexshared, "upgrade_source_pin", lambda source, target, directories: moved.append(target) or 1)
    monkeypatch.setattr(nexshared, "commit_pin_upgrade", lambda source, target, directories: True)
    assert founding.ask(client, project.id, headers=_bearer(user)).json()["upgrades"][0]["target"] == "0.58.0"
    github.tags.append("0.59.0")  # published a minute later — the shared answer does not know it yet

    founded = founding.found(client, project.id, headers=_bearer(user), accepted_upgrades=["nex-shared"])

    assert founded.status_code == 201, founded.text
    assert moved == ["0.59.0"], "the founding took the upgrade from an answer minutes old"
    status = client.get(f"/api/v1/projects/{project.id}/nexshared-status", headers=_bearer(user)).json()
    assert status["latest"] == "0.59.0", "the fresh answer is shared from then on"
