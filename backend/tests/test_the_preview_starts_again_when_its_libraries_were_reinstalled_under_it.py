"""DEV-628 — a live preview whose libraries were installed anew after it started is built anew, even when they are the
same libraries.

04.12.2026, NEX Manager 1.8.0: the cockpit started the preview at 18:22:37 UTC; at 18:23–18:25 the Staviteľ reinstalled
the libraries in the same frontend (``npm ci`` deletes and recreates ``node_modules``; its record was written at
18:24:52). The running Vite lost its own chunks and ``react-refresh/babel``. The fingerprint of the libraries (DEV-241,
DEV-445) did not move — the same versions — so the end of the round at 18:38:01 reused the preview („already running —
reusing“) and said „Vizuál je pripravený“; the Manažér opened a preview that answered „Cannot find module
'/app/node_modules/react-refresh/babel'“. Director: „Súhlasím“.

Pinned: the install record (``node_modules/.package-lock.json``) written after the preview's start makes it not
current — the cockpit builds it anew where it starts it (the round, its end, „Spustiť náhľad znova“) and where it looks
at it (the state check of the Riadiace centrum). A record from before its start keeps it; when it cannot be told (no
record, docker cannot say when it started) nothing is rebuilt on a guess.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from datetime import datetime, timezone

import pytest

from backend.services import vizual_sandbox

LABEL = "nex-studio.vizual.dependencies"
NAME = "vizual-nex-manager"
STARTED = datetime(2026, 12, 4, 18, 22, 37, 367000, tzinfo=timezone.utc)
REINSTALLED = datetime(2026, 12, 4, 18, 24, 52, tzinfo=timezone.utc)  # the record of the Staviteľ's npm ci
BEFORE = datetime(2026, 12, 4, 18, 20, 0, tzinfo=timezone.utc)  # the install the preview was started on
INSTALLED = b'{"lockfileVersion": 3, "packages": {"node_modules/react-refresh": {"version": "0.17.0"}}}'


def _fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _frontend(tmp_path, installed_at: datetime | None):
    """A frontend with its lock file and, unless ``installed_at`` is None, the install record written then."""
    (tmp_path / "package-lock.json").write_bytes(INSTALLED)
    if installed_at is not None:
        record = tmp_path / vizual_sandbox.INSTALLED_LOCK
        record.parent.mkdir()
        record.write_bytes(INSTALLED)
        os.utime(record, (installed_at.timestamp(), installed_at.timestamp()))
    return tmp_path


# ── when the running preview was started ───────────────────────────────────────────────────────────────────────


def test_the_start_of_a_running_preview_is_read_from_docker(monkeypatch) -> None:
    seen: list[list[str]] = []

    def _run(argv, **_):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "2026-12-04T18:22:37.367000000Z\n", "")

    monkeypatch.setattr(vizual_sandbox.subprocess, "run", _run)

    assert vizual_sandbox._running_started_at(NAME) == STARTED
    assert seen == [["docker", "inspect", "-f", "{{.State.StartedAt}}", NAME]]


@pytest.mark.parametrize(
    "answer",
    [
        subprocess.CompletedProcess([], 1, "", "Error: No such object: vizual-nex-manager"),
        subprocess.CompletedProcess([], 0, "not a time\n", ""),
        OSError("docker is not there"),
        subprocess.TimeoutExpired("docker", 60),
    ],
    ids=["no such preview", "an unreadable answer", "no docker", "docker does not answer"],
)
def test_a_start_docker_cannot_tell_is_none(monkeypatch, answer) -> None:
    def _run(argv, **_):
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(vizual_sandbox.subprocess, "run", _run)

    assert vizual_sandbox._running_started_at(NAME) is None


# ── reinstalled_since_start ────────────────────────────────────────────────────────────────────────────────────


def test_libraries_installed_after_the_start_are_a_reinstall_under_the_preview(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(vizual_sandbox, "_running_started_at", lambda name: STARTED)

    assert vizual_sandbox.reinstalled_since_start(NAME, _frontend(tmp_path, REINSTALLED)) is True


def test_libraries_installed_before_the_start_are_the_ones_it_runs_on(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(vizual_sandbox, "_running_started_at", lambda name: STARTED)

    assert vizual_sandbox.reinstalled_since_start(NAME, _frontend(tmp_path, BEFORE)) is False


def test_without_an_install_record_docker_is_not_even_asked(monkeypatch, tmp_path) -> None:
    asked: list[str] = []
    monkeypatch.setattr(vizual_sandbox, "_running_started_at", lambda name: asked.append(name) or STARTED)

    assert vizual_sandbox.reinstalled_since_start(NAME, _frontend(tmp_path, None)) is False
    assert asked == []


def test_when_docker_cannot_say_when_it_started_nothing_is_rebuilt_on_a_guess(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(vizual_sandbox, "_running_started_at", lambda name: None)

    assert vizual_sandbox.reinstalled_since_start(NAME, _frontend(tmp_path, REINSTALLED)) is False


# ── spin_up: the round, its end and „Spustiť náhľad znova“ ─────────────────────────────────────────────────────


def _sandbox(monkeypatch, tmp_path, *, installed_at):
    """A running preview of NEX Manager under its right name, on the current libraries and preview config, started at
    18:22:37; records rm / run."""
    frontend = _frontend(tmp_path, installed_at)
    calls: list = []
    monkeypatch.setattr(vizual_sandbox, "_resolve_frontend_path", lambda slug, fp, directory="frontend": frontend)
    monkeypatch.setattr(vizual_sandbox, "_inspect_state", lambda name: {"exists": True, "running": True})
    monkeypatch.setattr(vizual_sandbox, "_running_public_host", lambda name: vizual_sandbox.public_host("nex-manager"))
    monkeypatch.setattr(vizual_sandbox, "_running_dependencies", lambda name: _fingerprint(INSTALLED))
    monkeypatch.setattr(vizual_sandbox, "_running_config", lambda name: vizual_sandbox.PREVIEW_CONFIG_VERSION)
    monkeypatch.setattr(vizual_sandbox, "_running_started_at", lambda name: STARTED)
    monkeypatch.setattr(vizual_sandbox, "_force_remove", lambda name: calls.append(("rm", name)))
    monkeypatch.setattr(vizual_sandbox, "_ensure_node_modules", lambda path, slug: None)
    monkeypatch.setattr(vizual_sandbox, "_write_override_config", lambda path: path)

    def _run(argv, **_):
        calls.append(("run", [a for a in argv if a.startswith(f"{LABEL}=")]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(vizual_sandbox.subprocess, "run", _run)
    return calls


def test_a_preview_with_its_libraries_reinstalled_under_it_is_built_anew(monkeypatch, tmp_path) -> None:
    calls = _sandbox(monkeypatch, tmp_path, installed_at=REINSTALLED)

    vizual_sandbox.spin_up("nex-manager")

    assert calls == [("rm", NAME), ("run", [f"{LABEL}={_fingerprint(INSTALLED)}"])]


def test_a_preview_on_the_libraries_installed_before_it_is_reused(monkeypatch, tmp_path) -> None:
    calls = _sandbox(monkeypatch, tmp_path, installed_at=BEFORE)

    vizual_sandbox.spin_up("nex-manager")

    assert calls == []


# ── preview_is_current: the state check of the Riadiace centrum ────────────────────────────────────────────────


def _current(monkeypatch, tmp_path, *, installed_at) -> bool:
    frontend = _frontend(tmp_path, installed_at)
    monkeypatch.setattr(vizual_sandbox, "_resolve_frontend_path", lambda slug, fp, directory="frontend": frontend)
    monkeypatch.setattr(vizual_sandbox, "_running_dependencies", lambda name: _fingerprint(INSTALLED))
    monkeypatch.setattr(vizual_sandbox, "_running_config", lambda name: vizual_sandbox.PREVIEW_CONFIG_VERSION)
    monkeypatch.setattr(vizual_sandbox, "_running_started_at", lambda name: STARTED)
    return vizual_sandbox.preview_is_current("nex-manager")


def test_a_preview_with_its_libraries_reinstalled_under_it_is_not_current(monkeypatch, tmp_path) -> None:
    assert _current(monkeypatch, tmp_path, installed_at=REINSTALLED) is False


def test_a_preview_on_the_libraries_installed_before_it_is_current(monkeypatch, tmp_path) -> None:
    assert _current(monkeypatch, tmp_path, installed_at=BEFORE) is True
