"""DEV-102 — the check after a deploy asks the address the project really lives at.

13.10.2026, Career Asistent 0.1.1 on UAT for ICC: the app ran and answered at its private address
``uat-icc-career-asistent.int.isnex.eu`` (a project reachable only from the private network, DEV-42), yet the deploy
was reported failed — „verejná adresa uat-icc-career-asistent.isnex.eu nie je dostupná — smerovanie zlyhalo: 404“.
The check built the address itself, always in the public zone; every other place takes it from the one naming rule.

DEV-658: since 07.12.2026 every app is named in ``icc.sk`` and reached over Tailscale only — there is no choice of the
zone any more, so no deploy passes one; the address still comes from the naming rule (``uat_provisioner``) alone.

The expected address is still derived from the naming rule, never read off the router's label: a wrong label is exactly
what the check exists to catch (andros-payables, 10.07.2026).
"""

from __future__ import annotations

import ast
import contextlib
import io
import types
import urllib.request
from pathlib import Path
from unittest import mock

import pytest

from backend.services import orchestrator

BACKEND = Path(__file__).resolve().parents[1] / "backend"
COMPOSE = "services:\n  backend:\n    build: .\n  frontend:\n    build: ./frontend\n"


class _Containers:
    """``docker compose`` as the probes see it — every container answers; records the Host the route probe sends."""

    def __init__(self) -> None:
        self.hosts: list[str] = []

    def _urlopen(self, url, timeout=None):  # noqa: ARG002 — the probe's own signature
        if isinstance(url, urllib.request.Request):
            self.hosts.append(url.get_header("Host"))
        return types.SimpleNamespace(status=200)

    async def __call__(self, cmd, timeout, env=None):  # noqa: ARG002 — _compose_smoke_step's signature
        if "python" not in cmd:
            return 0, ""
        source = cmd[cmd.index("-c") + 1]
        out, code = io.StringIO(), 0
        with mock.patch.object(urllib.request, "urlopen", self._urlopen), contextlib.redirect_stdout(out):
            try:
                exec(compile(source, "<probe>", "exec"), {})  # noqa: S102 — the cockpit's own probe
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        return code, out.getvalue()


@pytest.fixture
def career_on_uat(monkeypatch, tmp_path) -> _Containers:
    (tmp_path / "uat" / "icc" / "career-asistent").mkdir(parents=True)
    (tmp_path / "uat" / "icc" / "career-asistent" / "docker-compose.yml").write_text("services: {}\n")
    (tmp_path / "projects" / "career-asistent").mkdir(parents=True)
    (tmp_path / "projects" / "career-asistent" / "docker-compose.yml").write_text(COMPOSE)
    monkeypatch.setattr(orchestrator, "UAT_ROOT", tmp_path / "uat")
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path / "projects")

    async def _no_sleep(*_a, **_k):
        return None

    monkeypatch.setattr(orchestrator.asyncio, "sleep", _no_sleep)
    containers = _Containers()
    monkeypatch.setattr(orchestrator, "_compose_smoke_step", containers)
    return containers


async def test_the_route_is_asked_at_the_installations_own_address(career_on_uat):
    ok, detail = await orchestrator._verify_uat_serves(
        "career-asistent",
        "icc-career-asistent",
        customer_slug="icc",
        app="career-asistent",
        full_project_slug="career-asistent",
    )

    assert (ok, detail) == (True, "OK")
    assert career_on_uat.hosts and set(career_on_uat.hosts) == {"uat-icc-career-asistent.icc.sk"}


async def test_a_prod_deploy_asks_the_check_about_the_installation_it_deployed(monkeypatch):
    seen: list[dict] = []

    async def _check(*_a, **kwargs):
        seen.append(kwargs)
        return False, "stop here"

    async def _step(*_a, **_k):
        return True, ""

    async def _migrated(*_a, **_k):
        return True, ""

    async def _no_provenance(*_a, **_k):
        return {}

    monkeypatch.setattr(orchestrator, "_verify_uat_serves", _check)
    monkeypatch.setattr(orchestrator, "_deploy_compose_step", _step)
    monkeypatch.setattr(orchestrator, "_run_post_up_migration", _migrated)
    monkeypatch.setattr(orchestrator, "_build_provenance_env", _no_provenance)
    monkeypatch.setattr(orchestrator, "_uat_compose_path", lambda *a, **k: Path(__file__))

    async def _backed_up(*_a, **_k):
        # DEV-116's backup before ``up`` is not what this test is about; it has its own tests.
        from backend.services.predeploy_backup import BackupOutcome

        return BackupOutcome(True, "")

    monkeypatch.setattr(orchestrator.predeploy_backup, "back_up", _backed_up)

    await orchestrator._run_prod_deploy("career-asistent", "icc", "career-asistent", "career-asistent")

    [asked] = seen
    assert (asked["environment"], asked["customer_slug"], asked["app"]) == ("prod", "icc", "career-asistent")
    assert not {"private", "private_network"} & set(asked), "the zone is the machine's, never the project's"


def _python_sources() -> list[Path]:
    return [p for p in BACKEND.rglob("*.py") if "tests" not in p.relative_to(BACKEND).parts]


def test_no_address_is_composed_with_a_zone_written_in_the_code():
    """A host built with its zone written into the code skips the naming rule — the very bug of 13.10.2026. The zone
    comes from the machine (``settings.this_machine``, ``settings.prod_machines``) through ``uat_provisioner``."""
    composed = []
    for path in _python_sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.JoinedStr):
                continue
            for part in node.values:
                text = part.value if isinstance(part, ast.Constant) and isinstance(part.value, str) else ""
                if ".isnex.eu" in text or ".icc.sk" in text:
                    composed.append(f"{path.relative_to(BACKEND)}:{node.lineno}")

    assert composed == []


def test_no_deploy_hands_the_check_a_choice_of_the_zone():
    """DEV-658: no call of the deploy runners or of the check outside tests passes ``private=`` — the zone is the
    machine's alone."""
    names = {"_run_uat_deploy", "_run_prod_deploy", "_verify_uat_serves"}
    calls, chosen = 0, []
    for path in _python_sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None
            if name in names:
                calls += 1
                if any(kw.arg in ("private", "private_network") for kw in node.keywords):
                    chosen.append(f"{path.relative_to(BACKEND)}:{node.lineno} {name}")

    assert calls >= 6, "the rule found no deploy calls — it would measure nothing"
    assert chosen == []
