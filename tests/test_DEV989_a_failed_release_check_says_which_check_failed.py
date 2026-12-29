"""DEV-989 — a failed release check says which check failed, and the Auditor gets its whole output.

29.12.2026 the release check of Shopping Assistant 0.1.0 failed in Verifikácia. Its record kept the last 400 characters
of the output — the logs of the services the script prints after a failed check — so neither the Manažér nor the
Auditor saw the line ``ASSERTION FAILED (…)``. The Auditor ran the whole check once more himself (it takes ~108 min) and
the ceiling of his turn cut him off two hours later with nothing kept.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import orchestrator
from tests import test_orchestrator_v2_verifikacia as V
from tests.test_a_service_that_keeps_crashing_fails_the_launch_check import MIGRATE_DONE, UP, _Docker, _stack
from tests.test_the_release_check_runs_where_it_belongs import _run, _script

FAILED = "ASSERTION FAILED (orders): the order button was clicked twice"
#: What Shopping Assistant's script prints after a failed check: the logs of its test mode, far over 400 characters.
SERVICE_LOGS = "\n".join(
    f"2026/12/29 06:17:{n:02d} pinger| ICMP socket opened. current master transaction: master54" for n in range(40)
)
OUTPUT = (
    "── phase orders\n"
    "FEATURE_RAN=order-confirmation\n"
    f"{FAILED}\n"
    "--- the logs of the test mode ---\n"
    f"{SERVICE_LOGS}\n"
    "--- the end of the test mode's logs ---\n"
)


def _project_with_a_release_check(monkeypatch, tmp_path: Path, rc: int, out: str) -> None:
    (tmp_path / "aa").mkdir()
    (tmp_path / "aa" / "release_smoke_test.sh").write_text("#!/bin/sh\n")
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)

    async def _script_ran(script, env):
        return rc, out

    monkeypatch.setattr(orchestrator, "_run_acceptance_script", _script_ran)
    monkeypatch.setattr(orchestrator, "_compose_smoke_step", _Docker([*UP, MIGRATE_DONE]).step)


@pytest.mark.asyncio
async def test_the_record_of_a_failed_check_carries_the_failed_check_not_the_end_of_the_output(monkeypatch, tmp_path):
    _project_with_a_release_check(monkeypatch, tmp_path, 1, OUTPUT)

    ok, detail, skipped = await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (0, 0))

    assert (ok, skipped) == (False, False)
    assert detail.startswith("release_smoke_test.sh exit 1: ")
    assert FAILED in detail
    assert orchestrator.release_acceptance_log("aa").read_text(encoding="utf-8") == OUTPUT


@pytest.mark.asyncio
async def test_a_passed_check_keeps_its_output_too_and_replaces_the_previous_one(monkeypatch, tmp_path):
    _project_with_a_release_check(monkeypatch, tmp_path, 1, OUTPUT)
    await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (0, 0))
    passed = "FEATURE_RAN=order-confirmation\nASSERTIONS_RUN=3\n"

    async def _script_passed(script, env):
        return 0, passed

    monkeypatch.setattr(orchestrator, "_run_acceptance_script", _script_passed)
    await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (0, 0))

    assert orchestrator.release_acceptance_log("aa").read_text(encoding="utf-8") == passed


@pytest.mark.asyncio
async def test_an_output_that_cannot_be_kept_leaves_no_older_one_in_its_place(monkeypatch, tmp_path):
    log = orchestrator.release_acceptance_log("aa")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("the output of an older check", encoding="utf-8")
    real_write = Path.write_text

    def _disk_full(self, *args, **kwargs):
        if self == log:
            raise OSError(28, "No space left on device")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", _disk_full)

    await orchestrator._keep_release_acceptance_output("aa", OUTPUT)

    assert not log.exists()
    assert orchestrator._release_output_line("aa") == ""


def test_a_check_stopped_for_its_time_keeps_what_it_printed(tmp_path, monkeypatch):
    # DEV-991: a project without a workflow that runs the check gets the default from the settings.
    monkeypatch.setattr(orchestrator.settings, "release_acceptance_timeout_seconds", 1)
    script = _script(tmp_path, f'echo "{FAILED}"\nsleep 60\n')

    rc, out = _run(script)

    assert rc == 124
    assert out.splitlines() == [FAILED, "timeout (1s)"]


async def _a_verification_whose_release_check_failed(db_session, monkeypatch, *, kept: bool):
    version, project = V._make_version(db_session)
    V._seed_verifikacia(db_session, version.id)
    captured = V._stub_auditor(monkeypatch, V._verdict_fail(["Objednávka sa odoslala dvakrát."]))
    V._ban_deploy_calls(monkeypatch)

    async def _release_check(project_slug, version_label, *_a, **_k):
        if kept:
            await orchestrator._keep_release_acceptance_output(project_slug, OUTPUT)
        return (True, "app booted + responds"), (False, f"release_smoke_test.sh exit 1: {FAILED}", False)

    monkeypatch.setattr(orchestrator, "_run_release_smoke", _release_check)
    await orchestrator.run_dispatch(db_session, version.id)
    return project, captured["prompt"]


async def test_the_auditor_is_told_where_the_whole_output_of_the_release_check_lies(db_session, monkeypatch):
    project, prompt = await _a_verification_whose_release_check_failed(db_session, monkeypatch, kept=True)

    log = orchestrator.release_acceptance_log(project.slug)
    assert f"Celý výpis tejto skúšky vydania (stdout aj stderr) je v súbore {log}" in prompt
    assert log.read_text(encoding="utf-8") == OUTPUT


async def test_no_file_is_named_to_the_auditor_when_the_output_could_not_be_kept(db_session, monkeypatch):
    _project, prompt = await _a_verification_whose_release_check_failed(db_session, monkeypatch, kept=False)

    assert "Celý výpis tejto skúšky vydania" not in prompt


def test_the_suite_keeps_the_outputs_off_the_live_folder():
    assert not str(orchestrator.release_acceptance_log("aa")).startswith("/var/lib/nex-studio-visual")
